"""Check the expected answers: run their SQL again and compare it with what is saved.

This covers the CSV files in business/ and the numbers in questions.toml. It does not run the agent.
"""

import argparse
import csv
import io
import os
import sys
import tomllib
from decimal import Decimal
from pathlib import Path

import psycopg

from askmetrics.db import READER_URL_VAR, connect

SQL_DIR = Path(__file__).parent / "business"
QUESTIONS = Path(__file__).parent / "questions.toml"


def run(conn: psycopg.Connection, path: Path) -> str:
    cursor = conn.execute(path.read_bytes())
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(column.name for column in cursor.description)
    writer.writerows(cursor)
    return output.getvalue()


def check_numbers(conn: psycopg.Connection) -> list[str]:
    """Return the test questions whose saved numbers differ from their SQL."""
    data = tomllib.loads(QUESTIONS.read_text(), parse_float=Decimal)
    failed = []
    expected = [(question["id"], question) for question in data["question"]]
    expected += [(id_, item["or_answer"]) for id_, item in expected if "or_answer" in item]
    for id_, item in expected:
        if "numbers" not in item:
            continue
        saved = []
        for number in item["numbers"]:
            saved += number if isinstance(number, list) else [number]
        rows = conn.execute(f"WITH {data['views']} {item['sql']}").fetchall()  # noqa: S608
        found = [round(Decimal(value), 4) for row in rows for value in row]
        if found != saved:
            print(f"{id_}: saved {saved}, found {found}")
            failed.append(id_)
    return failed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--update", action="store_true", help="save results as the expected CSV files"
    )
    args = parser.parse_args()

    url = os.environ.get(READER_URL_VAR)
    if not url:
        sys.exit(f"Set {READER_URL_VAR}. See .env.example.")
    failed = []
    with connect(url) as conn:
        for path in sorted(SQL_DIR.glob("*.sql")):
            result = run(conn, path)
            expected = path.with_suffix(".csv")
            if args.update:
                expected.write_text(result)
            elif not expected.is_file() or expected.read_text() != result:
                failed.append(path.name)
        failed += check_numbers(conn)
    if failed:
        sys.exit(f"Different from the saved result: {', '.join(failed)}")
    print("Saved all results." if args.update else "All results match.")


if __name__ == "__main__":
    main()
