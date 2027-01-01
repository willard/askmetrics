"""Test the loop with a scripted model. It is a second provider, so it also tests the interface."""

import contextlib
import json
from decimal import Decimal

import psycopg
import pytest

from askmetrics import agent
from askmetrics.agent import ask
from askmetrics.model import ModelError, Reply, ToolCall, ToolResult
from askmetrics.runs import ToolRun

QUARTER = {"start": "2018-01-01", "end": "2018-03-31", "period": "quarter"}
USAGE = {"input_tokens": 100, "output_tokens": 10, "cost_usd": Decimal("0.01")}


class ScriptedModel:
    name = "scripted"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.conversations = []

    def reply(self, system, tools, messages):
        self.conversations.append(list(messages))
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


def answer(text):
    return Reply("answer", text, **USAGE)


def calls(*tool_inputs, name="revenue_by_period"):
    tool_calls = [ToolCall(str(n), name, value) for n, value in enumerate(tool_inputs)]
    return Reply("tool_calls", tool_calls=tuple(tool_calls), **USAGE)


def test_tool_result_goes_back_to_the_model(db):
    first = calls(QUARTER)
    model = ScriptedModel(first, answer("R$100.00"))
    run = ask(model, db, "Revenue?")
    assert (run.outcome, run.answer, run.error) == ("answered", "R$100.00", None)
    assert run.tool_calls == [ToolRun("revenue_by_period", QUARTER)]

    question, reply, [result] = model.conversations[1]
    assert question == "Revenue?"
    assert reply is first
    assert json.loads(result.content)[0]["revenue"] == "100.00"


def test_several_calls_are_answered_in_order(db):
    model = ScriptedModel(calls(QUARTER, {**QUARTER, "end": "2018-01-31"}), answer("Done."))
    ask(model, db, "Compare")
    results = model.conversations[1][2]
    assert [result.call_id for result in results] == ["0", "1"]
    assert [json.loads(r.content)[0]["revenue"] for r in results] == ["100.00", "50.00"]


@pytest.mark.parametrize(
    ("mistake", "message"),
    [
        (calls({**QUARTER, "start": "early 2018"}), "Invalid input"),
        (calls({"start": "2018-01-01"}), "Missing input"),
        (calls(QUARTER, name="run_sql"), "no tool named 'run_sql'"),
    ],
    ids=["bad argument", "missing argument", "unknown tool"],
)
def test_model_can_correct_a_mistake(db, mistake, message):
    model = ScriptedModel(mistake, calls(QUARTER), answer("R$100.00"))
    run = ask(model, db, "Revenue?")
    assert run.outcome == "answered"
    failed, worked = run.tool_calls
    assert message in failed.error
    assert worked.error is None
    [result] = model.conversations[1][2]
    assert result == ToolResult("0", failed.error, True)


def test_database_failure_stops_the_run(monkeypatch):
    def lost_connection(*_):
        raise psycopg.OperationalError("connection lost")

    monkeypatch.setattr(agent, "run_tool", lost_connection)
    model = ScriptedModel(calls(QUARTER), answer("never asked for"))
    run = ask(model, None, "Revenue?")
    assert (run.error_kind, run.error) == ("database", "The database failed: connection lost")
    assert run.outcome == "error"
    assert run.steps == 1


def test_steps_are_limited(monkeypatch):
    monkeypatch.setattr(agent, "run_tool", lambda *_: ("[]", False))
    model = ScriptedModel(*[calls(QUARTER)] * 50)
    run = ask(model, None, "Revenue?", max_steps=3)
    assert (run.error_kind, run.error) == ("agent", "No answer after 3 steps.")
    assert run.outcome == "error"
    assert run.steps == len(model.conversations) == 3
    assert len(run.tool_calls) == 2  # nobody would see the last results


def test_tools_do_not_run_when_the_model_stops_early(monkeypatch):
    monkeypatch.setattr(agent, "run_tool", lambda *_: pytest.fail("a tool ran"))
    cut_off = Reply("max_tokens", tool_calls=calls(QUARTER).tool_calls, **USAGE)
    run = ask(ScriptedModel(cut_off), None, "Revenue?")
    assert (run.outcome, run.error) == ("error", "The model stopped early: max_tokens.")


def test_refusal_is_explained_and_runs_no_tools(monkeypatch):
    monkeypatch.setattr(agent, "run_tool", lambda *_: pytest.fail("a tool ran"))
    refused = Reply("refusal", "Sure, I will", calls(QUARTER).tool_calls, **USAGE)
    run = ask(ScriptedModel(refused), None, "Delete all orders")
    assert (run.outcome, run.error) == ("cannot_answer", None)
    assert run.answer == agent.REFUSED
    assert run.cost_usd == USAGE["cost_usd"]


def test_empty_answer_is_an_error():
    run = ask(ScriptedModel(answer(" ")), None, "Revenue?")
    assert (run.outcome, run.answer) == ("error", None)


@pytest.mark.parametrize(
    ("text", "outcome"),
    [
        ("I can't answer that. There are no costs.", "cannot_answer"),
        ("I can’t answer that: there are no costs.", "cannot_answer"),
        ("**I can't answer that.** There are no costs.", "cannot_answer"),
        ("Revenue was R$5. I can't answer that part about profit.", "answered"),
    ],
)
def test_cannot_answer_is_recognized(text, outcome):
    assert ask(ScriptedModel(answer(text)), None, "Profit?").outcome == outcome


