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
MODEL = os.environ.get("DEFAULT_MODEL", "openrouter/free")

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
    msgs = [{"role": "system", "content": "You are a helpful, concise voice-friendly assistant."}] + data.get("messages", [])[-30:]
    try:
        result = chat_with_tools(KEY, model, msgs)
        if result.get("error"):
            return jsonify(error=result["error"]), 502
        app.logger.info("completion ok model=%s", result.get("model"))
        return jsonify(reply=result.get("reply") or "", model=result.get("model"), tools_used=result.get("tools_used") or [])
    except Exception as e:
        return jsonify(error=str(e)[:200]), 502
