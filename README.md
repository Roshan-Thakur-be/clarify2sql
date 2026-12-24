<<<<<<< HEAD
# SQL Clarify — Text-to-SQL with a Clarification Engine

Most text-to-SQL tools guess when a question is ambiguous. This one **asks first**.

## Pipeline
question → schema introspection → **clarification engine** (rules + LLM) → ask user →
SQL generation → validator (read-only, compiles) → self-repair loop → execute → results

## Run
```
pip install -r requirements.txt
python cli.py
pytest
```
Gemini is selected automatically when `GEMINI_API_KEY` is set. In PowerShell:
```
$env:GEMINI_API_KEY = "your-key"
$env:SQLCLARIFY_PROVIDER = "gemini"  # optional when GEMINI_API_KEY is set
python cli.py
```
The default Gemini model is the low-latency `gemini-3.5-flash-lite`; override it with `GEMINI_MODEL`.
Gemini `429` and `503` overload responses are retried with 1, 2, and 4 second base delays plus jitter.
After retries, the app falls back to `gemini-3.6-flash`; override `GEMINI_FALLBACK_MODEL`
with another model available to your API key or set it to an empty string to disable fallback.
Gemini requests time out after 30 seconds by default; set `GEMINI_TIMEOUT_SECONDS` to change this.
Gemini function-call parts are replayed with their original metadata, including thought signatures,
across tool rounds.
Anthropic remains available with `ANTHROPIC_API_KEY` and `SQLCLARIFY_PROVIDER=anthropic`.
Without a provider key, only rule-based clarification is available; SQL generation is disabled.

In the CLI, ask a database question directly for text-to-SQL. Type `/chat` for a general AI conversation
and `/back` to return to SQL mode. `/help` opens the SQL Clarify support agent.

## Browser app
Install dependencies, then run this in PowerShell:
```
$env:GEMINI_API_KEY = "your-key"
$env:SQLCLARIFY_PROVIDER = "gemini"
$env:GEMINI_FALLBACK_MODEL = "gemini-3.5-flash-lite"  # optional override
python -m streamlit run web_app.py
```
Open the local URL printed by Streamlit (normally `http://localhost:8501`). Use the sidebar to switch
between **Text to SQL** and **AI Chat**. Browser mode uses the faster, rule-based clarification path
by default; enable **Use slower, multi-step verification** for model-based clarification and agent checks.
In the sidebar, upload a `.db`, `.sqlite`, or `.sqlite3` file (up to 100 MB) to query your own SQLite
database instead of the bundled demo. The upload is stored temporarily on the machine running the app
and opened read-only; switching databases clears the displayed SQL results and pending clarifications.
Text-to-SQL sends the database schema and question to the selected AI provider, while multi-step
verification also sends sample values and query results. AI Chat does not access the selected database.

## Deploy a shareable browser app
This app can be hosted on [Streamlit Community Cloud](https://share.streamlit.io/) and shared with a
teacher using its `*.streamlit.app` URL. First push this project to a GitHub repository. From the project
folder in PowerShell, initialize and push it (replace the URL with your empty GitHub repository URL):
```
git init
git add .
git status
```
Check that `git status` does not list API keys, `.env` files, local databases, or virtual environments.
Then push:
```
git commit -m "Initial Clarify2SQL project"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPOSITORY.git
git push -u origin main
```

At [share.streamlit.io](https://share.streamlit.io/), choose **Create app**, select the GitHub repository,
branch `main`, and entrypoint `web_app.py`. In **Advanced settings → Secrets**, add your provider key:
```
GEMINI_API_KEY = "your-gemini-api-key"
SQLCLARIFY_PROVIDER = "gemini"
```
Never put the real key in GitHub or in this README. Streamlit Cloud saves these values as app secrets;
the browser app reads them at startup. The hosted app uses temporary server storage for uploaded databases,
so uploads are not stored on your own computer; avoid uploading sensitive data to a public demo.
After deployment, share the URL Streamlit gives you. Push later code changes to GitHub to update the app.

## Team split (5 people)
1. Schema & DB layer (`schema.py`, `seed_db.py`, add Postgres/MySQL support)
2. Clarification engine (`clarifier.py`: better rules, ranking, fewer annoying questions)
3. LLM layer (`llm.py`: prompts, few-shot examples, model comparison)
4. Validation & safety (`validator.py`, `tests/`)
5. UI (Streamlit/Flask chat front-end) + evaluation (Spider/BIRD subset, accuracy with vs without clarification)

## Resume angle
Measure: accuracy and number of questions asked, with vs. without the clarification engine.

## Agents (added)
- **Accuracy agent** (`sqlclarify/agent.py`): explores tables, checks real column values, tests the query,
  sanity-checks the output, then submits. Turn off with `Engine(..., use_agent=False)` to compare accuracy.
- **Support agent** (`sqlclarify/support.py`): customer chat (`/help` in the CLI), files tickets (`tickets.db`),
  escalates angry/serious cases. `/wrong` reports the last answer as wrong with the query attached.
- `TicketStore.failed_cases()` returns user-reported bad answers: add them to your evaluation set.
=======
# clarify2sql
>>>>>>> dda83316979e5c37202ec8b171557892a8a42366
