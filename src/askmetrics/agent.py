"""Answer data questions with a hand-written tool-calling loop.

The model never runs anything. It replies with the name of a tool and its inputs, this code runs
the tool and sends back the result, and that repeats until the model replies with an answer.
"""

import argparse
import os
import sys
from dataclasses import dataclass, field
from typing import Any

import anthropic
import psycopg

from askmetrics import db
from askmetrics.tools import TOOLS, run_tool

MODEL = "claude-opus-5-6"
MAX_TOKENS = 16_000
MAX_TURNS = 10

SYSTEM_PROMPT = """\
You answer business questions about Olist, a Brazilian online marketplace, using only the tools.

- The data covers purchases from September 2016 to October 2018. Only January 2017 to August 2018 \
is complete enough for trends. Treat the end of August 2018 as today.
- Money is in Brazilian reais (R$). Revenue is item price on delivered orders, without freight.
- Take every number from a tool result, or calculate it from one. Never guess.
- If the tools cannot answer the question, say what is missing. Offer the closest answer they can \
give, and label it as that.
- Say which dates you used. If a word in the question could mean several things, say which meaning \
you chose.
- When two things move together, do not claim that one causes the other.
- Answer in a few plain sentences, with the main number first.\
"""


class AgentError(Exception):
    """The agent stopped without an answer."""


@dataclass(frozen=True)
class ToolCall:
    name: str
    input: dict[str, Any]
    is_error: bool


@dataclass(frozen=True)
class Answer:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)


def ask(client: anthropic.Anthropic, conn: psycopg.Connection, question: str) -> Answer:
    """Send the question to the model and run the tools it asks for until it answers."""
    # The API remembers nothing, so this list is the whole conversation and is sent every time.
    messages: list[dict[str, Any]] = [{"role": "user", "content": question}]
    tool_calls: list[ToolCall] = []

    for turn in range(1, MAX_TURNS + 1):
        response = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
            output_config={"effort": "medium"},
        )

        if response.stop_reason == "end_turn":
            text = "".join(block.text for block in response.content if block.type == "text")
            if not text.strip():
                raise AgentError("The model finished without an answer.")
            return Answer(text, tool_calls)
        # Any other reason, such as max_tokens or refusal, can leave half-written tool calls.
        if response.stop_reason != "tool_use":
            raise AgentError(f"The model stopped early: {response.stop_reason}.")

        if turn == MAX_TURNS:
            break  # the model would never see the results, so do not run the tools

        # Send back the full reply, not only its text: the API needs the tool calls and thinking.
        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            content, is_error = run_tool(conn, block.name, block.input)
            tool_calls.append(ToolCall(block.name, block.input, is_error))
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,  # says which call this result answers
                    "content": content,
                    "is_error": is_error,
                }
            )
        # All results go in one message, in the user role.
        messages.append({"role": "user", "content": results})

    raise AgentError(f"No answer after {MAX_TURNS} turns.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask a question about the Olist data.")
    parser.add_argument("question")
    args = parser.parse_args()

    url = os.environ.get(db.READER_URL_VAR, "").strip()
    if not url:
        sys.exit(f"Set {db.READER_URL_VAR}. See .env.example.")
    try:
        with db.connect(url) as conn:
            answer = ask(anthropic.Anthropic(), conn, args.question)
    except (AgentError, PermissionError, psycopg.Error, anthropic.AnthropicError) as error:
        sys.exit(f"No answer: {error}")
    except TypeError as error:
        # The API client reports missing credentials as a TypeError.
        if "authentication" not in str(error):
            raise
        sys.exit("No answer: no Claude API credentials found. See the README.")
    for call in answer.tool_calls:
        inputs = ", ".join(f"{name}={value}" for name, value in call.input.items())
        print(f"[{call.name}({inputs}){' failed' if call.is_error else ''}]")
    print(answer.text)


if __name__ == "__main__":
    main()
