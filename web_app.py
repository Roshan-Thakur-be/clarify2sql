"""Local browser interface for Clarify2SQL."""
import os
import sqlite3
import tempfile
from pathlib import Path
from urllib.error import URLError

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from sqlclarify import llm
from sqlclarify.database import store_uploaded_sqlite
from sqlclarify.engine import Engine
from sqlclarify.seed_db import create_demo_db

try:
    app_secrets = st.secrets.to_dict()
except StreamlitSecretNotFoundError:
    app_secrets = {}

for setting in (
    "GEMINI_API_KEY",
    "ANTHROPIC_API_KEY",
    "SQLCLARIFY_PROVIDER",
    "GEMINI_MODEL",
    "GEMINI_FALLBACK_MODEL",
    "GEMINI_TIMEOUT_SECONDS",
):
    if not os.environ.get(setting) and app_secrets.get(setting):
        os.environ[setting] = str(app_secrets[setting])

DB_PATH = Path(__file__).resolve().parent / "demo.db"
if not DB_PATH.exists():
    create_demo_db(str(DB_PATH))

st.set_page_config(page_title="Clarify2SQL", page_icon="🔎")
st.title("Clarify2SQL")
st.caption("Ask database questions in plain English or chat with the AI.")

provider = llm.provider()
key_name = "GEMINI_API_KEY" if provider == "gemini" else "ANTHROPIC_API_KEY"
llm_ready = bool(os.environ.get(key_name))

st.sidebar.header("Clarify2SQL")
mode = st.sidebar.radio("Choose a mode", ["Text to SQL", "AI Chat"])
st.sidebar.caption(f"Provider: {provider}")
st.sidebar.caption(f"Model: {llm.model_name()}")
deep_accuracy = st.sidebar.checkbox(
    "Use slower, multi-step verification",
    value=False,
    help="Adds model-based ambiguity checks and database exploration for more thorough answers.",
)
if llm_ready:
    st.sidebar.success("AI provider is configured.")
else:
    st.sidebar.warning(f"Set {key_name} in the terminal before starting the app.")

if "sql_results" not in st.session_state:
    st.session_state.sql_results = []
if "sql_pending" not in st.session_state:
    st.session_state.sql_pending = None
if "sql_form_id" not in st.session_state:
    st.session_state.sql_form_id = 0
if "ai_history" not in st.session_state:
    st.session_state.ai_history = []

if "upload_tempdir" not in st.session_state:
    st.session_state.upload_tempdir = tempfile.TemporaryDirectory(prefix="sqlclarify-upload-")

uploaded_file = st.sidebar.file_uploader(
    "Use your own SQLite database",
    type=["db", "sqlite", "sqlite3"],
    help="Maximum file size: 100 MB.",
)
active_db_path = DB_PATH
active_db_id = "demo"
if uploaded_file:
    try:
        active_db_path, active_db_id, table_count = store_uploaded_sqlite(
            uploaded_file.getvalue(), st.session_state.upload_tempdir.name
        )
    except ValueError as exc:
        active_db_path = None
        active_db_id = f"invalid:{uploaded_file.name}"
        st.sidebar.error(str(exc))
    else:
        st.sidebar.success(f"Using uploaded database ({table_count} tables).")
else:
    st.sidebar.caption("Using the built-in demo database.")

st.sidebar.caption(
    f"Text-to-SQL sends the schema and question to {provider}, not the whole database. "
    "Multi-step verification also sends sample values and query results. AI Chat does not use this database."
)

if st.session_state.get("active_db_id") != active_db_id:
    st.session_state.sql_results = []
    st.session_state.sql_pending = None
    st.session_state.sql_form_id += 1
    st.session_state.active_db_id = active_db_id


def show_result(result):
    if result.status == "ok":
        st.code(result.sql, language="sql")
        st.dataframe(
            [dict(zip(result.columns, row)) for row in result.rows],
            use_container_width=True,
        )
        if result.reasoning:
            st.caption(result.reasoning)
    elif result.status == "error":
        st.error(result.message)
    else:
        st.error(result.message or "The query could not be completed.")

def ask_engine(question, answered=None):
    if active_db_path is None:
        return None
    try:
        engine = Engine(
            str(active_db_path),
            use_agent=deep_accuracy,
            use_llm_clarifier=deep_accuracy,
        )
        return engine.ask(question, answered)
    except (RuntimeError, ValueError, URLError, TimeoutError, sqlite3.Error) as exc:
        st.error(f"Text-to-SQL failed: {exc}")
        return None


if mode == "Text to SQL":
    st.header("Text to SQL")
    with st.form("sql_question_form", clear_on_submit=True):
        question = st.text_input("Ask a question about the selected database")
        submitted = st.form_submit_button("Ask", disabled=not llm_ready or active_db_path is None)
    if submitted and question.strip():
        with st.spinner("Generating and checking the SQL..."):
            result = ask_engine(question.strip())
        if result:
            if result.status == "needs_clarification":
                st.session_state.sql_pending = {
                    "question": question.strip(),
                    "answered": {},
                    "clarifications": result.clarifications,
                }
            else:
                st.session_state.sql_results.append({
                    "question": question.strip(),
                    "result": result,
                })

    pending = st.session_state.sql_pending
    if pending:
        st.info("Please clarify your question:")
        with st.form("clarification_form"):
            answers = dict(pending["answered"])
            form_id = st.session_state.sql_form_id
            for item in pending["clarifications"]:
                key = f"clarification_{form_id}_{item.term}"
                if item.options:
                    answers[item.term] = st.selectbox(item.question, item.options, key=key)
                else:
                    answers[item.term] = st.text_input(item.question, key=key)
            clarified = st.form_submit_button("Continue")
        if clarified:
            with st.spinner("Generating and checking the SQL..."):
                result = ask_engine(pending["question"], answers)
            if result:
                if result.status == "needs_clarification":
                    st.session_state.sql_pending = {
                        "question": pending["question"],
                        "answered": answers,
                        "clarifications": result.clarifications,
                    }
                    st.session_state.sql_form_id += 1
                else:
                    st.session_state.sql_results.append({
                        "question": pending["question"],
                        "result": result,
                    })
                    st.session_state.sql_pending = None

    for entry in st.session_state.sql_results:
        with st.chat_message("user"):
            st.write(entry["question"])
        with st.chat_message("assistant"):
            show_result(entry["result"])
elif mode == "AI Chat":
    st.header("AI Chat")
    for message in st.session_state.ai_history:
        with st.chat_message(message["role"]):
            content = message["content"]
            if isinstance(content, str):
                st.markdown(content)
            else:
                st.markdown("".join(
                    block.text for block in content if getattr(block, "type", None) == "text"
                ))

    with st.form("ai_chat_form", clear_on_submit=True):
        message = st.text_input("Message the AI")
        sent = st.form_submit_button("Send", disabled=not llm_ready)
    if sent and message.strip():
        try:
            with st.spinner("Waiting for the AI response..."):
                reply, history = llm.chat(message.strip(), st.session_state.ai_history)
        except (RuntimeError, ValueError, URLError, TimeoutError) as exc:
            st.error(f"AI chat failed: {exc}")
        else:
            st.session_state.ai_history = history
            st.rerun()
