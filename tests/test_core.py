from sqlclarify import schema, clarifier, validator, llm
from sqlclarify.engine import Engine
from sqlclarify.seed_db import create_demo_db
import pytest

@pytest.fixture(scope="module")
def db(tmp_path_factory):
    return create_demo_db(str(tmp_path_factory.mktemp("d") / "t.db"))

def test_ambiguous_name(db):
    cols = schema.introspect(db)
    r = clarifier.find_ambiguities("show name of people in pune", cols)
    assert any(c.term == "name" for c in r)

def test_vague_recent(db):
    cols = schema.introspect(db)
    r = clarifier.find_ambiguities("show recent orders", cols)
    assert any(c.term == "recent" for c in r)

def test_answered_not_reasked(db):
    cols = schema.introspect(db)
    r = clarifier.find_ambiguities("show recent orders", cols, {"recent": "last 30 days"})
    assert not any(c.term == "recent" for c in r)

def test_clear_question(db):
    cols = schema.introspect(db)
    assert clarifier.find_ambiguities("count employees", cols) == []

def test_validator(db):
    assert validator.validate("SELECT count(*) FROM employees", db)[0]
    assert not validator.validate("DROP TABLE employees", db)[0]
    assert not validator.validate("SELECT 1; SELECT 2", db)[0]
    assert not validator.validate("SELECT * FROM nope", db)[0]

def test_fast_engine_skips_optional_llm_ambiguity_call(db, monkeypatch):
    def unexpected_clarifier_call(*args, **kwargs):
        raise AssertionError("Fast mode should use rule-based clarification only")

    monkeypatch.setattr(llm, "find_ambiguities", unexpected_clarifier_call)
    monkeypatch.setattr(
        llm, "generate_sql",
        lambda question, schema_text, answered: "SELECT count(*) FROM employees",
    )
    result = Engine(db, use_agent=False, use_llm_clarifier=False).ask("count employees")
    assert result.status == "ok"
    assert result.rows[0][0] == 40
