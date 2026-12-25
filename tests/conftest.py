import os
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql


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
