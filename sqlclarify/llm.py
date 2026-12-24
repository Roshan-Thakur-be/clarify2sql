"""Thin wrappers over the Anthropic and Gemini APIs."""
import json, logging, os, random, re, time, urllib.parse, urllib.request, uuid
from types import SimpleNamespace
from urllib.error import HTTPError

MODEL = os.environ.get("SQLCLARIFY_MODEL", "claude-sonnet-4-6")
GEMINI_RETRY_DELAYS = (1, 2, 4)
GEMINI_RETRYABLE_STATUSES = {429, 503}
DEFAULT_GEMINI_FALLBACK_MODEL = "gemini-3.6-flash"
DEFAULT_GEMINI_TIMEOUT_SECONDS = 30
SQL_MAX_OUTPUT_TOKENS = 512
logger = logging.getLogger(__name__)

class GeminiAPIError(RuntimeError):
    def __init__(self, status, message, request_id=None):
        self.status = status
        self.request_id = request_id
        suffix = f" (request_id={request_id})" if request_id else ""
        super().__init__(f"Gemini API request failed ({status}): {message}{suffix}")

def _gemini_request(model, payload):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model, safe='')}:generateContent"
    for attempt in range(len(GEMINI_RETRY_DELAYS) + 1):
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": os.environ["GEMINI_API_KEY"],
            },
            method="POST",
        )
        try:
            timeout = float(os.environ.get(
                "GEMINI_TIMEOUT_SECONDS", DEFAULT_GEMINI_TIMEOUT_SECONDS
            ))
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read())
        except HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")
            try:
                details = json.loads(details).get("error", {}).get("message", details)
            except json.JSONDecodeError:
                pass
            headers = getattr(exc, "headers", None)
            request_id = headers.get("x-goog-request-id") if headers else None
            if exc.code in GEMINI_RETRYABLE_STATUSES and attempt < len(GEMINI_RETRY_DELAYS):
                delay = GEMINI_RETRY_DELAYS[attempt] + random.uniform(0, 0.5)
                logger.warning(
                    "Gemini model %s returned HTTP %s (request_id=%s); retrying in %.2fs (attempt %s/%s)",
                    model, exc.code, request_id or "unknown", delay,
                    attempt + 1, len(GEMINI_RETRY_DELAYS),
                )
                time.sleep(delay)
                continue
            raise GeminiAPIError(exc.code, details, request_id) from exc
    raise RuntimeError("Gemini retry loop ended unexpectedly.")

def provider():
    return os.environ.get(
        "SQLCLARIFY_PROVIDER",
        "gemini" if os.environ.get("GEMINI_API_KEY") else "anthropic",
    ).lower()

def _model():
    if provider() == "gemini":
        return os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    return MODEL

def model_name():
    return _model()

