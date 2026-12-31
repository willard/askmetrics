"""The metric functions, described so a model can call them, in the agent or over MCP.

TOOLS is what the model sees. run_tool() is what happens when it asks for one: only the functions
listed here can run, and mistakes come back as messages the model can act on.
"""

import json
from dataclasses import asdict
from datetime import date
from typing import Any, get_args

import psycopg

from askmetrics import metrics

# What a model must know about the data to use any of the tools. The tool descriptions repeat the
# parts they need, because some MCP apps do not show the server's instructions to their model.
_COMPLETE = (
    "Only January 2017 to August 2018 is complete enough for trends. "
    "Treat the end of August 2018 as today."
)
_REVENUE = "Revenue is item price on delivered orders, without freight."
DATA_NOTES = f"""\
- The data covers purchases from {metrics.DATA_COVERAGE}. {_COMPLETE}
- Money is in Brazilian reais (R$). {_REVENUE}\
"""

FUNCTIONS = {
    "revenue_by_period": metrics.revenue_by_period,
    "top_products": metrics.top_products,
    "top_categories": metrics.top_categories,
    "revenue_by_state": metrics.revenue_by_state,
    "late_deliveries_by_period": metrics.late_deliveries_by_period,
    "review_scores_by_delivery": metrics.review_scores_by_delivery,
}

_DATES = {
    "start": {
        "type": "string",
        "format": "date",
        "description": f"First purchase date, included. The data covers {metrics.DATA_COVERAGE}. "
        f"{_COMPLETE}",
    },
    "end": {"type": "string", "format": "date", "description": "Last purchase date, included."},
}
_PERIOD = {
    "period": {
        "type": "string",
        "enum": list(get_args(metrics.Period)),
        "description": "Length of each period. Default: month. Weeks start on Monday. Each row is "
        "labeled with the first day of its period, even if your dates start later, so the first "
        "and last periods can be partial.",
    }
}
_RANKING = {
    "limit": {
        "type": "integer",
        "description": f"How many to return, from 1 to {metrics.MAX_LIMIT}. Default: 10.",
    },
    "rank_by": {
        "type": "string",
        "enum": list(get_args(metrics.RankBy)),
        "description": "What to rank by. Default: revenue.",
    },
}


def _tool(name: str, description: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": {**_DATES, **(options or {})},
            "required": list(_DATES),
            "additionalProperties": False,
        },
    }


TOOLS = [
    _tool(
        "revenue_by_period",
        "Olist revenue (in Brazilian reais), number of orders and average order value for each "
        "period. Use it for totals, growth, trends and comparing dates. For one total over a "
        f"whole date range, add up the periods. {_REVENUE}",
        _PERIOD,
    ),
    _tool(
        "top_products",
        "Best-selling Olist products, by revenue (in Brazilian reais) or units. Products have an "
        f"ID and a category but no name. {_REVENUE}",
        _RANKING,
    ),
    _tool(
        "top_categories",
        "Best-selling Olist product categories, by revenue (in Brazilian reais) or units. To find "
        f"growth, call it once for each date range with limit={metrics.MAX_LIMIT}, so no category "
        "is left out, and compare. Do not add up orders across categories: an order with items "
        f"from several categories counts once in each. {_REVENUE}",
        _RANKING,
    ),
    _tool(
        "revenue_by_state",
        "Olist revenue (in Brazilian reais), orders, customers and revenue per customer for each "
        "Brazilian state, by where the customer lives. Do not add up customers across states: "
        f"someone who ordered from two states counts in both. {_REVENUE}",
    ),
    _tool(
        "late_deliveries_by_period",
        "Number and percentage of delivered Olist orders that arrived after the promised date, "
        "for each period.",
        _PERIOD,
    ),
    _tool(
        "review_scores_by_delivery",
        "Average Olist review score, from 1 to 5, and percentage of low scores (1 or 2), for late "
        "and on-time orders.",
    ),
]


def run_tool(conn: psycopg.Connection, name: str, tool_input: dict[str, Any]) -> tuple[str, bool]:
    """Run one tool. Return its result as text, and whether it is an error.

    The result is a JSON list of rows. If the dates go partly outside the data, it is an object
    with a warning and the rows.
    """
    function = FUNCTIONS.get(name)
    if function is None:
        return f"There is no tool named {name!r}. Use one of: {', '.join(FUNCTIONS)}.", True
    try:
        # JSON has no dates, so they arrive as text.
        dates = {key: date.fromisoformat(tool_input[key]) for key in _DATES}
        rows = function(conn, **{**tool_input, **dates})
    except KeyError as error:
        return f"Missing input: {error}.", True
    except (TypeError, ValueError) as error:
        return f"Invalid input: {error}.", True
    except psycopg.errors.QueryCanceled:
        return "The query took too long. Try a shorter date range.", True
    result: Any = [asdict(row) for row in rows]
    if dates["start"] < metrics.DATA_START or dates["end"] > metrics.DATA_END:
        warning = (
            f"The data covers only {metrics.DATA_COVERAGE}. Dates outside that have no data, "
            "so do not report them as zero."
        )
        result = {"warning": warning, "rows": result}
    # str() keeps money exact and writes dates as YYYY-MM-DD.
    return json.dumps(result, default=str), False
