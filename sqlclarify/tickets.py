"""Tiny ticket store (SQLite). Feedback tickets double as new test cases for your evaluation set."""
import sqlite3, datetime as dt

class TicketStore:
    def __init__(self, path="tickets.db"):
        self.path = path
        with self._c() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS tickets(
                id INTEGER PRIMARY KEY, created TEXT, summary TEXT, severity TEXT,
                status TEXT DEFAULT 'open', question TEXT, sql TEXT, error TEXT)""")

    def _c(self): return sqlite3.connect(self.path)

    def create(self, summary, severity="normal", question="", sql="", error=""):
        with self._c() as c:
            cur = c.execute("INSERT INTO tickets(created,summary,severity,question,sql,error) VALUES(?,?,?,?,?,?)",
                            (dt.datetime.now().isoformat(timespec="seconds"), summary, severity, question, sql, error))
            return cur.lastrowid

    def get(self, ticket_id):
        with self._c() as c:
            r = c.execute("SELECT id,status,severity,summary,created FROM tickets WHERE id=?", (ticket_id,)).fetchone()
        return None if not r else dict(zip(("id", "status", "severity", "summary", "created"), r))

    def failed_cases(self):
        """Questions users reported as wrong: add these to your evaluation set."""
        with self._c() as c:
            return c.execute("SELECT question, sql, summary FROM tickets WHERE question != ''").fetchall()
