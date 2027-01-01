"""Answer data questions with a hand-written tool-calling loop.

The model never runs anything. It replies with the name of a tool and its inputs, this code runs
the tool and sends back the result, and that repeats until the model replies with an answer.
"""

import argparse
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from askmetrics import db, runs
from askmetrics.claude import DEFAULT_MODEL, ClaudeModel
from askmetrics.model import Message, Model, ModelError, ToolResult
from askmetrics.runs import Run, ToolRun
from askmetrics.tools import DATA_NOTES, TOOLS, run_tool

MAX_STEPS = 10
CANNOT_ANSWER = "I can't answer that"
REFUSED = (
    f"{CANNOT_ANSWER}. The AI provider's safety checks declined this request. "
    "If it is a normal question about the data, try asking it in other words."
)

SYSTEM_PROMPT = f"""\
You answer business questions about Olist, a Brazilian online marketplace, using only the tools.

{DATA_NOTES}
- Take every number from a tool result, or calculate it from one. Never guess.
- If no tool can answer the question, start your reply with exactly "{CANNOT_ANSWER}". Then say \
what is missing, and offer the closest thing the tools can answer, labeled as that. Do this for \
questions that are not about this data too.
- If the tools can answer the question, or a useful part of it, do not use that phrase. Answer, \
and say what is missing.
- Say which dates you used. If a word in the question could mean several things, say which meaning \
you chose.
- When two things move together, do not claim that one causes the other.
- Answer in a few plain sentences, with the main number first.\
"""


class AgentError(Exception):
    """The agent stopped without an answer."""


def ask(
    model: Model,
    conn: psycopg.Connection,
    question: str,
    max_steps: int = MAX_STEPS,
    run: Run | None = None,
) -> Run:
    """Ask the model, running the tools it calls, and return a record of what happened.

    Failures are part of the record: the outcome is "error" and error says why.
    Pass a run to have it filled in, which keeps the record even if ask() is interrupted.
    """
    if run is None:
        run = Run(question, model.name, started_at=datetime.now(UTC))
    run.model = model.name
    start = time.monotonic()
    try:
        run.answer = _loop(model, conn, run, max_steps)
        run.outcome = "cannot_answer" if _is_cannot_answer(run.answer) else "answered"
    except AgentError as error:
        run.error, run.error_kind = str(error), "agent"
    except ModelError as error:
        run.error, run.error_kind = str(error), "model"
    except psycopg.Error as error:
        # The model cannot fix the database, so stop instead of paying for more steps.
        run.error, run.error_kind = f"The database failed: {error}", "database"
    finally:
        run.seconds = round(time.monotonic() - start, 2)
    return run


def _loop(model: Model, conn: psycopg.Connection, run: Run, max_steps: int) -> str:
    # The model remembers nothing, so this list is the whole conversation and is sent every time.
    messages: list[Message] = [run.question]

    for step in range(1, max_steps + 1):
        reply = model.reply(SYSTEM_PROMPT, TOOLS, messages)
        run.steps = step
        run.input_tokens += reply.input_tokens
        run.output_tokens += reply.output_tokens
        known = run.cost_usd is not None and reply.cost_usd is not None
        run.cost_usd = run.cost_usd + reply.cost_usd if known else None

        if reply.stop == "answer":
            if not reply.text.strip():
                raise AgentError("The model finished without an answer.")
            return reply.text
        if reply.stop == "refusal":
            return REFUSED  # not the reply's own text, which can be cut off or empty
        # Any other reason, such as a cut-off reply, can leave half-written tool calls.
        if reply.stop != "tool_calls":
            raise AgentError(f"The model stopped early: {reply.stop}.")
        if step == max_steps:
            break  # the model would never see the results, so do not run the tools

        results = []
        for call in reply.tool_calls:
            content, is_error = run_tool(conn, call.name, call.input)
            run.tool_calls.append(ToolRun(call.name, call.input, content if is_error else None))
            results.append(ToolResult(call.id, content, is_error))
        messages += [reply, results]

    raise AgentError(f"No answer after {max_steps} steps.")


def _is_cannot_answer(answer: str) -> bool:
    # Models may write a curly apostrophe or bold text.
    return answer.replace("’", "'").lstrip("*_ \n").lower().startswith(CANNOT_ANSWER.lower())


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask a question about the Olist data.")
    parser.add_argument("question")
    parser.add_argument(
        "--log", type=Path, default=runs.DEFAULT_LOG, help="log file (default: %(default)s)"
    )
    args = parser.parse_args()

    url = os.environ.get(db.READER_URL_VAR, "").strip()
    if not url:
        sys.exit(f"Set {db.READER_URL_VAR}. See .env.example.")

    run = Run(args.question, DEFAULT_MODEL, started_at=datetime.now(UTC))
    try:
        model = ClaudeModel()
        with db.connect(url) as conn:
            ask(model, conn, args.question, run=run)
    except ModelError as error:
        run.error, run.error_kind = str(error), "model"
    except (PermissionError, psycopg.Error) as error:
        # The full message can repeat a mistyped URL, password included, so keep it out of the log.
        run.error = f"Could not connect to the database ({type(error).__name__})."
        run.error_kind = "database"
        sys.exit(f"Could not connect to the database: {error}")
    except BaseException as error:
        # Ctrl-C or a bug. The tokens so far are already paid for, so they belong in the log.
        run.error = f"Stopped by {type(error).__name__}."
        raise
    finally:
        _log(run, args.log)

    for call in run.tool_calls:
        inputs = ", ".join(f"{name}={value}" for name, value in call.input.items())
        print(f"[{call.name}({inputs}){' failed' if call.error else ''}]")
    if run.answer:
        print(run.answer)
    print(_summary(run))
    if run.error:
        sys.exit(f"No answer: {run.error}")


def _log(run: Run, path: Path) -> None:
    try:
        runs.append(run, path)
    except OSError as error:
        print(f"Could not write the log: {error}", file=sys.stderr)


def _summary(run: Run) -> str:
    cost = "unknown cost" if run.cost_usd is None else f"${run.cost_usd:.4f}"
    tokens = run.input_tokens + run.output_tokens
    return f"[{run.steps} steps, {tokens:,} tokens, {cost}, {run.seconds:.1f}s]"


if __name__ == "__main__":
    main()
