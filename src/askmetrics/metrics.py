"""Business metrics from the Olist data, one typed function per question.

Definitions follow docs/dataset.md: revenue is item price on delivered orders, without freight,
and dates are purchase dates. Both the start and end dates are included.

The functions only read. Every input is checked first, and an invalid one raises ValueError before
any query runs. The SQL text is fixed: values reach the database only as query parameters.
A result of more than MAX_ROWS rows also raises ValueError, because a cut-off result would look
complete. Use askmetrics.db.connect() for the connection.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, get_args

import psycopg
from psycopg.rows import class_row

Period = Literal["day", "week", "month", "quarter", "year"]
RankBy = Literal["revenue", "units"]

# The months with purchases. Outside them, zero would mean "no data", not "no sales".
DATA_START = date(2016, 9, 1)
DATA_END = date(2018, 10, 31)
DATA_COVERAGE = f"{DATA_START:%B %Y} to {DATA_END:%B %Y}"

MAX_LIMIT = 100
MAX_DAYS = 3660
MAX_ROWS = 1000

_PERIOD_STEPS = {
    "day": "1 day",
    "week": "1 week",
    "month": "1 month",
    "quarter": "3 months",
    "year": "1 year",
}


@dataclass(frozen=True)
class PeriodRevenue:
    period_start: date
    orders: int
    revenue: Decimal
    average_order_value: Decimal | None  # None when there are no orders


@dataclass(frozen=True)
class ProductSales:
    product_id: str
    category: str
    units: int
    revenue: Decimal


@dataclass(frozen=True)
class CategorySales:
    category: str
    orders: int
    units: int
    revenue: Decimal


@dataclass(frozen=True)
class StateSales:
    state: str
    orders: int
    customers: int
    revenue: Decimal
    revenue_per_customer: Decimal


@dataclass(frozen=True)
class PeriodLateness:
    period_start: date
    delivered_orders: int  # only orders with a delivery date
    late_orders: int
    late_pct: Decimal | None  # None when there are no delivered orders
    missing_delivery_date: int  # delivered orders left out of the numbers above


@dataclass(frozen=True)
class DeliveryReviews:
    delivery: Literal["late", "on time"]
    reviews: int
    average_score: Decimal
    low_score_pct: Decimal  # share of reviews with one or two stars


def revenue_by_period(
    conn: psycopg.Connection, start: date, end: date, period: Period = "month"
) -> list[PeriodRevenue]:
    """Revenue, orders and average order value for each period, including empty periods.

    Weeks start on Monday. The first and last periods are partial if the dates cut into them.
    """
    _check_dates(start, end)
    _check_choice("period", period, Period)
    query = """
        WITH sales AS (
            SELECT
                date_trunc(%(period)s, o.order_purchase_timestamp) AS period_start,
                count(DISTINCT o.order_id) AS orders,
                sum(i.price) AS revenue
            FROM orders o
            JOIN order_items i USING (order_id)
            WHERE o.order_status = 'delivered'
              AND o.order_purchase_timestamp >= %(start)s::date
              AND o.order_purchase_timestamp < %(end)s::date + 1
            GROUP BY 1
        )
        SELECT
            p.period_start::date AS period_start,
            coalesce(s.orders, 0) AS orders,
            coalesce(s.revenue, 0) AS revenue,
            round(s.revenue / s.orders, 2) AS average_order_value
        FROM generate_series(
            date_trunc(%(period)s, %(start)s::timestamp), %(end)s::timestamp, %(step)s::interval
        ) AS p (period_start)
        LEFT JOIN sales s USING (period_start)
        ORDER BY 1
        LIMIT %(row_limit)s
    """
    params = {"start": start, "end": end, "period": period, "step": _PERIOD_STEPS[period]}
    return _fetch(conn, PeriodRevenue, query, params)


def top_products(
    conn: psycopg.Connection,
    start: date,
    end: date,
    limit: int = 10,
    rank_by: RankBy = "revenue",
) -> list[ProductSales]:
    """Best-selling products by revenue or by units sold.

    The data has no product names, so products are identified by ID and category.
    """
    _check_dates(start, end)
    _check_limit(limit)
    _check_choice("rank_by", rank_by, RankBy)
    query = """
        SELECT * FROM (
            SELECT
                p.product_id,
                coalesce(t.product_category_name_english, p.product_category_name, 'unknown')
                    AS category,
                count(*) AS units,
                sum(i.price) AS revenue
            FROM orders o
            JOIN order_items i USING (order_id)
            JOIN products p USING (product_id)
            LEFT JOIN category_translation t USING (product_category_name)
            WHERE o.order_status = 'delivered'
              AND o.order_purchase_timestamp >= %(start)s::date
              AND o.order_purchase_timestamp < %(end)s::date + 1
            GROUP BY 1, 2
        ) AS sales
        ORDER BY
            CASE WHEN %(rank_by)s = 'revenue' THEN revenue ELSE units END DESC,
            revenue DESC,
            units DESC,
            product_id
        LIMIT %(limit)s
    """
    params = {"start": start, "end": end, "rank_by": rank_by, "limit": limit}
    return _fetch(conn, ProductSales, query, params)


def top_categories(
    conn: psycopg.Connection,
    start: date,
    end: date,
    limit: int = 10,
    rank_by: RankBy = "revenue",
) -> list[CategorySales]:
    """Best-selling product categories, in English where a translation exists.

    Products with no category are grouped as "unknown". An order with items from several
    categories counts once in each, so orders do not add up across categories.
    """
    _check_dates(start, end)
    _check_limit(limit)
    _check_choice("rank_by", rank_by, RankBy)
    query = """
        SELECT * FROM (
            SELECT
                coalesce(t.product_category_name_english, p.product_category_name, 'unknown')
                    AS category,
                count(DISTINCT o.order_id) AS orders,
                count(*) AS units,
                sum(i.price) AS revenue
            FROM orders o
            JOIN order_items i USING (order_id)
            JOIN products p USING (product_id)
            LEFT JOIN category_translation t USING (product_category_name)
            WHERE o.order_status = 'delivered'
              AND o.order_purchase_timestamp >= %(start)s::date
              AND o.order_purchase_timestamp < %(end)s::date + 1
            GROUP BY 1
        ) AS sales
        ORDER BY
            CASE WHEN %(rank_by)s = 'revenue' THEN revenue ELSE units END DESC,
            revenue DESC,
            units DESC,
            category
        LIMIT %(limit)s
    """
    params = {"start": start, "end": end, "rank_by": rank_by, "limit": limit}
    return _fetch(conn, CategorySales, query, params)


def revenue_by_state(conn: psycopg.Connection, start: date, end: date) -> list[StateSales]:
    """Revenue, orders and customers for each customer state, highest revenue first.

    Customers are people (customer_unique_id), not the per-order customer_id.
    """
    _check_dates(start, end)
    query = """
        SELECT
            c.customer_state AS state,
            count(DISTINCT o.order_id) AS orders,
            count(DISTINCT c.customer_unique_id) AS customers,
            sum(i.price) AS revenue,
            round(sum(i.price) / count(DISTINCT c.customer_unique_id), 2) AS revenue_per_customer
        FROM orders o
        JOIN customers c USING (customer_id)
        JOIN order_items i USING (order_id)
        WHERE o.order_status = 'delivered'
          AND o.order_purchase_timestamp >= %(start)s::date
          AND o.order_purchase_timestamp < %(end)s::date + 1
        GROUP BY 1
        ORDER BY revenue DESC, state
        LIMIT %(row_limit)s
    """
    return _fetch(conn, StateSales, query, {"start": start, "end": end})


def late_deliveries_by_period(
    conn: psycopg.Connection, start: date, end: date, period: Period = "month"
) -> list[PeriodLateness]:
    """Share of delivered orders that arrived after the promised date, for each period.

    Arriving on the promised date is on time. Periods are based on the purchase date and
    include empty ones.
    """
    _check_dates(start, end)
    _check_choice("period", period, Period)
    query = """
        WITH delivered AS (
            SELECT
                date_trunc(%(period)s, order_purchase_timestamp) AS period_start,
                count(order_delivered_customer_date) AS delivered_orders,
                count(*) FILTER (
                    WHERE order_delivered_customer_date::date > order_estimated_delivery_date::date
                ) AS late_orders,
                count(*) FILTER (WHERE order_delivered_customer_date IS NULL)
                    AS missing_delivery_date
            FROM orders
            WHERE order_status = 'delivered'
              AND order_purchase_timestamp >= %(start)s::date
              AND order_purchase_timestamp < %(end)s::date + 1
            GROUP BY 1
        )
        SELECT
            p.period_start::date AS period_start,
            coalesce(d.delivered_orders, 0) AS delivered_orders,
            coalesce(d.late_orders, 0) AS late_orders,
            round(100.0 * d.late_orders / nullif(d.delivered_orders, 0), 1) AS late_pct,
            coalesce(d.missing_delivery_date, 0) AS missing_delivery_date
        FROM generate_series(
            date_trunc(%(period)s, %(start)s::timestamp), %(end)s::timestamp, %(step)s::interval
        ) AS p (period_start)
        LEFT JOIN delivered d USING (period_start)
        ORDER BY 1
        LIMIT %(row_limit)s
    """
    params = {"start": start, "end": end, "period": period, "step": _PERIOD_STEPS[period]}
    return _fetch(conn, PeriodLateness, query, params)


def review_scores_by_delivery(
    conn: psycopg.Connection, start: date, end: date
) -> list[DeliveryReviews]:
    """Review scores for late and on-time orders. A group with no reviews is left out.

    A difference between the groups is a link, not proof that lateness caused it.
    """
    _check_dates(start, end)
    query = """
        SELECT
            CASE
                WHEN o.order_delivered_customer_date::date > o.order_estimated_delivery_date::date
                THEN 'late' ELSE 'on time'
            END AS delivery,
            count(*) AS reviews,
            round(avg(r.review_score), 2) AS average_score,
            round(100.0 * count(*) FILTER (WHERE r.review_score <= 2) / count(*), 1)
                AS low_score_pct
        FROM orders o
        JOIN order_reviews r USING (order_id)
        WHERE o.order_status = 'delivered'
          AND o.order_delivered_customer_date IS NOT NULL
          AND o.order_purchase_timestamp >= %(start)s::date
          AND o.order_purchase_timestamp < %(end)s::date + 1
        GROUP BY 1
        ORDER BY 1
        LIMIT %(row_limit)s
    """
    return _fetch(conn, DeliveryReviews, query, {"start": start, "end": end})


def _fetch[Row](
    conn: psycopg.Connection, row_type: type[Row], query: str, params: dict[str, Any]
) -> list[Row]:
    # One row over the limit is enough to tell that the result is too long.
    with conn.cursor(row_factory=class_row(row_type)) as cursor:
        rows = cursor.execute(query, {**params, "row_limit": MAX_ROWS + 1}).fetchall()
    if len(rows) > MAX_ROWS:
        raise ValueError(
            f"the result must be at most {MAX_ROWS} rows; use a shorter date range or longer period"
        )
    return rows


def _check_dates(start: date, end: date) -> None:
    for name, value in (("start", start), ("end", end)):
        # A datetime is also a date in Python, but its time of day would be ignored.
        if not isinstance(value, date) or isinstance(value, datetime):
            raise ValueError(f"{name} must be a date, not {value!r}")
    if start > end:
        raise ValueError(f"start ({start}) must not be after end ({end})")
    if (end - start).days >= MAX_DAYS:
        raise ValueError(f"the date range must be at most {MAX_DAYS} days")
    if end < DATA_START or start > DATA_END:
        raise ValueError(
            f"the dates must overlap the data, which covers {DATA_COVERAGE}; "
            f"there is no data for {start} to {end}"
        )


def _check_limit(limit: int) -> None:
    # True and False are also integers in Python.
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be a whole number from 1 to {MAX_LIMIT}, not {limit!r}")


def _check_choice(name: str, value: str, choices: Any) -> None:
    allowed = get_args(choices)
    if value not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)}, not {value!r}")
