import json
from io import BytesIO
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from sqlclarify import llm
from sqlclarify import schema
from sqlclarify.agent import AccuracyAgent
from sqlclarify.seed_db import create_demo_db


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.data).encode()

class FakeGeminiHTTPError(HTTPError):
    def __init__(self, status):
        body = json.dumps({"error": {"message": "temporary overload"}}).encode()
        super().__init__(
            "https://generativelanguage.googleapis.com/test",
            status,
            "request failed",
            {"x-goog-request-id": "request-123"},
            BytesIO(body),
        )


def test_gemini_api_request_and_tool_translation(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse({
            "candidates": [{
                "content": {
                    "parts": [{
                        "functionCall": {
                            "name": "lookup",
                            "args": {"table": "orders"},
                        },
                        "thoughtSignature": "signed-tool-call",
                    }]
                }
            }]
        })

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "12")
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    client = llm._GeminiClient()
    tool_specs = [{
        "name": "lookup",
        "description": "Look up table data",
        "input_schema": {
            "type": "object",
            "properties": {"table": {"type": "string"}},
            "required": ["table"],
        },
    }]
    response = client.messages.create(
        model="gemini-test",
        max_tokens=300,
        system="Use the tool.",
        tools=tool_specs,
        messages=[{"role": "user", "content": "Inspect orders"}],
    )

    request = captured["request"]
    body = json.loads(request.data)
    assert captured["timeout"] == 12
    assert request.get_header("X-goog-api-key") == "test-key"
    assert body["systemInstruction"]["parts"][0]["text"] == "Use the tool."
    assert body["tools"][0]["functionDeclarations"][0]["name"] == "lookup"
    assert response.stop_reason == "tool_use"
    assert response.content[0].input == {"table": "orders"}

    follow_up = [
        {"role": "user", "content": "Inspect orders"},
        {"role": "assistant", "content": response.content},
        {"role": "user", "content": [{
            "type": "tool_result",
            "tool_use_id": response.content[0].id,
            "content": "found 4 rows",
        }]},
    ]
    client.messages.create(model="gemini-test", max_tokens=300, messages=follow_up)
    body = json.loads(captured["request"].data)
    assert body["contents"][1]["role"] == "model"
    assert body["contents"][1]["parts"][0]["functionCall"]["name"] == "lookup"
    assert body["contents"][1]["parts"][0]["thoughtSignature"] == "signed-tool-call"
    assert body["contents"][2]["parts"][0]["functionResponse"]["response"]["result"] == "found 4 rows"


def test_gemini_provider_is_selected_from_key(monkeypatch):
    monkeypatch.delenv("SQLCLARIFY_PROVIDER", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert llm.provider() == "gemini"

def test_gemini_model_defaults_to_fast_lite_and_can_be_overridden(monkeypatch):
    monkeypatch.delenv("SQLCLARIFY_PROVIDER", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert llm.model_name() == "gemini-3.5-flash-lite"
    monkeypatch.setenv("GEMINI_MODEL", "custom-gemini-model")
    assert llm.model_name() == "custom-gemini-model"

def test_chat_keeps_conversation_history():
    class FakeChatClient:
        class Messages:
            def create(self, **kwargs):
                assert kwargs["messages"][-2]["content"] == "Hi"
                assert kwargs["messages"][-1]["content"] == "Follow-up"
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text="Hello again.")]
                )

        messages = Messages()

    history = [{"role": "user", "content": "Hi"}]
    reply, updated = llm.chat("Follow-up", history, client=FakeChatClient())
    assert reply == "Hello again."
    assert updated[-2]["content"] == "Follow-up"
    assert updated[-1]["role"] == "assistant"

def test_gemini_api_error_does_not_expose_key(monkeypatch):
    class FakeHTTPError(llm.HTTPError):
        def __init__(self):
            super().__init__("https://example.test/?key=secret", 400, "bad request", {}, None)

        def read(self):
            return b'{"error":{"message":"invalid model"}}'

    def fail_urlopen(*args, **kwargs):
        raise FakeHTTPError()

    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    monkeypatch.setattr(llm.urllib.request, "urlopen", fail_urlopen)
    try:
        llm._GeminiClient().messages.create(
            model="gemini-test", max_tokens=100, messages=[{"role": "user", "content": "hi"}]
        )
    except RuntimeError as exc:
        assert "invalid model" in str(exc)
        assert "secret" not in str(exc)
    else:
        raise AssertionError("Gemini HTTP errors must be reported")

def test_gemini_retries_overload_with_exponential_backoff(monkeypatch):
    attempts = []
    delays = []

    def fake_urlopen(request, timeout):
        attempts.append(request.full_url)
        if len(attempts) < 3:
            raise FakeGeminiHTTPError(503)
        return FakeResponse({"candidates": [{"content": {"parts": [{"text": "Recovered"}]}}]})

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(llm.time, "sleep", delays.append)
    monkeypatch.setattr(llm.random, "uniform", lambda start, end: 0)
    response = llm._GeminiClient().messages.create(
        model="gemini-test",
        max_tokens=100,
        messages=[{"role": "user", "content": "hello"}],
    )

    assert response.content[0].text == "Recovered"
    assert len(attempts) == 3
    assert delays == [1, 2]

@pytest.mark.parametrize("configured_fallback", [None, "gemini-fallback"])
def test_gemini_falls_back_after_retry_exhaustion(monkeypatch, configured_fallback):
    attempted_models = []
    delays = []

    def fake_urlopen(request, timeout):
        attempted_models.append(request.full_url.split("/models/")[1].split(":")[0])
        if len(attempted_models) <= len(llm.GEMINI_RETRY_DELAYS) + 1:
            raise FakeGeminiHTTPError(503)
        return FakeResponse({"candidates": [{"content": {"parts": [{"text": "Fallback"}]}}]})

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    if configured_fallback is None:
        monkeypatch.delenv("GEMINI_FALLBACK_MODEL", raising=False)
        expected_fallback = llm.DEFAULT_GEMINI_FALLBACK_MODEL
    else:
        monkeypatch.setenv("GEMINI_FALLBACK_MODEL", configured_fallback)
        expected_fallback = configured_fallback
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(llm.time, "sleep", delays.append)
    monkeypatch.setattr(llm.random, "uniform", lambda start, end: 0)
    response = llm._GeminiClient().messages.create(
        model="gemini-primary",
        max_tokens=100,
        messages=[{"role": "user", "content": "hello"}],
    )

    assert response.content[0].text == "Fallback"
    assert len(attempted_models) == len(llm.GEMINI_RETRY_DELAYS) + 2
    assert attempted_models[-1] == expected_fallback
    assert delays == [1, 2, 4]


def test_accuracy_agent_uses_gemini_function_call(tmp_path, monkeypatch):
    db = create_demo_db(str(tmp_path / "demo.db"))
    cols = schema.introspect(db)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("SQLCLARIFY_PROVIDER", "gemini")
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse({
        "candidates": [{
            "content": {
                "parts": [{
                    "functionCall": {
                        "name": "submit_final_sql",
                        "args": {
                            "sql": "SELECT count(*) FROM employees",
                            "reasoning": "Counts employee rows.",
                        },
                    }
                }]
            }
        }]
    }))

    sql, reasoning = AccuracyAgent(db, cols).solve("count employees", {})
    assert sql == "SELECT count(*) FROM employees"
    assert reasoning == "Counts employee rows."
