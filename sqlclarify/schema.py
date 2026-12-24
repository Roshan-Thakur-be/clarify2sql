import sqlite3
from dataclasses import dataclass
from pathlib import Path

@dataclass
class Column:
    table: str
    name: str
    type: str

def connect_readonly(db_path):
    uri = f"{Path(db_path).resolve().as_uri()}?mode=ro"
    return sqlite3.connect(uri, uri=True)

def introspect(db_path):
    con = connect_readonly(db_path)
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        cols = []
        for table in tables:
            quoted_table = table.replace('"', '""')
            for _, name, typ, *_ in con.execute(f'PRAGMA table_info("{quoted_table}")'):
                cols.append(Column(table, name, typ))
        return cols
    finally:
        con.close()

def schema_text(cols):
    by = {}
    for c in cols:
        by.setdefault(c.table, []).append(f"{c.name} {c.type}")
    return "\n".join(f"{t}({', '.join(cs)})" for t, cs in by.items())
