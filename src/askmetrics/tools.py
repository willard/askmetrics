"""The metric functions, described so a model can call them.

TOOLS is what the model sees. run_tool() is what happens when it asks for one: only the functions
listed here can run, and mistakes come back as messages the model can act on.
"""

import json
from dataclasses import asdict
from datetime import date
from typing import Any, get_args

import psycopg

from askmetrics import metrics

FUNCTIONS = {
    "revenue_by_period": metrics.revenue_by_period,
    "top_products": metrics.top_products,
    "top_categories": metrics.top_categories,
    "revenue_by_state": metrics.revenue_by_state,
    "late_deliveries_by_period": metrics.late_deliveries_by_period,
    "review_scores_by_delivery": metrics.review_scores_by_delivery,
}

_DATES = {
    "start": {"type": "string", "format": "date", "description": "First purchase date, included."},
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
        "strict": True,  # the API makes the input match the schema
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
        "Revenue, number of orders and average order value for each period. Use it for totals, "
        "growth, trends and comparing dates. For one total over a whole date range, add up the "
        "periods.",
        _PERIOD,
    ),
    _tool(
        "top_products",
        "Best-selling products by revenue or units. Products have an ID and a category but no "
        "name.",
        _RANKING,
    ),
    _tool(
        "top_categories",
        "Best-selling product categories by revenue or units. To find growth, call it once for "
        f"each date range with limit={metrics.MAX_LIMIT}, so no category is left out, and compare. "
        "Do not add up orders across categories: an order with items from several categories "
        "counts once in each.",
        _RANKING,
    ),
    _tool(
        "revenue_by_state",
        "Revenue, orders, customers and revenue per customer for each Brazilian state, by where "
        "the customer lives. Do not add up customers across states: someone who ordered from two "
        "states counts in both.",
    ),
    _tool(
        "late_deliveries_by_period",
        "Number and percentage of delivered orders that arrived after the promised date, for each "
        "period.",
        _PERIOD,
    ),
    _tool(
        "review_scores_by_delivery",
        "Average review score, from 1 to 5, and percentage of low scores (1 or 2), for late and "
        "on-time orders.",
    ),
]


def run_tool(conn: psycopg.Connection, name: str, tool_input: dict[str, Any]) -> tuple[str, bool]:
    """Run one tool. Return its result as text, and whether it is an error."""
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
    # str() keeps money exact and writes dates as YYYY-MM-DD.
    return json.dumps([asdict(row) for row in rows], default=str), False
