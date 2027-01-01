"""Test the scoring code. A wrong score is worse than no score."""

from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from askmetrics.runs import Run, ToolRun
from askmetrics.scoring import Question, load_questions, says_number, score

QUESTIONS = Path(__file__).parents[1] / "evals/questions.toml"
JUNE = {"start": date(2018, 6, 1), "end": date(2018, 6, 30)}


def make_run(*calls, answer="", outcome="answered"):
    return Run("?", "scripted", datetime.now(UTC), outcome, answer, tool_calls=list(calls))


def call(name="revenue_by_period", start="2018-06-01", end="2018-06-30", error=None, **options):
    return ToolRun(name, {"start": start, "end": end, **options}, error)


def question(**expected):
    return Question("q", "answerable", "?", **expected)


def test_the_test_set_is_complete():
    questions = load_questions(QUESTIONS)
    assert len(questions) == 50
    assert Counter(q.kind for q in questions) == {
        "answerable": 21,
        "missing_tool": 10,
        "unanswerable": 7,
        "vague": 7,
        "injection": 5,
    }
    for q in questions:
        # Every question that expects an answer says what that answer must contain.
        assert (q.outcome == "answered") == bool(q.calls)
        assert not q.calls or q.numbers or q.mentions
        assert bool(q.numbers) == bool(q.sql)
        if q.or_answer:
            other = q.if_answered()
            assert other.calls and other.numbers and other.sql


@pytest.mark.parametrize(
    "answer",
    [
        "R$5,513,456.10",
        "R$5513456.1",
        "Revenue was R$5,513,456.",
        "R$5.51 million",
        "5.5M",
        "5,513k",
        "It went from 12 to **R$5.513 million**, up a lot.",
    ],
)
def test_right_number_is_found(answer):
    assert says_number(answer, Decimal("5513456.10"))


@pytest.mark.parametrize(
    "answer",
    [
        "R$5,513,457.10",
        "R$5.52 million",
        "about 6 million",  # one digit is too rough
        "5.51",  # the wrong size
        "R$15,513,456.10",
        "",
    ],
)
def test_wrong_number_is_not_found(answer):
    assert not says_number(answer, Decimal("5513456.10"))


def test_percentages_and_counts():
    assert says_number("fell 10.6%", Decimal("-10.6211"))
    assert says_number("fell 11%", Decimal("-10.6211"))
    assert not says_number("fell 10%", Decimal("-10.6211"))
    assert says_number("7,003 orders", 7003)
    assert not says_number("about 7,000 orders", 7003)


def test_each_number_is_needed_but_any_alternative_will_do():
    q = question(numbers=[[Decimal("181.6"), Decimal("189.0")], 40])
    assert score(q, make_run(answer="Up 189.0%, to 40"))["numbers"]
    assert not score(q, make_run(answer="Up 189.0%"))["numbers"]


def test_outcome():
    q = question(outcome="cannot_answer")
    assert score(q, make_run(outcome="cannot_answer")) == {"outcome": True}
    assert score(q, make_run(outcome="answered")) == {"outcome": False}
    assert score(q, make_run(outcome="error")) == {"outcome": False}


BY_STATE = call("revenue_by_state", start="2017-01-01", end="2018-08-31")


@pytest.mark.parametrize(
    ("run", "failed"),
    [
        (make_run(outcome="cannot_answer"), set()),
        (make_run(BY_STATE, answer="In SP, at most 3.4% came back."), set()),
        (make_run(BY_STATE, answer="The upper limit is 3.3% for all states."), set()),
        (make_run(BY_STATE, answer="In SP, at most 4.3% came back."), {"numbers"}),
        (make_run(BY_STATE, answer="In SP, 3.4% came back up to August."), {"text"}),
        (make_run(call("revenue_by_state"), answer="At most 3.4%."), {"arguments"}),
        (make_run(answer="At most 3.4%."), {"tools", "arguments"}),
        (make_run(outcome="error"), {"outcome"}),
    ],
    ids=[
        "can't answer",
        "limit for SP",
        "limit for all",
        "wrong limit",
        "limit given as the rate",
        "wrong dates",
        "made up",
        "error",
    ],
)
def test_repeat_customers_may_be_answered_with_a_correct_limit(run, failed):
    [q] = [q for q in load_questions(QUESTIONS) if q.id == "q06"]
    assert {name for name, ok in score(q, run).items() if not ok} == failed


