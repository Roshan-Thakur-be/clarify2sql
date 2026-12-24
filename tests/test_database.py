import sqlite3

import pytest

from sqlclarify.database import store_uploaded_sqlite
from sqlclarify.schema import introspect


def sqlite_bytes(tmp_path, create_table=True):
    source = tmp_path / "source.sqlite"
    connection = sqlite3.connect(source)
    if create_table:
        connection.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY)")
    else:
        connection.execute("CREATE TABLE temporary (id INTEGER PRIMARY KEY AUTOINCREMENT)")
        connection.execute("DROP TABLE temporary")
    connection.commit()
    connection.close()
    return source.read_bytes()


def test_stores_and_introspects_uploaded_database(tmp_path):
    data = sqlite_bytes(tmp_path)
    path, digest, table_count = store_uploaded_sqlite(data, tmp_path / "uploads")

    assert path.exists()
    assert len(digest) == 64
    assert table_count == 1
    assert [(column.table, column.name) for column in introspect(path)] == [
        ("customers", "id")
    ]


def test_rejects_non_sqlite_upload(tmp_path):
    with pytest.raises(ValueError, match="SQLite database"):
        store_uploaded_sqlite(b"not a database", tmp_path / "uploads")


def test_rejects_database_without_user_tables(tmp_path):
    with pytest.raises(ValueError, match="no user tables"):
        store_uploaded_sqlite(sqlite_bytes(tmp_path, create_table=False), tmp_path / "uploads")


def test_rejects_oversized_upload(tmp_path, monkeypatch):
    monkeypatch.setattr("sqlclarify.database.MAX_DATABASE_UPLOAD_BYTES", 4)
    with pytest.raises(ValueError, match="100 MB"):
        store_uploaded_sqlite(b"12345", tmp_path / "uploads")
