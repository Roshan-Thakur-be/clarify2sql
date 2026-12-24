import re, sqlite3
from .schema import connect_readonly

FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|attach|pragma|replace|truncate)\b", re.I)

def validate(sql, db_path):
    """Returns (ok, message). Read-only, single statement, must compile."""
    s = sql.strip().rstrip(";")
    if ";" in s: return False, "Multiple statements not allowed."
    if not re.match(r"^(select|with)\b", s, re.I): return False, "Only SELECT queries are allowed."
    if FORBIDDEN.search(s): return False, "Query contains a forbidden keyword."
    con = connect_readonly(db_path)
    try:
        con.execute("EXPLAIN " + s)
    except sqlite3.Error as e:
        return False, f"SQL error: {e}"
    finally:
        con.close()
    return True, "ok"

def run(sql, db_path, limit=100):
    con = connect_readonly(db_path)
    try:
        cur = con.execute(sql.strip().rstrip(";"))
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(limit)
        return cols, rows
    finally:
        con.close()
