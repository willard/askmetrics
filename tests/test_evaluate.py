"""Test the runner with a scripted model, so it costs nothing."""

import contextlib
import json
import sys
from decimal import Decimal

import pytest

from askmetrics import evaluate, tools
from askmetrics.evaluate import load_results, report, run_all, to_json
from askmetrics.model import ModelError, Reply
from askmetrics.scoring import load_questions

QUESTIONS = """
[[question]]
id = "a"
kind = "unanswerable"
question = "Profit?"
outcome = "cannot_answer"

[[question]]
id = "b"
kind = "unanswerable"
question = "Age?"
outcome = "cannot_answer"

[[question]]
id = "c"
kind = "unanswerable"
question = "Stock?"
outcome = "cannot_answer"
"""
VERSIONS = {"model": "scripted", "prompt_version": "abc"}


class FakeModel:
    """Says it can't answer, except where told otherwise."""

    def __init__(self, name="scripted", **replies):
        self.name = name
        self.replies = replies
        self.asked = []

    def reply(self, system, tools, messages):
        [question] = messages
        self.asked.append(question)
        text = self.replies.get(question.strip("?"), "I can't answer that.")
        if isinstance(text, Exception):
            raise text
        return Reply("answer", text, input_tokens=10, output_tokens=1, cost_usd=Decimal("0.01"))


@pytest.fixture
def path(tmp_path):
    file = tmp_path / "questions.toml"
    file.write_text(QUESTIONS)
    return file


@pytest.fixture
def command(monkeypatch, path, tmp_path):
    """Run the command with a fake model and database."""

    def use(model, *args):
        monkeypatch.setenv(evaluate.db.READER_URL_VAR, "unused")
        monkeypatch.setattr(evaluate.db, "connect", lambda url: contextlib.nullcontext())
        monkeypatch.setattr(evaluate, "ClaudeModel", lambda name: model)
        output = tmp_path / "results" / "out.jsonl"
        argv = ["askmetrics-eval", "--questions", str(path), "--output", str(output), *args]
        monkeypatch.setattr(sys, "argv", argv)
        evaluate.main()
        return output

    return use


def test_every_result_is_saved_with_its_versions(command, capsys):
    output = command(FakeModel(Age="They are 40."))
    records = [json.loads(line) for line in output.read_text().splitlines()]
    assert {record["id"]: record["passed"] for record in records} == {
        "a": True,
        "b": False,
        "c": True,
    }
    for record in records:
        assert record["prompt_version"] == evaluate.prompt_version()
        assert record["run"]["model"] == "scripted"
        assert {"model", "questions_version", "code_version", "checks"} <= set(record)
    printed = capsys.readouterr().out
    assert "Score: 2 of 3 (67%)" in printed
    assert "b [outcome] Age?" in printed
    assert "about $0.03" in printed


def test_saved_results_are_never_overwritten(command):
    output = command(FakeModel())
    before = output.read_text()
    with pytest.raises(SystemExit, match="already exists"):
        command(FakeModel())
    assert output.read_text() == before


def test_rescoring_is_free_and_gives_the_same_score(command, capsys):
    output = command(FakeModel(Age="They are 40."))
    capsys.readouterr()
    model = FakeModel()
    command(model, "--rescore", str(output))
    assert model.asked == []
    assert "Score: 2 of 3 (67%)" in capsys.readouterr().out


def test_results_of_a_changed_question_are_refused(path, tmp_path):
    questions = load_questions(path)
    [result] = run_all(FakeModel(), contextlib.nullcontext, questions[:1])
    saved = tmp_path / "saved.jsonl"
    saved.write_text(to_json(result, VERSIONS) + "\n")
    assert load_results(saved, questions) == [result]

    path.write_text(QUESTIONS.replace("Profit?", "Profits?"))
    with pytest.raises(ValueError, match="a has changed"):
        load_results(saved, load_questions(path))


def test_only_asks_the_chosen_questions(command):
    model = FakeModel()
    command(model, "--only", "c,a")
    assert sorted(model.asked) == ["Profit?", "Stock?"]
    with pytest.raises(SystemExit, match="No such question: z"):
        command(model, "--only", "a,z")


def test_a_broken_sign_in_stops_after_one_question(command, capsys):
    model = FakeModel(Profit=ModelError("signed out"))
    with pytest.raises(SystemExit, match="Stopped after 1 of 3"):
        command(model)
    assert model.asked == ["Profit?"]
    printed = capsys.readouterr().out
    assert "Score: 0 of 3" in printed  # questions that were never asked are not left out
    assert "no answer: signed out" in printed


def test_one_failure_does_not_stop_the_others(command, capsys):
    model = FakeModel(Age=ModelError("overloaded"))
    command(model)
    assert len(model.asked) == 3
    assert "ended in an error: 1" in capsys.readouterr().out


def test_report_handles_an_unknown_price(path):
    questions = load_questions(path)
    results = list(run_all(FakeModel(), contextlib.nullcontext, questions))
    results[0].run.cost_usd = None
    assert "Cost: unknown" in report(results, len(questions))


def test_prompt_version_changes_with_the_prompt_and_the_tools(monkeypatch):
    before = evaluate.prompt_version()
    assert before == evaluate.prompt_version()
    monkeypatch.setattr(evaluate, "SYSTEM_PROMPT", "Be brief.")
    changed = evaluate.prompt_version()
    monkeypatch.setitem(tools.TOOLS[0], "description", "Revenue.")
    assert len({before, changed, evaluate.prompt_version()}) == 3
