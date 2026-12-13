import os, hmac, requests
from flask import Flask, request, jsonify, Response

from tools import chat_with_tools

app = Flask(__name__)
def _norm(n):
    return n.strip().upper().replace(" ", "_").replace("-", "_")

def _find(*names):
    want = {_norm(n) for n in names}
    for k, v in os.environ.items():
        if _norm(k) in want and v.strip():
            return v.strip()
    return ""

PASSWORD = _find("APP_PASSWORD", "PASSWORD")
KEY = _find("OPENROUTER_API_KEY", "OPENROUTER_KEY", "OPEN_ROUTER_API_KEY", "OPENAI_API_KEY")
DEFAULT_MODEL = "meta/muse-ember-1.1:free"
FALLBACK_MODEL = "openrouter/free"
# An env value of "openrouter/free" (the old default) is treated as unset so the new default applies;
# any other env value still overrides the model.
_env_model = os.environ.get("DEFAULT_MODEL", "").strip() or os.environ.get("MODEL", "").strip()
MODEL = DEFAULT_MODEL if _env_model in ("", FALLBACK_MODEL) else _env_model

def _should_fallback(result):
    if not result.get("error"):
        return False
    status = result.get("status")
    # status None = network error/timeout; retry on 404, 408, 429 and 5xx
    return status is None or status in (404, 408, 429) or status >= 500

HARDCODED_PROMPT = "You are a helpful, concise voice-friendly assistant."
_custom_prompt = _find("SYSTEM_PROMPT")
SYSTEM_PROMPT = _custom_prompt or HARDCODED_PROMPT

app.logger.warning("chat model=%s fallback=%s", MODEL, FALLBACK_MODEL)
app.logger.warning("custom system prompt=%s length=%d", "yes" if _custom_prompt else "no", len(SYSTEM_PROMPT))

def authed():
    pw = request.headers.get("X-App-Password", "")
    return bool(PASSWORD) and hmac.compare_digest(pw, PASSWORD)

@app.get("/")
def index():
    return Response(open(os.path.join(os.path.dirname(__file__), "index.html"), encoding="utf-8").read(), mimetype="text/html")

@app.get("/healthz")
def health():
    return "ok"

@app.post("/api/login")
def login():
    if not PASSWORD:
        return jsonify(error="APP_PASSWORD is not set in Render Environment"), 500
    return (jsonify(ok=True) if authed() else (jsonify(error="wrong password"), 401))

@app.post("/api/chat")
def chat():
    if not authed():
        return jsonify(error="unauthorized"), 401
    if not KEY:
        names = sorted(k for k in os.environ if any(t in k.upper() for t in ("OPEN", "ROUTER", "KEY", "PASS")))
        return jsonify(error="OPENROUTER_API_KEY is not set in Render Environment. Similar variable names found: " + (", ".join(repr(n) for n in names) or "none")), 500
    data = request.get_json(force=True)
    model = data.get("model") or MODEL
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + data.get("messages", [])[-30:]
    try:
        result = chat_with_tools(KEY, model, msgs)
        if _should_fallback(result) and model != FALLBACK_MODEL and not data.get("model"):
            app.logger.warning("model %s failed (status=%s); retrying with %s", model, result.get("status"), FALLBACK_MODEL)
            result = chat_with_tools(KEY, FALLBACK_MODEL, msgs)
        if result.get("error"):
            return jsonify(error=result["error"]), 502
        app.logger.info("completion ok model=%s", result.get("model"))
        return jsonify(reply=result.get("reply") or "", model=result.get("model"), tools_used=result.get("tools_used") or [])
    except Exception as e:
        return jsonify(error=str(e)[:200]), 502
