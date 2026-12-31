from datetime import date, datetime
from decimal import Decimal
from typing import get_args

import pytest

from askmetrics import metrics
from askmetrics.metrics import (
    CategorySales,
    DeliveryReviews,
    PeriodLateness,
    PeriodRevenue,
    ProductSales,
    StateSales,
)

JAN_1 = date(2018, 1, 1)
MAR_31 = date(2018, 3, 31)


def test_revenue_by_period_keeps_empty_months(db):
    assert metrics.revenue_by_period(db, JAN_1, MAR_31) == [
        PeriodRevenue(date(2018, 1, 1), 2, Decimal("50.00"), Decimal("25.00")),
        PeriodRevenue(date(2018, 2, 1), 0, Decimal(0), None),
        PeriodRevenue(date(2018, 3, 1), 1, Decimal("50.00"), Decimal("50.00")),
    ]


@pytest.mark.parametrize(
    ("period", "starts"),
    [
        ("day", [date(2018, 1, 14), date(2018, 1, 15), date(2018, 1, 16)]),
        ("week", [date(2018, 1, 8), date(2018, 1, 15)]),
        ("quarter", [date(2018, 1, 1)]),
        ("year", [date(2018, 1, 1)]),
    ],
)
def test_periods(db, period, starts):
    result = metrics.revenue_by_period(db, date(2018, 1, 14), date(2018, 1, 16), period)
    assert [row.period_start for row in result] == starts
    assert sum(row.revenue for row in result) == 30


def test_top_products(db):
    p1 = ProductSales("p1", "art", 2, Decimal("20.00"))
    p2 = ProductSales("p2", "sem_traducao", 1, Decimal("50.00"))
    p3 = ProductSales("p3", "unknown", 1, Decimal("30.00"))
    assert metrics.top_products(db, JAN_1, MAR_31) == [p2, p3, p1]
    assert metrics.top_products(db, JAN_1, MAR_31, limit=1) == [p2]
    assert metrics.top_products(db, JAN_1, MAR_31, rank_by="units") == [p1, p2, p3]


def test_top_categories(db):
    art = CategorySales("art", 1, 2, Decimal("20.00"))
    untranslated = CategorySales("sem_traducao", 1, 1, Decimal("50.00"))
    unknown = CategorySales("unknown", 1, 1, Decimal("30.00"))
    assert metrics.top_categories(db, JAN_1, MAR_31) == [untranslated, unknown, art]
    assert metrics.top_categories(db, JAN_1, MAR_31, limit=1, rank_by="units") == [art]


def test_revenue_by_state_counts_people(db):
    assert metrics.revenue_by_state(db, JAN_1, MAR_31) == [
        StateSales("SP", 2, 1, Decimal("70.00"), Decimal("70.00")),
        StateSales("RJ", 1, 1, Decimal("30.00"), Decimal("30.00")),
    ]


def test_late_deliveries_by_period(db):
    assert metrics.late_deliveries_by_period(db, JAN_1, MAR_31) == [
        PeriodLateness(date(2018, 1, 1), 1, 0, Decimal("0.0"), 1),
        PeriodLateness(date(2018, 2, 1), 0, 0, None, 0),
        PeriodLateness(date(2018, 3, 1), 1, 1, Decimal("100.0"), 0),
    ]


def test_review_scores_by_delivery(db):
    assert metrics.review_scores_by_delivery(db, JAN_1, MAR_31) == [
        DeliveryReviews("late", 1, Decimal("1.00"), Decimal("100.0")),
        DeliveryReviews("on time", 2, Decimal("3.50"), Decimal("50.0")),
    ]


DATE_RANGE_FUNCTIONS = [
    metrics.revenue_by_period,
    metrics.top_products,
    metrics.top_categories,
    metrics.revenue_by_state,
    metrics.late_deliveries_by_period,
    metrics.review_scores_by_delivery,
]
INJECTION = "revenue; DROP TABLE orders"


