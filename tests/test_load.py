import codecs
import os
import uuid
import zipfile
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from askmetrics.load import TABLES, LoadError, download, load

# Made-up rows. Order o1 has two items and two payments; o2 has no delivery date.
SAMPLE = {
    "customers": """\
customer_id,customer_unique_id,customer_zip_code_prefix,customer_city,customer_state
c1,person1,01037,sao paulo,SP
c2,person1,01037,sao paulo,SP
""",
    "sellers": """\
seller_id,seller_zip_code_prefix,seller_city,seller_state
s1,13023,campinas,SP
""",
    "category_translation": """\
product_category_name,product_category_name_english
artes,art
""",
    "products": """\
product_id,product_category_name,product_name_lenght,product_description_lenght,\
product_photos_qty,product_weight_g,product_length_cm,product_height_cm,product_width_cm
p1,artes,44,276,1,1000,30,18,20
p2,"",,,,50,10,10,10
""",
    "orders": """\
order_id,customer_id,order_status,order_purchase_timestamp,order_approved_at,\
order_delivered_carrier_date,order_delivered_customer_date,order_estimated_delivery_date
o1,c1,delivered,2017-10-02 10:56:33,2017-10-02 11:07:15,2017-10-04 19:55:00,\
2017-10-10 21:25:13,2017-10-18 00:00:00
o2,c2,shipped,2018-01-02 10:00:00,2018-01-02 11:00:00,2018-01-03 10:00:00,"",2018-01-20 00:00:00
""",
    "order_items": """\
order_id,order_item_id,product_id,seller_id,shipping_limit_date,price,freight_value
o1,1,p1,s1,2017-10-05 09:45:35,58.90,13.29
o1,2,p2,s1,2017-10-05 09:45:35,10.10,2.00
o2,1,p1,s1,2018-01-05 09:45:35,58.90,13.29
""",
    "order_payments": """\
order_id,payment_sequential,payment_type,payment_installments,payment_value
o1,1,credit_card,8,80.00
o1,2,voucher,1,4.29
o2,1,boleto,1,72.19
""",
    "order_reviews": """\
review_id,order_id,review_score,review_comment_title,review_comment_message,\
review_creation_date,review_answer_timestamp
r1,o1,4,,"Muito bom,
chegou antes",2017-10-11 00:00:00,2017-10-12 21:46:59
""",
    "geolocation": """\
geolocation_zip_code_prefix,geolocation_lat,geolocation_lng,geolocation_city,geolocation_state
01037,-23.545,-46.639,são paulo,SP
01037,-23.545,-46.639,são paulo,SP
""",
}
EXPECTED_COUNTS = {
    "customers": 2,
    "sellers": 1,
    "category_translation": 1,
    "products": 2,
    "orders": 2,
    "order_items": 3,
    "order_payments": 3,
    "order_reviews": 1,
    "geolocation": 2,
}


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    for table, name in TABLES.items():
        # The real translation file starts with a byte order mark.
        bom = codecs.BOM_UTF8 if table == "category_translation" else b""
        (tmp_path / name).write_bytes(bom + SAMPLE[table].encode())
    return tmp_path


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    url = os.environ.get("ASKMETRICS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("ASKMETRICS_TEST_DATABASE_URL is not set")
    with psycopg.connect(url, autocommit=True, connect_timeout=10) as connection:
        yield connection


@pytest.fixture
def schema(conn: psycopg.Connection) -> Iterator[str]:
    name = f"test_{uuid.uuid4().hex}"
    yield name
    conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))


def rows(conn: psycopg.Connection, schema: str, table: str) -> list[tuple]:
    query = sql.SQL("SELECT * FROM {} ORDER BY 1, 2")
    return conn.execute(query.format(sql.Identifier(schema, table))).fetchall()


