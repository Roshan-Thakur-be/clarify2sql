"""Customer support agent: answers how-to questions, collects details when something
goes wrong, files tickets, and escalates to a human. It sees the user's last query
so users don't have to re-explain."""
import json
from . import llm
from .tickets import TicketStore

TOOLS = [
    {"name": "get_last_query_context", "description": "The user's most recent question, generated SQL, and any error.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "create_ticket", "description": "File a support ticket for an unresolved problem or a wrong answer. Attaches the last query automatically.",
     "input_schema": {"type": "object", "properties": {"summary": {"type": "string"},
                      "severity": {"type": "string", "enum": ["low", "normal", "high"]}}, "required": ["summary"]}},
    {"name": "check_ticket", "description": "Look up a ticket's status by id.",
     "input_schema": {"type": "object", "properties": {"ticket_id": {"type": "integer"}}, "required": ["ticket_id"]}},
]

SYSTEM = """You are the support assistant for SQL Clarify, a tool that turns plain-English questions into SQL
(it asks clarifying questions when a question is ambiguous, and only runs read-only SELECT queries).
Be warm, brief and honest.
- Explain how to phrase questions, what clarification questions mean, and why a query was blocked (read-only).
- If the user says a result is wrong or something is broken: call get_last_query_context, ask at most one
  question if needed, then create_ticket and give them the ticket number.
- If they are angry, report data loss, or the issue is outside the tool, create a 'high' ticket and say a human will follow up.
- Never promise a fix time, never invent features, never ask for passwords or API keys.
- If asked about a ticket, use check_ticket."""

class SupportAgent:
    def __init__(self, store=None, client=None):
        self.store, self.client = store or TicketStore(), client
        self.history, self.context = [], {}

    def set_context(self, question="", sql="", error=""):
        self.context = {"question": question, "sql": sql, "error": error}

    def _handlers(self):
        return {
            "get_last_query_context": lambda: json.dumps(self.context),
            "create_ticket": lambda summary, severity="normal": f"Ticket #{self.store.create(summary, severity, **self.context)} created",
            "check_ticket": lambda ticket_id: json.dumps(self.store.get(ticket_id) or "not found"),
        }

    def chat(self, user_message):
        self.history.append({"role": "user", "content": user_message})
        text, self.history = llm.run_tool_loop(SYSTEM, self.history, TOOLS, self._handlers(),
                                               max_steps=5, client=self.client, max_tokens=600)
        return text or "Sorry, I couldn't process that. A human will take a look if you file a ticket."
