"""Test the loop with the real API client and a fake API server. No request leaves the machine."""

import contextlib
import json

import anthropic
import httpx2
import pytest

from askmetrics import agent
from askmetrics.agent import AgentError, ToolCall, ask
from askmetrics.tools import FUNCTIONS

QUARTER = {"start": "2018-01-01", "end": "2018-03-31", "period": "quarter"}


def text(value):
    return {"type": "text", "text": value}


def call(call_id, name, tool_input):
    return {"type": "tool_use", "id": call_id, "name": name, "input": tool_input}


class FakeAPI:
    """Replies from a script and rejects conversations that the real API would reject."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []
        self.client = anthropic.Anthropic(
            api_key="fake",
            max_retries=0,
            http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(self.reply)),
        )

    def reply(self, request):
        body = json.loads(request.content)
        self.requests.append(body)
        self.check_every_call_is_answered(body["messages"])
        stop_reason, *content = self.replies.pop(0)
        return httpx2.Response(
            200,
            json={
                "id": f"msg_{len(self.requests)}",
                "type": "message",
                "role": "assistant",
                "model": body["model"],
                "content": content,
                "stop_reason": stop_reason,
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    @staticmethod
    def check_every_call_is_answered(messages):
        assert messages[0]["role"] == "user"
        for message, following in zip(messages, messages[1:], strict=False):
            if message["role"] == "assistant":
                calls = [b["id"] for b in message["content"] if b["type"] == "tool_use"]
                assert following["role"] == "user"
                assert [b["tool_use_id"] for b in following["content"]] == calls


def test_answer_without_tools():
    api = FakeAPI(("end_turn", text("I cannot "), text("answer that.")))
    answer = ask(api.client, None, "What was our profit?")
    assert answer.text == "I cannot answer that."
    assert answer.tool_calls == []
    [request] = api.requests
    assert request["messages"] == [{"role": "user", "content": "What was our profit?"}]
    assert [tool["name"] for tool in request["tools"]] == list(FUNCTIONS)


def test_tool_result_goes_back_to_the_model(db):
    thinking = {"type": "thinking", "thinking": "", "signature": "signed"}
    first_reply = [thinking, text("Checking."), call("a", "revenue_by_period", QUARTER)]
    api = FakeAPI(("tool_use", *first_reply), ("end_turn", text("R$100.00")))
    answer = ask(api.client, db, "Revenue in early 2018?")

    assert answer.text == "R$100.00"
    assert answer.tool_calls == [ToolCall("revenue_by_period", QUARTER, False)]
    question, reply, results = api.requests[1]["messages"]
    assert question == {"role": "user", "content": "Revenue in early 2018?"}
    for sent, received in zip(reply["content"], first_reply, strict=True):
        assert received.items() <= sent.items()
    [result] = results["content"]
    assert result["is_error"] is False
    assert json.loads(result["content"])[0]["revenue"] == "100.00"


def test_several_calls_are_answered_in_one_message(db):
    api = FakeAPI(
        (
            "tool_use",
            call("a", "revenue_by_period", QUARTER),
            call("b", "revenue_by_period", {**QUARTER, "end": "2018-01-31"}),
        ),
        ("end_turn", text("Done.")),
    )
    ask(api.client, db, "Compare")
    results = api.requests[1]["messages"][2]["content"]
    assert [result["tool_use_id"] for result in results] == ["a", "b"]
    assert [json.loads(r["content"])[0]["revenue"] for r in results] == ["100.00", "50.00"]


def test_model_can_correct_a_mistake(db):
    api = FakeAPI(
        ("tool_use", call("a", "revenue_by_period", {**QUARTER, "start": "early 2018"})),
        ("tool_use", call("b", "revenue_by_period", QUARTER)),
        ("end_turn", text("R$100.00")),
    )
    answer = ask(api.client, db, "Revenue?")
    assert [tool_call.is_error for tool_call in answer.tool_calls] == [True, False]
    [error] = api.requests[1]["messages"][2]["content"]
    assert error["is_error"] is True
    assert "Invalid input" in error["content"]
    assert len(api.requests[2]["messages"]) == 5


@pytest.mark.parametrize("url", ["", "  "])
def test_blank_database_url_is_explained(monkeypatch, url):
    monkeypatch.setenv(agent.db.READER_URL_VAR, url)
    monkeypatch.setattr("sys.argv", ["askmetrics-ask", "Revenue?"])
    with pytest.raises(SystemExit, match=f"Set {agent.db.READER_URL_VAR}"):
        agent.main()


def test_missing_credentials_are_explained(monkeypatch):
    def no_credentials(*_):
        raise TypeError("Could not resolve authentication method.")

    monkeypatch.setenv(agent.db.READER_URL_VAR, "unused")
    monkeypatch.setattr("sys.argv", ["askmetrics-ask", "Revenue?"])
    monkeypatch.setattr(agent.db, "connect", lambda url: contextlib.nullcontext())
    monkeypatch.setattr(agent, "ask", no_credentials)
    with pytest.raises(SystemExit, match="no Claude API credentials"):
        agent.main()


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal", "schema_enforcement_failed"])
def test_tools_do_not_run_when_the_model_stops_early(monkeypatch, stop_reason):
    monkeypatch.setattr(agent, "run_tool", lambda *_: pytest.fail("a tool ran"))
    api = FakeAPI((stop_reason, call("a", "revenue_by_period", QUARTER)))
    with pytest.raises(AgentError, match=stop_reason):
        ask(api.client, None, "Revenue?")


def test_empty_answer_is_an_error():
    with pytest.raises(AgentError, match="without an answer"):
        ask(FakeAPI(("end_turn",)).client, None, "Revenue?")


def test_endless_tool_calls_are_stopped(monkeypatch):
    runs = []
    monkeypatch.setattr(agent, "run_tool", lambda *_: runs.append(1) or ("[]", False))
    replies = [("tool_use", call(str(n), "revenue_by_state", {})) for n in range(50)]
    api = FakeAPI(*replies)
    with pytest.raises(AgentError, match="No answer after 10 turns"):
        ask(api.client, None, "Revenue?")
    assert len(api.requests) == agent.MAX_TURNS
    assert len(runs) == agent.MAX_TURNS - 1  # nobody would see the last results
