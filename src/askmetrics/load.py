"""Load the Olist CSV files into Postgres. Safe to run again: each run replaces all rows."""

import argparse
import codecs
import csv
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
import zlib
from http.client import HTTPException
from importlib.resources import files
from pathlib import Path

import psycopg
from psycopg import sql

DOWNLOAD_URL = "https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce"
DATABASE_URL_VAR = "ASKMETRICS_DATABASE_URL"
DEFAULT_DATA_DIR = Path("data/raw")
DEFAULT_SCHEMA = "olist"
CHUNK_BYTES = 1 << 20

# Parents come before the tables that reference them.
TABLES = {
    "customers": "olist_customers_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
    "products": "olist_products_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
}


class LoadError(Exception):
    """The data could not be loaded. The database is left as it was."""


def download(data_dir: Path, url: str = DOWNLOAD_URL) -> list[str]:
    """Fetch the CSV files that are not in data_dir yet and return their names."""
    missing = [name for name in TABLES.values() if not (data_dir / name).is_file()]
    if not missing:
        return []

    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        # Unpack in a temporary folder, so a failed download never leaves a partial CSV file.
        with tempfile.TemporaryDirectory(dir=data_dir, prefix=".download-") as temp:
            archive_path = Path(temp) / "olist.zip"
            with (
                urllib.request.urlopen(url, timeout=60) as response,
                archive_path.open("wb") as file,
            ):
                shutil.copyfileobj(response, file)
            with zipfile.ZipFile(archive_path) as archive:
                absent = sorted(set(missing) - set(archive.namelist()))
                if absent:
                    raise LoadError(f"Not in the download: {', '.join(absent)}")
                for name in missing:
                    archive.extract(name, temp)
            for name in missing:
                (Path(temp) / name).replace(data_dir / name)
    except (OSError, HTTPException, zipfile.BadZipFile, zlib.error) as error:
        raise LoadError(f"Could not download the data: {error}") from error
    return missing


def load(conn: psycopg.Connection, data_dir: Path, schema: str = DEFAULT_SCHEMA) -> dict[str, int]:
    """Replace the contents of every table in one transaction and return row counts."""
    missing = [name for name in TABLES.values() if not (data_dir / name).is_file()]
    if missing:
        raise LoadError(f"Missing from {data_dir}: {', '.join(missing)}")

    with conn.transaction(), conn.cursor() as cur:
        cur.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        cur.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(schema)))
        cur.execute(files("askmetrics").joinpath("schema.sql").read_bytes())
        # TRUNCATE, not DROP, so views and grants on these tables survive a reload.
        cur.execute(sql.SQL("TRUNCATE {}").format(sql.SQL(", ").join(map(sql.Identifier, TABLES))))
        counts = {table: _copy(cur, table, data_dir / name) for table, name in TABLES.items()}
        cur.execute(sql.SQL("ANALYZE {}").format(sql.SQL(", ").join(map(sql.Identifier, TABLES))))
    return counts


def _copy(cur: psycopg.Cursor, table: str, path: Path) -> int:
    expected = [
        column.name
        for column in cur.execute(
            sql.SQL("SELECT * FROM {} LIMIT 0").format(sql.Identifier(table))
        ).description
    ]
    with path.open(encoding="utf-8-sig", newline="") as file:
        header = next(csv.reader(file), [])
    if header != expected:
        raise LoadError(f"{path.name}: expected columns {expected}, found {header}")

    columns = sql.SQL(", ").join(map(sql.Identifier, expected))
    # FORCE_NULL makes a quoted empty value NULL, the same as an unquoted one.
    statement = sql.SQL(
        "COPY {} ({}) FROM STDIN (FORMAT csv, HEADER, ENCODING 'UTF8', FORCE_NULL ({}))"
    ).format(sql.Identifier(table), columns, columns)
    with path.open("rb") as file, cur.copy(statement) as copy:
        copy.write(file.read(CHUNK_BYTES).removeprefix(codecs.BOM_UTF8))
        while chunk := file.read(CHUNK_BYTES):
            copy.write(chunk)
    if cur.rowcount == 0:
        raise LoadError(f"{path.name} has no rows")
    return cur.rowcount


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument(
        "--download",
        action="store_true",
        help="first download any missing CSV files from Kaggle (about 45 MB)",
    )
    args = parser.parse_args()

    url = os.environ.get(DATABASE_URL_VAR)
    if not url:
        sys.exit(f"Set {DATABASE_URL_VAR}. See .env.example.")
    try:
        if args.download and (names := download(args.data_dir)):
            print(f"Downloaded {len(names)} files to {args.data_dir}")
        with psycopg.connect(url, connect_timeout=10) as conn:
            counts = load(conn, args.data_dir)
    except (LoadError, psycopg.Error) as error:
        sys.exit(f"Load failed, nothing changed: {error}")
    for table, count in counts.items():
        print(f"{table:<22}{count:>10,}")


if __name__ == "__main__":
    main()
