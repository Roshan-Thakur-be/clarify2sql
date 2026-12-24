"""Clarification engine: detects ambiguity BEFORE generating SQL.

Layer 1 (rule-based, offline): 
  - term -> multiple columns/tables match (e.g. "date", "name", "city")
  - vague words ("recent", "top", "best", "big") with no explicit bound
Layer 2 (LLM, optional): see llm.py `find_ambiguities`.
"""
import re
from dataclasses import dataclass, field

# vague word -> (question, options)
VAGUE = {
    "recent":  ("What time window counts as 'recent'?", ["last 7 days", "last 30 days", "last 90 days"]),
    "recently":("What time window counts as 'recently'?", ["last 7 days", "last 30 days", "last 90 days"]),
    "top":     ("How many results do you want for 'top'?", ["top 3", "top 5", "top 10"]),
    "best":    ("What does 'best' mean here?", ["highest total sales", "highest quantity", "highest price"]),
    "big":     ("What does 'big' mean here?", ["highest value", "highest quantity"]),
    "old":     ("What does 'old' mean here?", ["earliest date", "older than 1 year"]),
}
STOP = {"the","a","an","of","in","by","for","per","with","and","or","to","show","list","get","me",
        "all","each","what","which","who","how","many","much","is","are","was","were","from","on","at"}

@dataclass
class Clarification:
    term: str
    question: str
    options: list = field(default_factory=list)

def _tokens(q):
    return [t for t in re.findall(r"[a-z_]+", q.lower()) if t not in STOP]

def _singular(w):
    return w[:-1] if w.endswith("s") and len(w) > 3 else w

def _col_matches(term, cols):
    """Columns whose name equals the term or contains it as an underscore part."""
    term = _singular(term)
    out = []
    for c in cols:
        parts = [_singular(p) for p in c.name.lower().split("_")]
        if term == c.name.lower() or term in parts:
            out.append(c)
    return out

def find_ambiguities(question, cols, answered=None):
    answered = answered or {}
    found, seen = [], set()
    toks = _tokens(question)
    tables = {c.table for c in cols}
    for t in toks:
        if t in seen or t in answered: continue
        seen.add(t)
        if t in VAGUE and not re.search(r"\b(top|last)\s+\d+", question.lower()):
            q, opts = VAGUE[t]
            found.append(Clarification(t, q, opts)); continue
        # skip words that are exact table names (unambiguous)
        if _singular(t) in {x.rstrip("s") for x in tables} or t in tables: continue
        m = _col_matches(t, cols)
        # same column name in several tables is only ambiguous if it's a bare word
        # AND the question doesn't already mention one of the owning tables
        owners = {c.table for c in m}
        mentioned = {x for x in tables if _singular(x) in map(_singular, toks) or x in toks}
        if len(m) > 1 and not (owners & mentioned):
            opts = [f"{c.table}.{c.name}" for c in m]
            found.append(Clarification(t, f"'{t}' could refer to several columns. Which one?", opts))
        elif len(m) == 1 and False: pass
    # "date" style: multiple date-ish columns inside ONE table
    for t in toks:
        if t in seen and t not in answered and t in ("date","time","when"):
            continue
    return found
