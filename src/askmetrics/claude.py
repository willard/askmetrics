"""Claude behind the Model interface. The only file that knows about the Claude API."""

from decimal import Decimal
from typing import Any

import anthropic

from askmetrics.model import Message, ModelError, Reply, ToolCall

DEFAULT_MODEL = "claude-opus-5-6"
MAX_TOKENS = 16_000
# US dollars per million input and output tokens.
# https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-opus-5-6": (Decimal(4), Decimal(20)),
    "claude-sonnet-5-6": (Decimal(2), Decimal(10)),
}
STOPS = {"end_turn": "answer", "tool_use": "tool_calls", "refusal": "refusal"}


class ClaudeModel:
    def __init__(self, name: str = DEFAULT_MODEL, client: anthropic.Anthropic | None = None):
        self.name = name
        try:
            self._client = client or anthropic.Anthropic()
        except anthropic.AnthropicError as error:  # such as a broken sign-in profile
            raise ModelError(str(error)) from error

    def reply(self, system: str, tools: list[dict[str, Any]], messages: list[Message]) -> Reply:
        try:
            response = self._client.messages.create(
                model=self.name,
                max_tokens=MAX_TOKENS,
                system=system,
                # strict: the API makes tool inputs match their schema.
                tools=[{**tool, "strict": True} for tool in tools],
                messages=[_to_claude(message) for message in messages],
                output_config={"effort": "medium"},
            )
        except anthropic.AnthropicError as error:
            raise ModelError(str(error)) from error
        except TypeError as error:
            # The client reports missing credentials as a TypeError.
            if "authentication" not in str(error):
                raise
            raise ModelError("no Claude API credentials found. See the README.") from error

        usage = response.usage
        return Reply(
            stop=STOPS.get(response.stop_reason, str(response.stop_reason)),
            text="".join(block.text for block in response.content if block.type == "text"),
            tool_calls=tuple(
                ToolCall(block.id, block.name, block.input)
                for block in response.content
                if block.type == "tool_use"
            ),
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=self._cost(usage.input_tokens, usage.output_tokens),
            raw=response.content,
        )

    def _cost(self, input_tokens: int, output_tokens: int) -> Decimal | None:
        if self.name not in PRICES:
            return None
        input_price, output_price = PRICES[self.name]
        return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


def _to_claude(message: Message) -> dict[str, Any]:
    if isinstance(message, str):
        return {"role": "user", "content": message}
    if isinstance(message, Reply):
        # The full reply, not only its text: the API needs the tool calls and thinking back.
        return {"role": "assistant", "content": message.raw}
    # All results go in one message, in the user role.
    return {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": result.call_id,
                "content": result.content,
                "is_error": result.is_error,
            }
            for result in message
        ],
    }
