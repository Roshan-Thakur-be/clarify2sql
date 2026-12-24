"""Accuracy agent: instead of one-shot SQL generation, the model EXPLORES the database
(sample rows, distinct values), TESTS its query, sanity-checks the output, and only
then submits. This fixes the most common text-to-SQL errors: wrong column values
(e.g. 'Delivered' vs 'delivered'), wrong joins, and queries that return nothing."""
import json
from . import schema, llm, validator
from .schema import schema_text


TOOLS = [
    {"name": "describe_table", "description": "Columns and 3 sample rows of a table.",
     "input_schema": {"type": "object", "properties": {"table": {"type": "string"}}, "required": ["table"]}},
    {"name": "distinct_values", "description": "Distinct values of a column (max 15). Use to check exact spellings of categories/status.",
     "input_schema": {"type": "object", "properties": {"table": {"type": "string"}, "column": {"type": "string"}},
                      "required": ["table", "column"]}},
    {"name": "run_sql", "description": "Test a read-only SELECT. Returns up to 5 rows and the row count.",
     "input_schema": {"type": "object", "properties": {"sql": {"type": "string"}}, "required": ["sql"]}},
    {"name": "submit_final_sql", "description": "Submit the final verified query. Call this last.",
     "input_schema": {"type": "object", "properties": {"sql": {"type": "string"}, "reasoning": {"type": "string"}},
                      "required": ["sql", "reasoning"]}},
]

SYSTEM = """You are a careful SQLite analyst. Turn the user's question into ONE read-only SELECT.
Process: (1) inspect relevant tables, (2) check real values of any column you filter on,
(3) write the query and TEST it with run_sql, (4) sanity-check: does the result make sense
for the question (not empty, no duplicated rows from a bad join, right units)? Fix if not,
(5) call submit_final_sql with a one-sentence reasoning. Honour the user's clarifications exactly.
Never guess column values; look them up."""

class AccuracyAgent:
    def __init__(self, db_path, cols, client=None):
        self.db, self.cols, self.client = db_path, cols, client
        self.tables = {c.table for c in cols}
        self.final = {}

    # ---- tools ----
    def _check(self, table, column=None):
        if table not in self.tables: raise ValueError(f"unknown table {table}")
        if column and not any(c.table == table and c.name == column for c in self.cols):
            raise ValueError(f"unknown column {table}.{column}")

    def describe_table(self, table):
        self._check(table)
        con = schema.connect_readonly(self.db)
        try:
            cols = [c for c in self.cols if c.table == table]
            quoted_table = table.replace('"', '""')
            rows = con.execute(f'SELECT * FROM "{quoted_table}" LIMIT 3').fetchall()
            return json.dumps({"columns": [f"{c.name} {c.type}" for c in cols], "sample_rows": rows}, default=str)
        finally:
            con.close()

    def distinct_values(self, table, column):
        self._check(table, column)
        con = schema.connect_readonly(self.db)
        try:
            quoted_table = table.replace('"', '""')
            quoted_column = column.replace('"', '""')
            vals = [r[0] for r in con.execute(
                f'SELECT DISTINCT "{quoted_column}" FROM "{quoted_table}" LIMIT 15')]
            return json.dumps(vals, default=str)
        finally:
            con.close()

    def run_sql(self, sql):
        ok, msg = validator.validate(sql, self.db)
        if not ok: return f"REJECTED: {msg}"
        cols, rows = validator.run(sql, self.db, limit=5)
        return json.dumps({"columns": cols, "first_rows": rows, "returned": len(rows)}, default=str)

    def submit_final_sql(self, sql, reasoning):
        self.final = {"sql": sql, "reasoning": reasoning}
        return "Submitted."

    def solve(self, question, answered):
        self.final = {}
        handlers = {t["name"]: getattr(self, t["name"]) for t in TOOLS}
        user = (f"Schema overview:\n{schema_text(self.cols)}\n\nQuestion: {question}\n"
                f"User clarifications: {json.dumps(answered)}")
        llm.run_tool_loop(SYSTEM, [{"role": "user", "content": user}], TOOLS, handlers,
                          max_steps=10, client=self.client, stop_when=lambda: bool(self.final))
        return self.final.get("sql", ""), self.final.get("reasoning", "")
