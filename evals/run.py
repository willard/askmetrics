"""Run the business question SQL and compare each result with its saved CSV file."""

import argparse
import csv
import io
import os
import sys
from pathlib import Path

import psycopg

from askmetrics.db import READER_URL_VAR, connect

SQL_DIR = Path(__file__).parent / "business"


def run(conn: psycopg.Connection, path: Path) -> str:
    cursor = conn.execute(path.read_bytes())
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(column.name for column in cursor.description)
    writer.writerows(cursor)
    return output.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="save results as the expected ones")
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
                failed.append(path.stem)
    if failed:
        sys.exit(f"Different from the saved result: {', '.join(failed)}")
    print("Saved all results." if args.update else "All results match.")


if __name__ == "__main__":
    main()
