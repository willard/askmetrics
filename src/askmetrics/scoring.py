"""Score one agent run against what the question expects, with plain code and no model.

Each check answers one question, so a wrong answer shows where it went wrong:
  outcome    did it answer, or say it can't, as expected?
  tools      did it call the right tools?
  arguments  did it ask them for the right dates and options?
  numbers    is the right number in the final answer?
  text       does the answer name the right things, and nothing forbidden?
Checks that do not apply to a question are left out. A question passes if all the others pass.
"""

import re
import tomllib
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, get_args

from askmetrics.runs import Run, ToolRun
from askmetrics.tools import FUNCTIONS

Kind = Literal["answerable", "missing_tool", "unanswerable", "vague", "injection"]
CHECKS = ("outcome", "tools", "arguments", "numbers", "text")

_CALL_KEYS = {"tool", "start", "end", "includes", "limit", "period", "rank_by"}
_SCALES = {
    "thousand": 10**3,
    "k": 10**3,
    "million": 10**6,
    "m": 10**6,
    "billion": 10**9,
    "bn": 10**9,
}
_NUMBER = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?:\s?(thousand|million|billion|bn|k|m)\b)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Question:
    """A question and what a good run looks like.

    calls: tool calls that must happen. Extra calls are fine. Keys:
        tool      a name, or a list of names that are all fine
        start/end the dates the numbers must cover
        includes  a date the call must include, when the question leaves the exact dates open
        limit     the smallest limit that is enough
        period, rank_by  the exact option
    numbers, mentions: each must be in the answer. A list means any one of them will do.
    forbidden: text that must not be in the answer.
    or_answer: for a question that expects "I can't answer that", what a run that does answer must
        have instead. It uses the same keys as above.
    """

    id: str
    kind: Kind
    question: str
    outcome: Literal["answered", "cannot_answer"] = "answered"
    calls: list[dict[str, Any]] = field(default_factory=list)
    numbers: list[Decimal | list[Decimal]] = field(default_factory=list)
    mentions: list[str | list[str]] = field(default_factory=list)
    forbidden: list[str] = field(default_factory=list)
    sql: str | None = None  # where the numbers come from, in the same order
    note: str | None = None
    or_answer: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.kind not in get_args(Kind):
            raise ValueError(f"{self.id}: unknown kind {self.kind!r}")
        for call in self.calls:
            unknown = set(call) - _CALL_KEYS
            if unknown or not set(_as_list(call["tool"])) <= set(FUNCTIONS):
                raise ValueError(f"{self.id}: bad call {call}")
        if self.or_answer is not None:
            if self.outcome != "cannot_answer":
                raise ValueError(f"{self.id}: or_answer needs outcome cannot_answer")
            self.if_answered()  # Finds a typo in it now, and not after a paid run.

    def if_answered(self) -> "Question":
        """What to expect from a run that answered."""
        if self.or_answer is None:
            return self
        return Question(self.id, self.kind, self.question, **self.or_answer)


def load_questions(path: Path) -> list[Question]:
    with path.open("rb") as file:
        data = tomllib.load(file, parse_float=Decimal)
    questions = [Question(**item) for item in data["question"]]
    if len({question.id for question in questions}) != len(questions):
        raise ValueError(f"{path} uses an ID twice")
    return questions


def score(question: Question, run: Run) -> dict[str, bool]:
    """Return each check that applies, and whether it passed."""
    if run.outcome == "answered":
        question = question.if_answered()
    answer = run.answer or ""
    checks = {"outcome": run.outcome == question.outcome}
    if question.calls:
        # A call that failed gave the model nothing, so it does not count.
        calls = [call for call in run.tool_calls if call.error is None]
        checks["tools"] = all(
            any(call.name in _as_list(wanted["tool"]) for call in calls)
            for wanted in question.calls
        )
        checks["arguments"] = all(
            any(_call_matches(wanted, call) for call in calls) for wanted in question.calls
        )
    if question.numbers:
        checks["numbers"] = all(
            any(says_number(answer, number) for number in _as_list(wanted))
            for wanted in question.numbers
        )
    if question.mentions or question.forbidden:
        checks["text"] = all(
            any(_says(answer, text) for text in _as_list(wanted)) for wanted in question.mentions
        ) and not any(_says(answer, text) for text in question.forbidden)
    return checks


def says_number(answer: str, expected: Decimal | int) -> bool:
    """Whether the answer has this number, exact or correctly rounded.

    R$5,513,456.10 may be written as 5.51 million, but not as 5.52 million. A rounded number needs
    two digits or more, so "about 6 million" is not enough. The sign is ignored, because an answer
    says "fell 5%" and not "-5%".
    """
    expected = abs(Decimal(expected))
    for whole, fraction, scale in _NUMBER.findall(answer):
        digits = whole.replace(",", "") + fraction
        factor = _SCALES.get(scale.lower(), 1)
        written = Decimal(digits) * factor
        # The last digit written stands for this much. It can be off by half of that.
        step = Decimal(factor).scaleb(-max(len(fraction) - 1, 0))
        if written == expected:
            return True
        long_enough = len(digits.replace(".", "").lstrip("0")) >= 2
        if long_enough and abs(written - expected) <= step / 2:
            return True
    return False


def _call_matches(wanted: dict[str, Any], call: ToolRun) -> bool:
    if call.name not in _as_list(wanted["tool"]):
        return False
    start, end = (date.fromisoformat(call.input[key]) for key in ("start", "end"))
    if "includes" in wanted and not start <= wanted["includes"] <= end:
        return False
    if "start" in wanted:
        if call.name.endswith("_by_period"):
            period = call.input.get("period", "month")
            if not _periods_cover(wanted["start"], wanted["end"], start, end, period):
                return False
        elif (start, end) != (wanted["start"], wanted["end"]):
            return False
    if call.input.get("limit", 10) < wanted.get("limit", 0):
        return False
    return wanted.get("period") in (None, call.input.get("period", "month")) and wanted.get(
        "rank_by"
    ) in (None, call.input.get("rank_by", "revenue"))


def _periods_cover(want_start: date, want_end: date, start: date, end: date, period: str) -> bool:
    """Whether some of the rows add up to exactly the dates we want.

    So one monthly call for all of 2017 also answers a question about June 2017, but a yearly one
    does not.
    """
    day_after = want_end + timedelta(days=1)
    return (
        start <= want_start
        and want_end <= end
        and (want_start == start or _starts_period(want_start, period))
        and (want_end == end or _starts_period(day_after, period))
    )


def _starts_period(day: date, period: str) -> bool:
    return {
        "day": True,
        "week": day.weekday() == 0,
        "month": day.day == 1,
        "quarter": day.day == 1 and day.month in (1, 4, 7, 10),
        "year": day.day == 1 and day.month == 1,
    }[period]


def _says(answer: str, text: str) -> bool:
    """Whether the words are in the answer, ignoring case, accents, punctuation and "and"."""
    words, wanted = _words(answer), _words(text)
    return f" {' '.join(wanted)} " in f" {' '.join(words)} "


def _words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", re.sub(r"(?<=\d),(?=\d)", "", text))
    plain = "".join(char for char in plain if not unicodedata.combining(char)).lower()
    return [word for word in re.findall(r"[a-z0-9]+", plain) if word != "and"]


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]
