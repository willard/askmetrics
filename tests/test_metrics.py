from datetime import date
from decimal import Decimal
from importlib.resources import files

import psycopg
import pytest
from psycopg import sql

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

# Made-up rows. ana has two customer IDs. Nothing was bought in February.
#   o1  ana  SP  January   two items, two payments, two reviews, arrived on the promised date
#   o2  ana  SP  March     last second of the range, late
#   o3  bia  RJ  January   delivered, but the delivery date is missing
#   o4  bia  RJ  January   canceled
#   o5  bia  RJ  April     first moment after the range
ROWS = """
INSERT INTO customers VALUES
    ('c1', 'ana', '01037', 'sao paulo', 'SP'), ('c2', 'ana', '01037', 'sao paulo', 'SP'),
    ('c3', 'bia', '20000', 'rio', 'RJ'), ('c4', 'bia', '20000', 'rio', 'RJ'),
    ('c5', 'bia', '20000', 'rio', 'RJ');
INSERT INTO sellers VALUES ('s1', '13023', 'campinas', 'SP');
INSERT INTO category_translation VALUES ('artes', 'art');
INSERT INTO products (product_id, product_category_name) VALUES
    ('p1', 'artes'), ('p2', 'sem_traducao'), ('p3', NULL);
INSERT INTO orders VALUES
    ('o1', 'c1', 'delivered', '2018-01-01 00:00', NULL, NULL, '2018-01-10 18:00', '2018-01-10'),
    ('o2', 'c2', 'delivered', '2018-03-31 23:59:59', NULL, NULL, '2018-04-11', '2018-04-10'),
    ('o3', 'c3', 'delivered', '2018-01-15', NULL, NULL, NULL, '2018-01-30'),
    ('o4', 'c4', 'canceled', '2018-01-20', NULL, NULL, NULL, '2018-01-30'),
    ('o5', 'c5', 'delivered', '2018-04-01 00:00', NULL, NULL, '2018-04-05', '2018-04-10');
INSERT INTO order_items VALUES
    ('o1', 1, 'p1', 's1', '2018-01-05', 10, 1), ('o1', 2, 'p1', 's1', '2018-01-05', 10, 1),
    ('o2', 1, 'p2', 's1', '2018-04-05', 50, 1), ('o3', 1, 'p3', 's1', '2018-01-20', 30, 1),
    ('o4', 1, 'p1', 's1', '2018-01-25', 999, 1), ('o5', 1, 'p1', 's1', '2018-04-05', 999, 1);
INSERT INTO order_payments VALUES
    ('o1', 1, 'credit_card', 1, 12), ('o1', 2, 'voucher', 1, 10);
INSERT INTO order_reviews VALUES
    ('r1', 'o1', 5, NULL, NULL, '2018-01-11', '2018-01-12'),
    ('r2', 'o1', 2, NULL, NULL, '2018-01-11', '2018-01-12'),
    ('r3', 'o2', 1, NULL, NULL, '2018-04-12', '2018-04-13'),
    ('r4', 'o3', 5, NULL, NULL, '2018-01-31', '2018-02-01');
"""


@pytest.fixture
def db(conn: psycopg.Connection, schema: str) -> psycopg.Connection:
    conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
    conn.execute(files("askmetrics").joinpath("schema.sql").read_bytes())
    conn.execute(ROWS)
    return conn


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


@pytest.mark.parametrize(
    "call",
    [
        lambda: metrics.revenue_by_period(None, MAR_31, JAN_1),
        lambda: metrics.revenue_by_period(None, date(1900, 1, 1), MAR_31),
        lambda: metrics.revenue_by_period(None, JAN_1, MAR_31, "decade"),
        lambda: metrics.late_deliveries_by_period(None, JAN_1, MAR_31, "decade"),
        lambda: metrics.top_products(None, JAN_1, MAR_31, limit=0),
        lambda: metrics.top_products(None, JAN_1, MAR_31, limit=101),
        lambda: metrics.top_products(None, JAN_1, MAR_31, rank_by="price; DROP TABLE orders"),
        lambda: metrics.top_categories(None, JAN_1, MAR_31, limit=-1),
        lambda: metrics.revenue_by_state(None, MAR_31, JAN_1),
        lambda: metrics.review_scores_by_delivery(None, MAR_31, JAN_1),
    ],
)
def test_invalid_values_are_rejected_before_any_query(call):
    with pytest.raises(ValueError, match="must"):
        call()


def test_connect_cannot_write(database_url):
    with (
        metrics.connect(database_url) as conn,
        pytest.raises(psycopg.errors.ReadOnlySqlTransaction),
    ):
        conn.execute("CREATE TABLE public.should_not_exist (id int)")