def test_loading_twice_gives_the_same_rows(conn, schema, data_dir):
    assert load(conn, data_dir, schema) == EXPECTED_COUNTS
    first = {table: rows(conn, schema, table) for table in TABLES}
    assert load(conn, data_dir, schema) == EXPECTED_COUNTS
    assert {table: rows(conn, schema, table) for table in TABLES} == first


def test_values_are_parsed(conn, schema, data_dir):
    load(conn, data_dir, schema)
    assert rows(conn, schema, "customers")[0][2] == "01037"
    assert rows(conn, schema, "category_translation") == [("artes", "art")]
    assert rows(conn, schema, "products")[1][1:3] == (None, None)
    assert rows(conn, schema, "orders")[1][6] is None
    assert rows(conn, schema, "order_reviews")[0][4] == "Muito bom,\nchegou antes"


@pytest.mark.parametrize(
    ("table", "content"),
    [
        ("geolocation", "wrong,header\n1,2\n"),
        ("geolocation", SAMPLE["geolocation"].splitlines()[0] + "\n"),
        ("order_payments", SAMPLE["order_payments"] + "unknown,1,boleto,1,5.00\n"),
    ],
    ids=["wrong header", "no rows", "unknown order"],
)
def test_failed_load_keeps_previous_rows(conn, schema, data_dir, table, content):
    load(conn, data_dir, schema)
    (data_dir / TABLES[table]).write_text(content)
    with pytest.raises((LoadError, psycopg.errors.ForeignKeyViolation)):
        load(conn, data_dir, schema)
    for name, count in EXPECTED_COUNTS.items():
        assert len(rows(conn, schema, name)) == count


def test_missing_files_are_named(tmp_path):
    with pytest.raises(LoadError, match="olist_orders_dataset.csv"):
        load(None, tmp_path)


@pytest.fixture
def archive(data_dir: Path) -> Path:
    path = data_dir / "archive.zip"
    with zipfile.ZipFile(path, "w") as file:
        for name in TABLES.values():
            file.write(data_dir / name, name)
    return path


def test_download_fetches_every_file(tmp_path, data_dir, archive):
    target = tmp_path / "data" / "raw"
    assert download(target, archive.as_uri()) == list(TABLES.values())
    assert {path.name for path in target.iterdir()} == set(TABLES.values())
    for name in TABLES.values():
        assert (target / name).read_bytes() == (data_dir / name).read_bytes()


def test_download_keeps_existing_files(tmp_path, archive):
    target = tmp_path / "raw"
    target.mkdir()
    (target / TABLES["orders"]).write_text("mine")
    assert TABLES["orders"] not in download(target, archive.as_uri())
    assert (target / TABLES["orders"]).read_text() == "mine"


def test_download_is_skipped_when_nothing_is_missing(data_dir):
    assert download(data_dir, "file:///does-not-exist") == []


def test_failed_download_leaves_no_files(tmp_path):
    not_a_zip = tmp_path / "page.html"
    not_a_zip.write_text("<html>")
    incomplete = tmp_path / "incomplete.zip"
    with zipfile.ZipFile(incomplete, "w") as file:
        file.writestr(TABLES["customers"], SAMPLE["customers"])
    for source in (not_a_zip, incomplete, tmp_path / "missing.zip"):
        target = tmp_path / "raw"
        with pytest.raises(LoadError):
            download(target, source.as_uri())
        assert list(target.iterdir()) == []


def test_damaged_download_is_reported(tmp_path):
    name = TABLES["customers"]
    damaged = tmp_path / "damaged.zip"
    with zipfile.ZipFile(damaged, "w", zipfile.ZIP_DEFLATED) as file:
        for table in TABLES:
            file.writestr(TABLES[table], SAMPLE[table])
    content = bytearray(damaged.read_bytes())
    start = content.index(name.encode()) + len(name)
    content[start : start + 20] = b"\xff" * 20
    damaged.write_bytes(content)

    target = tmp_path / "raw"
    with pytest.raises(LoadError, match="Could not download"):
        download(target, damaged.as_uri())
    assert list(target.iterdir()) == []