class _GeminiMessages:
    def __init__(self):
        self._function_names = {}

    def create(self, model, max_tokens, system=None, tools=None, messages=None):
        contents = []
        for message in messages or []:
            role = message["role"]
            content = message["content"]
            parts = []
            if isinstance(content, str):
                parts.append({"text": content})
            elif role == "assistant":
                for block in content:
                    block_type = getattr(block, "type", None)
                    if block_type == "text":
                        parts.append({"text": block.text})
                    elif block_type == "tool_use":
                        self._function_names[block.id] = block.name
                        raw_part = getattr(block, "raw_part", None)
                        parts.append(raw_part or {
                            "functionCall": {"name": block.name, "args": block.input}
                        })
            else:
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        name = self._function_names.get(block["tool_use_id"])
                        if name is None:
                            raise ValueError("Gemini tool result has no matching function call")
                        parts.append({"functionResponse": {
                            "name": name,
                            "response": {"result": block["content"]},
                        }})
            if parts:
                contents.append({"role": "model" if role == "assistant" else "user", "parts": parts})

        payload = {
            "contents": contents,
            "generationConfig": {"maxOutputTokens": max_tokens},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            payload["tools"] = [{
                "functionDeclarations": [{
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["input_schema"],
                } for tool in tools]
            }]

        try:
            result = _gemini_request(model, payload)
        except GeminiAPIError as primary_error:
            fallback_model = os.environ.get(
                "GEMINI_FALLBACK_MODEL", DEFAULT_GEMINI_FALLBACK_MODEL
            ).strip()
            if (primary_error.status not in GEMINI_RETRYABLE_STATUSES
                    or not fallback_model or fallback_model == model):
                raise
            logger.warning(
                "Gemini primary model %s exhausted retries; trying fallback model %s",
                model, fallback_model,
            )
            try:
                result = _gemini_request(fallback_model, payload)
            except GeminiAPIError as fallback_error:
                raise RuntimeError(
                    f"{primary_error}; fallback model {fallback_model} also failed: {fallback_error}"
                ) from fallback_error

        candidates = result.get("candidates", [])
        if not candidates:
            reason = result.get("promptFeedback", {}).get("blockReason", "no response candidate")
            raise RuntimeError(f"Gemini returned no response candidate: {reason}")

        blocks = []
        for part in candidates[0].get("content", {}).get("parts", []):
            if "text" in part:
                blocks.append(SimpleNamespace(type="text", text=part["text"]))
            elif "functionCall" in part:
                call = part["functionCall"]
                call_id = f"gemini_{uuid.uuid4().hex}"
                self._function_names[call_id] = call["name"]
                blocks.append(SimpleNamespace(
                    type="tool_use",
                    id=call_id,
                    name=call["name"],
                    input=call.get("args", {}),
                    raw_part=part,
                ))
        stop_reason = "tool_use" if any(block.type == "tool_use" for block in blocks) else "end_turn"
        return SimpleNamespace(content=blocks, stop_reason=stop_reason)

class _GeminiClient:
    def __init__(self):
        self.messages = _GeminiMessages()

def _client():
    if provider() == "gemini":
        if not os.environ.get("GEMINI_API_KEY"):
            raise ValueError("Set GEMINI_API_KEY to use the Gemini provider.")
        return _GeminiClient()
    if provider() != "anthropic":
        raise ValueError(f"Unsupported SQLCLARIFY_PROVIDER: {provider()}")
    import anthropic
    return anthropic.Anthropic()

def _ask(system, user, max_tokens=800):
    msg = _client().messages.create(model=_model(), max_tokens=max_tokens, system=system,
                                    messages=[{"role": "user", "content": user}])
    return "".join(b.text for b in msg.content if b.type == "text")

def chat(message, history=None, client=None):
    """Return a general AI chat reply and the updated conversation history."""
    messages = list(history or [])
    messages.append({"role": "user", "content": message})
    response = (client or _client()).messages.create(
        model=_model(),
        max_tokens=1000,
        system=("You are a helpful AI chatbot. Answer clearly and honestly. "
                "Do not claim to have queried or changed the user's database."),
        messages=messages,
    )
    reply = "".join(block.text for block in response.content if block.type == "text").strip()
    if not reply:
        raise RuntimeError("The AI chat returned no text response.")
    messages.append({"role": "assistant", "content": response.content})
    return reply, messages

def find_ambiguities(question, schema, answered):
    """LLM layer: catches ambiguity the rules miss. Returns list of dicts."""
    system = ("You review natural-language database questions for ambiguity given a schema. "
              "Return ONLY JSON: a list of {\"term\":..., \"question\":..., \"options\":[...]} "
              "for genuinely ambiguous parts (max 3). Return [] if the question is answerable as is. "
              "Do not re-ask anything already answered.")
    user = f"Schema:\n{schema}\n\nQuestion: {question}\nAlready answered: {json.dumps(answered)}"
    raw = re.sub(r"```json|```", "", _ask(system, user, max_tokens=SQL_MAX_OUTPUT_TOKENS)).strip()
    try: return json.loads(raw)
    except Exception: return []

def generate_sql(question, schema, answered):
    system = ("You write a single read-only SQLite SELECT query. Use only the given schema. "
              "Honour the user's clarifications exactly. Output ONLY the SQL, no prose, no fences.")
    user = f"Schema:\n{schema}\n\nQuestion: {question}\nClarifications: {json.dumps(answered)}"
    return re.sub(r"```sql|```", "", _ask(system, user, max_tokens=SQL_MAX_OUTPUT_TOKENS)).strip()

def repair_sql(question, schema, bad_sql, error):
    system = "Fix this SQLite query. Output ONLY the corrected SQL."
    user = f"Schema:\n{schema}\n\nQuestion: {question}\nBad SQL: {bad_sql}\nError: {error}"
    return re.sub(r"```sql|```", "", _ask(system, user, max_tokens=SQL_MAX_OUTPUT_TOKENS)).strip()


def run_tool_loop(system, messages, tools, handlers, max_steps=8, client=None,
                  max_tokens=1500, stop_when=None):
    """Generic agent loop: model calls tools until it answers in plain text
    (or until stop_when() returns True). Returns (final_text, messages)."""
    client = client or _client()
    for _ in range(max_steps):
        msg = client.messages.create(model=_model(), max_tokens=max_tokens, system=system,
                                     tools=tools, messages=messages)
        messages.append({"role": "assistant", "content": msg.content})
        if msg.stop_reason != "tool_use":
            return "".join(b.text for b in msg.content if b.type == "text"), messages
        results = []
        for b in msg.content:
            if b.type == "tool_use":
                try:
                    out = handlers[b.name](**b.input)
                except Exception as e:  # tell the model, let it recover
                    out = f"Error: {e}"
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": str(out)})
        messages.append({"role": "user", "content": results})
        if stop_when and stop_when():
            return "", messages
    return "", messages
