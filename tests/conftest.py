import os
import uuid
from collections.abc import Iterator
from importlib.resources import files

import psycopg
import pytest
from psycopg import sql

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
def database_url() -> str:
    url = os.environ.get("ASKMETRICS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("ASKMETRICS_TEST_DATABASE_URL is not set")
    return url


@pytest.fixture
def conn(database_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(database_url, autocommit=True, connect_timeout=10) as connection:
        yield connection


@pytest.fixture
def schema(conn: psycopg.Connection) -> Iterator[str]:
    name = f"test_{uuid.uuid4().hex}"
    yield name
    conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))


@pytest.fixture
def db(conn: psycopg.Connection, schema: str) -> psycopg.Connection:
    conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
    conn.execute(files("askmetrics").joinpath("schema.sql").read_bytes())
    conn.execute(ROWS)
    return conn
