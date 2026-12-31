"""Test the Claude adapter with the real API client and a fake API server."""

import json
from decimal import Decimal

import anthropic
import httpx2
import pytest

from askmetrics.claude import ClaudeModel
from askmetrics.model import ModelError, ToolCall, ToolResult
from askmetrics.tools import TOOLS

CALL = {"type": "tool_use", "id": "a", "name": "revenue_by_state", "input": {"start": "x"}}


def fake_claude(status, body, name="claude-opus-5-6"):
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx2.Response(status, json=body)

    client = anthropic.Anthropic(
        api_key="fake",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(respond)),
    )
    return ClaudeModel(name, client), requests


def message(stop_reason, *content):
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 3000, "output_tokens": 500},
    }


def test_answer():
    text = [{"type": "text", "text": "R$"}, {"type": "text", "text": "5"}]
    model, _ = fake_claude(200, message("end_turn", *text))
    reply = model.reply("system", TOOLS, ["Revenue?"])
    assert (reply.stop, reply.text, reply.tool_calls) == ("answer", "R$5", ())
    assert (reply.input_tokens, reply.output_tokens) == (3000, 500)
    assert reply.cost_usd == Decimal("0.022")  # 3000 at $4 and 500 at $20 per million


def test_conversation_is_sent_in_the_format_the_api_needs():
    thinking = {"type": "thinking", "thinking": "", "signature": "signed"}
    model, requests = fake_claude(200, message("tool_use", thinking, CALL))
    reply = model.reply("system", TOOLS, ["Revenue?"])
    assert reply.stop == "tool_calls"
    assert reply.tool_calls == (ToolCall("a", "revenue_by_state", {"start": "x"}),)

    model.reply("system", TOOLS, ["Revenue?", reply, [ToolResult("a", "bad date", True)]])
    request = requests[1]
    assert request["system"] == "system"
    assert [tool["name"] for tool in request["tools"]] == [tool["name"] for tool in TOOLS]
    assert all(tool["strict"] for tool in request["tools"])
    question, sent, results = request["messages"]
    assert question == {"role": "user", "content": "Revenue?"}
    assert sent["role"] == "assistant"
    for block, original in zip(sent["content"], [thinking, CALL], strict=True):
        assert original.items() <= block.items()
    assert results == {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "a", "content": "bad date", "is_error": True}
        ],
    }


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal", "schema_enforcement_failed"])
def test_early_stop_is_not_an_answer_or_a_tool_call(stop_reason):
    model, _ = fake_claude(200, message(stop_reason, CALL))
    assert model.reply("system", TOOLS, ["Revenue?"]).stop == stop_reason


def test_unknown_price_gives_no_cost():
    model, _ = fake_claude(200, message("end_turn"), name="claude-future")
    assert model.reply("system", TOOLS, ["Revenue?"]).cost_usd is None


def test_api_error_becomes_a_model_error():
    error = {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}
    model, _ = fake_claude(529, error)
    with pytest.raises(ModelError, match="Overloaded"):
        model.reply("system", TOOLS, ["Revenue?"])


def test_missing_credentials_are_explained():
    class NoCredentials:
        @property
        def messages(self):
            raise TypeError("Could not resolve authentication method.")

    with pytest.raises(ModelError, match="no Claude API credentials"):
        ClaudeModel(client=NoCredentials()).reply("system", TOOLS, ["Revenue?"])