class NoQueries:
    """Stands in for a connection and fails the test if it is used."""

    def cursor(self, **_):
        pytest.fail("a query ran before the input was checked")


@pytest.mark.parametrize("function", DATE_RANGE_FUNCTIONS)
@pytest.mark.parametrize(
    ("start", "end"),
    [
        (MAR_31, JAN_1),
        (date(1900, 1, 1), MAR_31),
        ("2018-01-01", MAR_31),
        (JAN_1, "2018-03-31' OR '1'='1"),
        (JAN_1, None),
        (datetime(2018, 1, 1, 12), MAR_31),
        (20180101, MAR_31),
        (date(2020, 1, 1), date(2020, 3, 31)),
        (date(2016, 8, 1), date(2016, 8, 31)),
        (date(2018, 11, 1), date(2018, 11, 30)),
    ],
)
def test_invalid_dates_are_rejected(function, start, end):
    with pytest.raises(ValueError, match="must"):
        function(NoQueries(), start, end)


@pytest.mark.parametrize("function", DATE_RANGE_FUNCTIONS)
@pytest.mark.parametrize("day", [metrics.DATA_START, metrics.DATA_END])
def test_first_and_last_day_of_the_data_are_accepted(monkeypatch, function, day):
    monkeypatch.setattr(metrics, "_fetch", lambda *_: [])
    assert function(None, day, day) == []


@pytest.mark.parametrize("function", [metrics.revenue_by_period, metrics.late_deliveries_by_period])
@pytest.mark.parametrize("period", ["decade", "Month", "", None, 1, ["month"], INJECTION])
def test_invalid_periods_are_rejected(function, period):
    with pytest.raises(ValueError, match="period must be one of"):
        function(NoQueries(), JAN_1, MAR_31, period)


@pytest.mark.parametrize("function", [metrics.top_products, metrics.top_categories])
@pytest.mark.parametrize(
    "options",
    [{"limit": value} for value in (0, -1, 101, 5.0, "5", True, None, INJECTION)]
    + [{"rank_by": value} for value in ("price", "", None, ["units"], INJECTION)],
)
def test_invalid_ranking_options_are_rejected(function, options):
    with pytest.raises(ValueError, match="must be"):
        function(NoQueries(), JAN_1, MAR_31, **options)


def test_sql_text_never_depends_on_input(monkeypatch):
    queries = {}

    def record(conn, row_type, query, params):
        queries.setdefault(row_type, set()).add(query)
        assert {start, end, *options.values()} <= set(params.values())
        return []

    monkeypatch.setattr(metrics, "_fetch", record)
    for start, end in [(JAN_1, MAR_31), (date(2017, 5, 6), date(2017, 7, 8))]:
        options = {}
        metrics.revenue_by_state(None, start, end)
        metrics.review_scores_by_delivery(None, start, end)
        for period in get_args(metrics.Period):
            options = {"period": period}
            metrics.revenue_by_period(None, start, end, **options)
            metrics.late_deliveries_by_period(None, start, end, **options)
        for rank_by in get_args(metrics.RankBy):
            for limit in (1, 100):
                options = {"rank_by": rank_by, "limit": limit}
                metrics.top_products(None, start, end, **options)
                metrics.top_categories(None, start, end, **options)
    assert len(queries) == len(DATE_RANGE_FUNCTIONS)
    assert all(len(texts) == 1 for texts in queries.values())
    assert all("LIMIT %(" in text for texts in queries.values() for text in texts)


def test_too_many_rows_is_an_error(db):
    start, last = date(2015, 1, 1), date(2017, 9, 26)
    assert len(metrics.revenue_by_period(db, start, last, "day")) == metrics.MAX_ROWS
    for function in (metrics.revenue_by_period, metrics.late_deliveries_by_period):
        with pytest.raises(ValueError, match="at most 1000 rows"):
            function(db, start, date(2017, 9, 27), "day")
