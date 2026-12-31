import inspect
import json

import psycopg
import pytest

from askmetrics import metrics, tools
from askmetrics.tools import FUNCTIONS, TOOLS, run_tool

DATES = {"start": "2018-01-01", "end": "2018-03-31"}


def test_every_function_is_described():
    assert [tool["name"] for tool in TOOLS] == list(FUNCTIONS)


@pytest.mark.parametrize("tool", TOOLS, ids=lambda tool: tool["name"])
def test_schema_matches_function(tool):
    _, *parameters = inspect.signature(FUNCTIONS[tool["name"]]).parameters.values()
    schema = tool["input_schema"]
    assert list(schema["properties"]) == [p.name for p in parameters]
    assert schema["required"] == [p.name for p in parameters if p.default is p.empty]


@pytest.mark.parametrize(
    ("name", "warning"),
    [
        ("top_categories", "limit=100, so no category is left out"),
        ("top_categories", "Do not add up orders"),
        ("revenue_by_state", "Do not add up customers"),
        ("revenue_by_period", "can be partial"),
        ("late_deliveries_by_period", "can be partial"),
    ],
)
def test_model_is_warned_about_easy_mistakes(name, warning):
    [tool] = [tool for tool in TOOLS if tool["name"] == name]
    assert warning in json.dumps(tool)


@pytest.mark.parametrize("tool", TOOLS, ids=lambda tool: tool["name"])
def test_descriptions_are_enough_without_the_data_notes(tool):
    start = tool["input_schema"]["properties"]["start"]["description"]
    assert "Only January 2017 to August 2018 is complete" in start
    assert "Treat the end of August 2018 as today" in start
    if "revenue" in tool["description"].lower():
        assert "item price on delivered orders, without freight" in tool["description"]


@pytest.mark.parametrize("name", FUNCTIONS)
def test_every_tool_runs(db, name):
    content, is_error = run_tool(db, name, DATES)
    assert not is_error
    assert json.loads(content)


def test_result_is_exact_json(db):
    content, _ = run_tool(db, "revenue_by_period", {**DATES, "period": "quarter"})
    assert json.loads(content) == [
        {
            "period_start": "2018-01-01",
            "orders": 3,
            "revenue": "100.00",
            "average_order_value": "33.33",
        }
    ]


@pytest.mark.parametrize(
    ("name", "tool_input", "message"),
    [
        ("drop_tables", DATES, "no tool named 'drop_tables'"),
        ("connect", DATES, "no tool named"),
        ("revenue_by_state", {"start": "2018-01-01"}, "Missing input: 'end'"),
        ("revenue_by_state", {**DATES, "start": "last year"}, "Invalid input"),
        ("revenue_by_state", {**DATES, "start": None}, "Invalid input"),
        ("revenue_by_state", {**DATES, "start": "2019-01-01"}, "must not be after"),
        ("revenue_by_state", {**DATES, "sql": "DROP TABLE orders"}, "Invalid input"),
        ("revenue_by_state", {**DATES, "conn": "other"}, "Invalid input"),
        ("top_products", {**DATES, "limit": 1000}, "from 1 to 100"),
        (
            "revenue_by_period",
            {"start": "2020-01-01", "end": "2020-03-31"},
            "covers September 2016 to October 2018; there is no data for 2020-01-01 to 2020-03-31",
        ),
    ],
)
def test_mistakes_are_explained(name, tool_input, message):
    content, is_error = run_tool(None, name, tool_input)
    assert is_error
    assert message in content


@pytest.mark.parametrize(
    ("start", "end", "warned"),
    [
        ("2016-09-01", "2018-10-31", False),
        ("2016-08-31", "2018-10-31", True),
        ("2016-09-01", "2018-11-01", True),
    ],
)
def test_dates_partly_outside_the_data_give_a_warning(monkeypatch, start, end, warned):
    monkeypatch.setattr(metrics, "_fetch", lambda *_: [])
    content, is_error = run_tool(None, "revenue_by_state", {"start": start, "end": end})
    assert not is_error
    result = json.loads(content)
    if warned:
        assert "September 2016 to October 2018" in result["warning"]
        result = result["rows"]
    assert result == []


def test_slow_query_is_explained(monkeypatch):
    def slow(conn, start, end):
        raise psycopg.errors.QueryCanceled

    monkeypatch.setitem(tools.FUNCTIONS, "revenue_by_state", slow)
    content, is_error = run_tool(None, "revenue_by_state", DATES)
    assert is_error
    assert "shorter date range" in content
