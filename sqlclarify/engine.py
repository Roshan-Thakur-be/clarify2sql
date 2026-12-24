from dataclasses import dataclass, field
from . import schema as S, clarifier, validator, llm
from .agent import AccuracyAgent

@dataclass
class Result:
    status: str                      # "needs_clarification" | "ok" | "error"
    clarifications: list = field(default_factory=list)
    sql: str = ""
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    message: str = ""
    reasoning: str = ""

class Engine:
    def __init__(self, db_path, use_llm=True, use_agent=True, client=None,
                 use_llm_clarifier=True):
        self.db, self.use_llm, self.use_agent = db_path, use_llm, use_agent
        self.use_llm_clarifier = use_llm_clarifier
        self.cols = S.introspect(db_path)
        self.schema = S.schema_text(self.cols)
        self.agent = AccuracyAgent(db_path, self.cols, client=client)

    def ask(self, question, answered=None):
        """answered: {term: chosen option}. Call again with it after the user replies."""
        answered = answered or {}
        pending = clarifier.find_ambiguities(question, self.cols, answered)
        if self.use_llm and self.use_llm_clarifier:
            known = {c.term for c in pending}
            for d in llm.find_ambiguities(question, self.schema, answered):
                if d.get("term") not in known and d.get("term") not in answered:
                    pending.append(clarifier.Clarification(d["term"], d["question"], d.get("options", [])))
        if pending:
            return Result("needs_clarification", clarifications=pending)
        if not self.use_llm:
            return Result("error", message="LLM disabled: cannot generate SQL.")
        reasoning = ""
        if self.use_agent:
            sql, reasoning = self.agent.solve(question, answered)
        if not self.use_agent or not sql:   # fallback to one-shot
            sql = llm.generate_sql(question, self.schema, answered)
        for _ in range(2):  # self-repair loop
            ok, msg = validator.validate(sql, self.db)
            if ok: break
            sql = llm.repair_sql(question, self.schema, sql, msg)
        else:
            return Result("error", sql=sql, message=msg)
        cols, rows = validator.run(sql, self.db)
        return Result("ok", sql=sql, columns=cols, rows=rows, reasoning=reasoning)
