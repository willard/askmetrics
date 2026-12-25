"""Read-only database access for the metric functions.

The protection is the database user: it has SELECT on the Olist tables and nothing else, so it
cannot write even if a session setting is changed. connect() refuses any user that can.
"""

import os
import sys

import psycopg
from psycopg import sql

from askmetrics.load import DATABASE_URL_VAR, DEFAULT_SCHEMA, TABLES

READER_URL_VAR = "ASKMETRICS_READER_DATABASE_URL"
READER_ROLE = "askmetrics_reader"
STATEMENT_TIMEOUT_MS = 10_000


def connect(url: str, schema: str = DEFAULT_SCHEMA) -> psycopg.Connection:
    """Connect as a user that cannot write, with a time limit on every query."""
    # An empty URL would silently connect to whatever the PG* environment variables name.
    for name, value in (("url", url), ("schema", schema)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be a non-empty string")

    conn = psycopg.connect(url, autocommit=True, connect_timeout=10)
    try:
        conn.execute(
            """
            SELECT
                set_config('search_path', quote_ident(%(schema)s), false),
                set_config('statement_timeout', %(timeout)s, false),
                set_config('default_transaction_read_only', 'on', false)
            """,
            {"schema": schema, "timeout": str(STATEMENT_TIMEOUT_MS)},
        )
        user, can_write = conn.execute(
            """
            SELECT
                current_user,
                (SELECT rolsuper FROM pg_roles WHERE rolname = current_user)
                OR EXISTS (
                    SELECT FROM pg_namespace n
                    WHERE n.nspname = %(schema)s AND has_schema_privilege(n.oid, 'CREATE')
                )
                OR EXISTS (
                    SELECT FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = %(schema)s
                      AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
                      AND (
                          has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')
                          OR has_any_column_privilege(c.oid, 'INSERT, UPDATE')
                      )
                )
            """,
            {"schema": schema},
        ).fetchone()
        if can_write:
            raise PermissionError(
                f"database user {user!r} can write; use a read-only one, such as {READER_ROLE!r}"
            )
    except BaseException:
        conn.close()
        raise
    return conn


def create_reader(
    conn: psycopg.Connection, role: str = READER_ROLE, schema: str = DEFAULT_SCHEMA
) -> None:
    """Create the read-only user, or reset its access if it exists. Needs an admin connection."""
    names = {"role": sql.Identifier(role), "schema": sql.Identifier(schema)}
    tables = sql.SQL(", ").join(sql.Identifier(schema, table) for table in TABLES)
    with conn.transaction():
        exists = conn.execute("SELECT FROM pg_roles WHERE rolname = %s", [role]).fetchone()
        if exists is None:
            conn.execute(sql.SQL("CREATE ROLE {role} LOGIN").format(**names))
        for statement in (
            "REVOKE ALL ON ALL TABLES IN SCHEMA {schema} FROM {role}",
            "REVOKE ALL ON SCHEMA {schema} FROM {role}",
            "GRANT USAGE ON SCHEMA {schema} TO {role}",
            "GRANT SELECT ON {tables} TO {role}",
            # Defaults for sessions that do not go through connect().
            "ALTER ROLE {role} SET default_transaction_read_only = on",
            "ALTER ROLE {role} SET statement_timeout = {timeout}",
        ):
            conn.execute(
                sql.SQL(statement).format(
                    **names, tables=tables, timeout=sql.Literal(STATEMENT_TIMEOUT_MS)
                )
            )


def main() -> None:
    """Command line entry point: create the read-only user with the admin connection."""
    url = os.environ.get(DATABASE_URL_VAR)
    if not url:
        sys.exit(f"Set {DATABASE_URL_VAR}. See .env.example.")
    try:
        with psycopg.connect(url, connect_timeout=10) as conn:
            create_reader(conn)
    except psycopg.Error as error:
        sys.exit(f"Could not set up {READER_ROLE}, nothing changed: {error}")
    print(f"{READER_ROLE} can read the {DEFAULT_SCHEMA} tables and nothing else there.")


if __name__ == "__main__":
    main()
