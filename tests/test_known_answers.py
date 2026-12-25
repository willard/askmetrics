"""Check each metric function against known answers from the real Olist data.

The answers were also calculated from the raw CSV files with separate Python code. These tests need
the loaded data and the read-only user, so they are skipped in CI. test_metrics.py covers the same
functions there with made-up rows.
"""

import csv
import os
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from askmetrics import db, metrics

SAVED_ANSWERS = Path(__file__).parents[1] / "evals" / "business"
ALL_TIME = (date(2016, 1, 1), date(2018, 12, 31))
JAN_TO_AUG_2018 = (date(2018, 1, 1), date(2018, 8, 31))


@pytest.fixture(scope="module")
def olist() -> Iterator[psycopg.Connection]:
    url = os.environ.get(db.READER_URL_VAR)
    if not url:
        pytest.skip(f"{db.READER_URL_VAR} is not set")
    with db.connect(url) as conn:
        yield conn


def saved(question: str) -> list[dict[str, str]]:
    with (SAVED_ANSWERS / f"{question}.csv").open(newline="") as file:
        return list(csv.DictReader(file))


def test_revenue_by_period_matches_half_year_growth(olist):
    [answer] = saved("q01")
    for year in (2017, 2018):
        months = metrics.revenue_by_period(olist, date(year, 1, 1), date(year, 6, 30))
        assert len(months) == 6
        assert sum(month.orders for month in months) == int(answer[f"orders_h1_{year}"])
        assert sum(month.revenue for month in months) == Decimal(answer[f"revenue_h1_{year}"])


def test_revenue_by_period_matches_average_order_value(olist):
    for answer in saved("q04"):
        year = int(answer["year"])
        [summer] = metrics.revenue_by_period(olist, date(year, 6, 1), date(year, 8, 31), "year")
        assert summer.orders == int(answer["orders"])
        assert summer.average_order_value == Decimal(answer["average_order_value"])


@pytest.mark.parametrize(
    ("rank_by", "expected"),
    [
        (
            "revenue",
            [
                ("bb50f2e236e5eea0100680137654686c", "health_beauty", 158, "51860.00"),
                ("3dd2a17168ec895c781a9191c1e95ad7", "computers_accessories", 272, "40782.80"),
                ("25c38557cf793876c5abdd5931f922db", "baby", 35, "35880.32"),
            ],
        ),
        (
            "units",
            [
                ("aca2eb7d00ea1a7b8ebd4e68314663af", "furniture_decor", 409, "28779.30"),
                ("3dd2a17168ec895c781a9191c1e95ad7", "computers_accessories", 272, "40782.80"),
                ("53b36df67ebb7c41585e8d54d6772e08", "watches_gifts", 255, "27448.03"),
            ],
        ),
    ],
)
def test_top_products(olist, rank_by, expected):
    assert metrics.top_products(olist, *JAN_TO_AUG_2018, limit=3, rank_by=rank_by) == [
        metrics.ProductSales(product_id, category, units, Decimal(revenue))
        for product_id, category, units, revenue in expected
    ]


def test_top_categories_matches_category_revenue(olist):
    revenue = {
        row.category: row.revenue
        for row in metrics.top_categories(olist, *JAN_TO_AUG_2018, limit=100)
    }
    answers = saved("q03")
    assert len(answers) == 10
    for answer in answers:
        assert revenue[answer["category"]] == Decimal(answer["revenue_2018"])


def test_revenue_by_state_matches_top_states(olist):
    states = metrics.revenue_by_state(olist, *ALL_TIME)
    assert len(states) == 27
    assert [
        (row.state, row.revenue, row.customers, row.revenue_per_customer) for row in states[:10]
    ] == [
        (
            answer["state"],
            Decimal(answer["revenue"]),
            int(answer["customers"]),
            Decimal(answer["revenue_per_customer"]),
        )
        for answer in saved("q05")
    ]


def test_late_deliveries_by_period_matches_monthly_rate(olist):
    months = metrics.late_deliveries_by_period(olist, date(2017, 1, 1), date(2018, 8, 31))
    assert [
        (f"{row.period_start:%Y-%m}", row.delivered_orders, row.late_orders, row.late_pct)
        for row in months
    ] == [
        (
            answer["month"],
            int(answer["delivered_orders"]),
            int(answer["late_orders"]),
            Decimal(answer["late_pct"]),
        )
        for answer in saved("q09")
    ]


def test_review_scores_by_delivery(olist):
    assert metrics.review_scores_by_delivery(olist, *ALL_TIME) == [
        metrics.DeliveryReviews(
            answer["delivery"],
            int(answer["reviews"]),
            Decimal(answer["average_score"]),
            Decimal(answer["low_score_pct"]),
        )
        for answer in saved("q17")
    ]


def test_revenue_totals_agree_across_functions(olist):
    by_year = metrics.revenue_by_period(olist, *ALL_TIME, "year")
    by_state = metrics.revenue_by_state(olist, *ALL_TIME)
    by_category = metrics.top_categories(olist, *ALL_TIME, limit=100)
    for rows in (by_year, by_state, by_category):
        assert sum(row.revenue for row in rows) == Decimal("13221498.11")
