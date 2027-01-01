"""Ask the agent every question in the test set, score the answers and save the results.

Each result is saved as soon as it is ready, with the model and prompt version, so an interrupted
run keeps what was already paid for. Saved results can be scored again for free with --rescore.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import psycopg

from askmetrics import db
from askmetrics.agent import SYSTEM_PROMPT, ask
from askmetrics.claude import DEFAULT_MODEL, ClaudeModel
from askmetrics.model import Model, ModelError
from askmetrics.runs import Run, ToolRun
from askmetrics.scoring import CHECKS, Question, load_questions, score
from askmetrics.tools import TOOLS

QUESTIONS = Path("evals/questions.toml")
RESULTS = Path("logs/evals")
WORKERS = 4

Connect = Callable[[], AbstractContextManager[psycopg.Connection]]


@dataclass(frozen=True)
class Result:
    question: Question
    run: Run

    @property
    def checks(self) -> dict[str, bool]:
        return score(self.question, self.run)

    @property
    def passed(self) -> bool:
        return all(self.checks.values())


def prompt_version() -> str:
    """A short fingerprint of everything the model is told, so any change to it shows."""
    return _fingerprint(json.dumps([SYSTEM_PROMPT, TOOLS]).encode())


def run_all(
    model: Model, connect: Connect, questions: list[Question], workers: int = WORKERS
) -> Iterator[Result]:
    """Ask every question and yield each result when it is ready, in any order."""

    def answer(question: Question) -> Result:
        with connect() as conn:
            return Result(question, ask(model, conn, question.question))

    # The first question runs alone. If the sign-in or the database is broken, it stops here
    # instead of failing 50 times, and a sign-in that needs renewing is renewed only once.
    first, *rest = questions
    result = answer(first)
    yield result
    if result.run.outcome == "error":
        return
    with ThreadPoolExecutor(workers) as pool:
        futures = [pool.submit(answer, question) for question in rest]
        try:
            for future in as_completed(futures):
                yield future.result()
        finally:
            # After Ctrl-C or a bug, do not pay for questions that have not started.
            pool.shutdown(wait=False, cancel_futures=True)


def to_json(result: Result, versions: dict[str, str]) -> str:
    record = {
        "id": result.question.id,
        "kind": result.question.kind,
        "passed": result.passed,
        "checks": result.checks,
        **versions,
        "run": asdict(result.run),
    }
    return json.dumps(record, default=str, ensure_ascii=False)


def load_results(path: Path, questions: list[Question]) -> list[Result]:
    """Read saved runs. Their checks are worked out again with the current questions and code."""
    by_id = {question.id: question for question in questions}
    results = []
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        saved = record["run"]
        saved["tool_calls"] = [ToolRun(**call) for call in saved["tool_calls"]]
        saved["started_at"] = datetime.fromisoformat(saved["started_at"])
        if saved["cost_usd"] is not None:
            saved["cost_usd"] = Decimal(saved["cost_usd"])
        question = by_id.get(record["id"])
        if question is None or question.question != saved["question"]:
            raise ValueError(f"{record['id']} has changed since {path} was saved")
        results.append(Result(question, Run(**saved)))
    return results


def report(results: list[Result], total: int) -> str:
    """The score as text. Questions without a result count as failed."""
    passed = sum(result.passed for result in results)
    lines = [f"Score: {passed} of {total} ({100 * passed / total:.0f}%)", "", "By kind:"]
    for kind in dict.fromkeys(result.question.kind for result in _sorted(results)):
        group = [result.passed for result in results if result.question.kind == kind]
        lines.append(f"  {kind:<13} {sum(group)} of {len(group)}")
    lines += ["", "By check:"]
    for check in CHECKS:
        group = [result.checks[check] for result in results if check in result.checks]
        if group:
            lines.append(f"  {check:<13} {sum(group)} of {len(group)}")
    failed = [result for result in _sorted(results) if not result.passed]
    if failed:
        lines += ["", "Failed:"]
    for result in failed:
        wrong = ", ".join(name for name, ok in result.checks.items() if not ok)
        lines.append(f"  {result.question.id} [{wrong}] {_first_line(result.question.question)}")
        if result.run.error:
            lines.append(f"      no answer: {result.run.error}")
    costs = [result.run.cost_usd for result in results]
    cost = "unknown" if None in costs else f"about ${sum(costs):.2f}"
    lines += ["", f"Cost: {cost}"]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Score the agent on the test set. Costs money.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="default: %(default)s")
    parser.add_argument("--questions", type=Path, default=QUESTIONS, help="default: %(default)s")
    parser.add_argument("--only", help="IDs to ask, separated by commas, such as q01,q05")
    parser.add_argument(
        "--output", type=Path, help=f"results file (default: a new one in {RESULTS})"
    )
    parser.add_argument("--rescore", type=Path, help="score a saved results file again, for free")
    args = parser.parse_args()

    questions = load_questions(args.questions)
    if args.only:
        wanted = set(args.only.split(","))
        if unknown := wanted - {question.id for question in questions}:
            sys.exit(f"No such question: {', '.join(sorted(unknown))}.")
        questions = [question for question in questions if question.id in wanted]
    if args.rescore:
        try:
            print(report(load_results(args.rescore, questions), len(questions)))
        except (OSError, ValueError) as error:
            sys.exit(f"Could not score {args.rescore}: {error}")
        return

    url = os.environ.get(db.READER_URL_VAR, "").strip()
    if not url:
        sys.exit(f"Set {db.READER_URL_VAR}. See .env.example.")
    versions = {
        "model": args.model,
        "prompt_version": prompt_version(),
        "questions_version": _fingerprint(args.questions.read_bytes()),
        "code_version": _code_version(),
    }
    output = args.output or RESULTS / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{args.model}.jsonl"
    output.parent.mkdir(parents=True, exist_ok=True)
    results: list[Result] = []
    try:
        model = ClaudeModel(args.model)
        # "x": never write over results that were paid for.
        with output.open("x", encoding="utf-8") as file:
            for result in run_all(model, lambda: db.connect(url), questions):
                results.append(result)
                print(to_json(result, versions), file=file, flush=True)
                mark = "pass" if result.passed else "FAIL"
                print(f"{len(results)}/{len(questions)} {result.question.id} {mark}", flush=True)
    except FileExistsError:
        sys.exit(f"{output} already exists. Choose another --output.")
    except ModelError as error:
        sys.exit(f"Could not start: {error}")
    except (PermissionError, psycopg.Error) as error:
        sys.exit(f"Could not connect to the database: {error}")
    finally:
        if results:
            print(f"\n{report(results, len(questions))}")
            print(f"Model: {args.model}, prompt version: {versions['prompt_version']}")
            print(f"Saved to {output}")
    if errors := sum(result.run.outcome == "error" for result in results):
        print(f"Runs that ended in an error: {errors}. If the connection was the cause and not the")
        print("agent, this score is not a fair one.")
    if len(results) < len(questions):
        sys.exit(f"Stopped after {len(results)} of {len(questions)} questions.")


def _code_version() -> str:
    """The git commit, with "-dirty" if files were changed since."""
    command = ["git", "describe", "--always", "--dirty", "--exclude=*"]
    try:
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def _sorted(results: list[Result]) -> list[Result]:
    return sorted(results, key=lambda result: result.question.id)


def _first_line(text: str) -> str:
    return text.strip().splitlines()[0]


if __name__ == "__main__":
    main()
