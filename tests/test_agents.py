"""Offline tests: a scripted fake client plays the model, so no API key is needed."""
from types import SimpleNamespace as NS
from sqlclarify import schema
from sqlclarify.agent import AccuracyAgent
from sqlclarify.support import SupportAgent
from sqlclarify.tickets import TicketStore
from sqlclarify.seed_db import create_demo_db

def tool(name, **inp): return NS(type="tool_use", id=f"t_{name}", name=name, input=inp)
def text(t): return NS(type="text", text=t)

class FakeClient:
    def __init__(self, turns):
        self.turns, self.messages = list(turns), NS(create=self._create)
    def _create(self, **kw):
        blocks = self.turns.pop(0)
        return NS(content=blocks, stop_reason="tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn")

def test_agent_explores_then_submits(tmp_path):
    db = create_demo_db(str(tmp_path / "t.db")); cols = schema.introspect(db)
    fake = FakeClient([
        [tool("distinct_values", table="orders", column="status")],
        [tool("run_sql", sql="SELECT count(*) FROM orders WHERE status='delivered'")],
        [tool("submit_final_sql", sql="SELECT count(*) FROM orders WHERE status='delivered'", reasoning="checked status spelling")],
    ])
    sql, why = AccuracyAgent(db, cols, client=fake).solve("how many delivered orders", {})
    assert "delivered" in sql and why

def test_agent_blocks_bad_tool_input(tmp_path):
    db = create_demo_db(str(tmp_path / "t.db")); cols = schema.introspect(db)
    a = AccuracyAgent(db, cols)
    assert "REJECTED" in a.run_sql("DROP TABLE orders")
    try: a.distinct_values("orders; DROP TABLE orders", "x"); assert False
    except ValueError: pass

def test_support_creates_ticket_with_context(tmp_path):
    store = TicketStore(str(tmp_path / "k.db"))
    fake = FakeClient([
        [tool("get_last_query_context")],
        [tool("create_ticket", summary="Wrong revenue number", severity="normal")],
        [text("Ticket #1 created.")],
    ])
    s = SupportAgent(store=store, client=fake)
    s.set_context("total revenue", "SELECT sum(total) FROM orders")
    assert "Ticket #1" in s.chat("this result is wrong")
    assert store.failed_cases()[0][0] == "total revenue"
