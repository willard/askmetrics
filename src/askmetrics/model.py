"""The one interface between the agent and a model provider.

The agent only uses the types in this file. To use another provider, write a class with a name and
a reply() method, like ClaudeModel in claude.py, and pass it to agent.ask().
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol


@dataclass(frozen=True)
class ToolCall:
    """A tool the model wants to run."""

    id: str
    name: str
    input: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    """What the tool returned. call_id says which call it belongs to."""

    call_id: str
    content: str
    is_error: bool


@dataclass(frozen=True)
class Reply:
    """One reply from the model."""

    # "answer", "tool_calls", "refusal" if the provider declined for safety reasons, or the
    # provider's own word for stopping early.
    stop: str
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal | None = None  # None if the price is not known
    raw: Any = None  # the provider's own version, which it may need back unchanged


# A conversation is the question, then replies and tool results in turn.
Message = str | Reply | list[ToolResult]


class ModelError(Exception):
    """The provider could not be reached or refused the request."""


class Model(Protocol):
    name: str

    def reply(self, system: str, tools: list[dict[str, Any]], messages: list[Message]) -> Reply:
        """Send the whole conversation and return the next reply, or raise ModelError."""
        ...
