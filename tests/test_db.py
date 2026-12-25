import secrets
import uuid
from collections.abc import Iterator
from importlib.resources import files

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from askmetrics import db


@pytest.fixture
def tables(conn: psycopg.Connection, schema: str) -> str:
    conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
    conn.execute(files("askmetrics").joinpath("schema.sql").read_bytes())
    conn.execute("INSERT INTO category_translation VALUES ('artes', 'art')")
    return schema


@pytest.fixture
def role(conn: psycopg.Connection, tables: str) -> Iterator[str]:
    name = f"test_reader_{uuid.uuid4().hex}"
    db.create_reader(conn, name, tables)
    yield name
    conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(name)))
    conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))


@pytest.fixture
def reader_url(conn: psycopg.Connection, database_url: str, role: str) -> str:
    # Some servers, such as the one in CI, only accept logins with a password.
    password = secrets.token_hex()
    conn.execute(
        sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(password))
    )
    return make_conninfo(database_url, user=role, password=password)


def test_reader_can_read(reader_url, tables):
    with db.connect(reader_url, tables) as conn:
        rows = conn.execute("SELECT * FROM category_translation").fetchall()
    assert rows == [("artes", "art")]


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO category_translation VALUES ('x', 'x')",
        "UPDATE category_translation SET product_category_name_english = 'x'",
        "DELETE FROM category_translation",
        "TRUNCATE category_translation",
        "DROP TABLE category_translation",
        "CREATE TABLE extra (id int)",
    ],
)
def test_reader_cannot_write_even_with_read_only_mode_off(reader_url, tables, statement):
    with db.connect(reader_url, tables) as conn:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute(statement)
        conn.execute("SET default_transaction_read_only = off")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)


def test_slow_queries_are_stopped(reader_url, tables, monkeypatch):
    monkeypatch.setattr(db, "STATEMENT_TIMEOUT_MS", 50)
    with db.connect(reader_url, tables) as conn, pytest.raises(psycopg.errors.QueryCanceled):
        conn.execute("SELECT pg_sleep(5)")


def test_admin_user_is_refused(database_url, tables):
    with pytest.raises(PermissionError, match="can write"):
        db.connect(database_url, tables)


@pytest.mark.parametrize(
    "grant",
    [
        "GRANT DELETE ON orders TO {}",
        "GRANT UPDATE (order_status) ON orders TO {}",
        "GRANT CREATE ON SCHEMA {schema} TO {}",
    ],
)
def test_user_with_any_write_access_is_refused_until_reset(conn, reader_url, role, tables, grant):
    conn.execute(sql.SQL(grant).format(sql.Identifier(role), schema=sql.Identifier(tables)))
    with pytest.raises(PermissionError, match="can write"):
        db.connect(reader_url, tables)
    db.create_reader(conn, role, tables)
    db.connect(reader_url, tables).close()


@pytest.mark.parametrize("url", ["", "  ", None, 5432])
def test_invalid_urls_are_rejected(url):
    with pytest.raises(ValueError, match="url must be"):
        db.connect(url)