def test_model_is_told_the_phrase_that_is_recognized():
    assert f'"{agent.CANNOT_ANSWER}"' in agent.SYSTEM_PROMPT


def test_usage_is_added_up(db):
    run = ask(ScriptedModel(calls(QUARTER), answer("R$100.00")), db, "Revenue?")
    assert (run.steps, run.input_tokens, run.output_tokens) == (2, 200, 20)
    assert run.cost_usd == Decimal("0.02")


def test_usage_before_a_failure_is_kept(db):
    run = ask(ScriptedModel(calls(QUARTER), ModelError("offline")), db, "Revenue?")
    assert (run.error_kind, run.error) == ("model", "offline")
    assert run.outcome == "error"
    assert (run.steps, run.input_tokens, run.cost_usd) == (1, 100, Decimal("0.01"))


def test_cost_is_unknown_if_any_price_is(db):
    free = Reply("tool_calls", tool_calls=calls(QUARTER).tool_calls)
    assert ask(ScriptedModel(free, answer("R$100.00")), db, "Revenue?").cost_usd is None


@pytest.fixture
def command(monkeypatch, tmp_path):
    """Run the command with a scripted model and no database, and return its log."""

    def run(*replies, log=tmp_path / "logs" / "runs.jsonl"):
        monkeypatch.setenv(agent.db.READER_URL_VAR, "unused")
        monkeypatch.setattr("sys.argv", ["askmetrics-ask", "Lucro é bom?", "--log", str(log)])
        monkeypatch.setattr(agent.db, "connect", run.connect)
        monkeypatch.setattr(agent, "run_tool", lambda *_: ("[]", False))
        monkeypatch.setattr(agent, "ClaudeModel", lambda: ScriptedModel(*replies))
        agent.main()

    run.log = tmp_path / "logs" / "runs.jsonl"
    run.connect = lambda url: contextlib.nullcontext()
    return run


def test_every_run_is_logged(command, capsys):
    command(calls(QUARTER), answer("R$5"))
    with pytest.raises(SystemExit, match="No answer: offline"):
        command(ModelError("offline"))

    good, bad = [json.loads(line) for line in command.log.read_text().splitlines()]
    assert good.pop("started_at") and good.pop("seconds") >= 0
    assert good == {
        "question": "Lucro é bom?",
        "model": "scripted",
        "outcome": "answered",
        "answer": "R$5",
        "error": None,
        "error_kind": None,
        "tool_calls": [{"name": "revenue_by_period", "input": QUARTER, "error": None}],
        "steps": 2,
        "input_tokens": 200,
        "output_tokens": 20,
        "cost_usd": "0.02",
    }
    assert (bad["outcome"], bad["error"], bad["error_kind"]) == ("error", "offline", "model")
    assert "R$5\n[2 steps, 220 tokens, $0.0200," in capsys.readouterr().out


@pytest.mark.parametrize("stop", [KeyboardInterrupt(), RuntimeError("bug")])
def test_interrupted_run_is_logged_with_what_it_cost(command, stop):
    with pytest.raises(type(stop)):
        command(calls(QUARTER), stop)
    run = json.loads(command.log.read_text())
    assert (run["outcome"], run["error"]) == ("error", f"Stopped by {type(stop).__name__}.")
    assert (run["steps"], run["input_tokens"], run["cost_usd"]) == (1, 100, "0.01")
    assert len(run["tool_calls"]) == 1


def test_failed_connection_is_logged_without_the_url(command):
    def fail(url):
        raise psycopg.OperationalError("bad url: secret")

    command.connect = fail
    with pytest.raises(SystemExit, match="Could not connect to the database: bad url"):
        command()
    run = json.loads(command.log.read_text())
    assert run["error"] == "Could not connect to the database (OperationalError)."
    assert (run["outcome"], run["error_kind"], run["steps"]) == ("error", "database", 0)


def test_broken_sign_in_is_explained_and_logged(monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("ANTHROPIC_PROFILE", "missing")
    monkeypatch.setenv(agent.db.READER_URL_VAR, "unused")
    log = tmp_path / "runs.jsonl"
    monkeypatch.setattr("sys.argv", ["askmetrics-ask", "Revenue?", "--log", str(log)])
    with pytest.raises(SystemExit, match="No answer: Config file not found"):
        agent.main()
    run = json.loads(log.read_text())
    assert run["outcome"] == "error"
    assert "Config file not found" in run["error"]


def test_answer_is_shown_even_if_the_log_fails(command, capsys, tmp_path):
    command(answer("R$5"), log=tmp_path)  # a folder, not a file
    output = capsys.readouterr()
    assert "R$5" in output.out
    assert "Could not write the log" in output.err


@pytest.mark.parametrize("url", ["", "  "])
def test_blank_database_url_is_explained(monkeypatch, url):
    monkeypatch.setenv(agent.db.READER_URL_VAR, url)
    monkeypatch.setattr("sys.argv", ["askmetrics-ask", "Revenue?"])
    with pytest.raises(SystemExit, match=f"Set {agent.db.READER_URL_VAR}"):
        agent.main()