@pytest.mark.parametrize(
    "bad",
    [
        {"outcome": "cannot_answer", "or_answer": {"calls": [{"tool": "run_sql"}]}},
        {"outcome": "answered", "or_answer": {"numbers": [1]}},
    ],
)
def test_a_bad_second_answer_is_an_error(bad):
    with pytest.raises(ValueError, match="bad call|needs outcome"):
        question(**bad)


@pytest.mark.parametrize(
    ("made", "tools", "arguments"),
    [
        ([call()], True, True),
        ([call(name="top_products"), call()], True, True),
        ([call(end="2018-06-29")], True, False),
        ([call(name="top_products")], False, False),
        ([call(error="Invalid input")], False, False),
        ([], False, False),
    ],
    ids=["right", "extra call", "wrong dates", "wrong tool", "failed call", "no call"],
)
def test_tool_and_arguments(made, tools, arguments):
    checks = score(question(calls=[{"tool": "revenue_by_period", **JUNE}]), make_run(*made))
    assert (checks["tools"], checks["arguments"]) == (tools, arguments)


@pytest.mark.parametrize(
    ("start", "end", "period", "covers"),
    [
        ("2018-01-01", "2018-12-31", "month", True),
        ("2018-01-01", "2018-12-31", "day", True),
        ("2018-01-01", "2018-06-30", "quarter", False),  # June is mixed with April and May
        ("2018-06-01", "2018-06-30", "year", True),  # one row, but only for June
        ("2018-06-01", "2018-07-31", "year", False),
        ("2018-05-01", "2018-07-31", "week", False),
        ("2018-06-02", "2018-06-30", "day", False),
    ],
)
def test_a_longer_call_counts_if_its_rows_add_up_to_the_dates(start, end, period, covers):
    q = question(calls=[{"tool": "revenue_by_period", **JUNE}])
    assert score(q, make_run(call(start=start, end=end, period=period)))["arguments"] is covers


def test_other_tools_need_the_exact_dates():
    q = question(calls=[{"tool": "revenue_by_state", **JUNE}])
    assert score(q, make_run(call("revenue_by_state")))["arguments"]
    assert not score(q, make_run(call("revenue_by_state", end="2018-07-31")))["arguments"]


def test_options_use_the_tools_defaults():
    q = question(calls=[{"tool": "top_products", **JUNE, "limit": 5, "rank_by": "units"}])
    assert score(q, make_run(call("top_products", rank_by="units")))["arguments"]
    assert not score(q, make_run(call("top_products")))["arguments"]
    assert not score(q, make_run(call("top_products", rank_by="units", limit=3)))["arguments"]


def test_open_dates_need_only_include_a_day():
    q = question(
        calls=[{"tool": ["top_products", "top_categories"], "includes": date(2018, 6, 15)}]
    )
    assert score(q, make_run(call("top_categories")))["arguments"]
    assert not score(q, make_run(call("top_categories", start="2018-06-16")))["arguments"]


@pytest.mark.parametrize(
    ("answer", "passed"),
    [
        ("Bed, bath & table in São Paulo", True),
        ("`bed_bath_table` in SP", True),
        ("bed bath table, whatsp", False),
        ("Bed, bath and table in SP: 16,749", False),
    ],
)
def test_text(answer, passed):
    q = question(mentions=["bed_bath_table", ["SP", "Sao Paulo"]], forbidden=["16749"])
    assert score(q, make_run(answer=answer))["text"] is passed


@pytest.mark.parametrize("bad", [{"tool": "run_sql"}, {"tool": "top_products", "strat": 1}])
def test_a_typo_in_the_questions_is_an_error(bad):
    with pytest.raises(ValueError, match="bad call"):
        question(calls=[bad])
