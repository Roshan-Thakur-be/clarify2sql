"""Validation and temporary storage for user-uploaded SQLite databases."""
import hashlib
import sqlite3
from pathlib import Path

from .schema import connect_readonly

MAX_DATABASE_UPLOAD_BYTES = 100 * 1024 * 1024
SQLITE_HEADER = b"SQLite format 3\x00"

def store_uploaded_sqlite(data, upload_dir):
    if len(data) > MAX_DATABASE_UPLOAD_BYTES:
        raise ValueError("Database upload exceeds the 100 MB limit.")
    if not data.startswith(SQLITE_HEADER):
        raise ValueError("Upload a SQLite database file (.db, .sqlite, or .sqlite3).")

    digest = hashlib.sha256(data).hexdigest()
    upload_dir = Path(upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    path = upload_dir / f"{digest}.sqlite"
    created = not path.exists()
    if created:
        path.write_bytes(data)

    try:
        connection = connect_readonly(path)
        try:
            table_count = connection.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchone()[0]
        finally:
            connection.close()
    except sqlite3.Error as exc:
        if created:
            path.unlink(missing_ok=True)
        raise ValueError(f"Could not read the uploaded SQLite database: {exc}") from exc

    if table_count == 0:
        if created:
            path.unlink(missing_ok=True)
        raise ValueError("The uploaded database contains no user tables.")
    return path, digest, table_count
