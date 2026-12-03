import os, hmac, requests
from flask import Flask, request, jsonify, Response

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
        r = requests.post("https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": "Bearer " + KEY}, json={"model": model, "messages": msgs}, timeout=90)
        j = r.json()
        if r.status_code != 200:
            return jsonify(error=(j.get("error", {}) or {}).get("message", "model error")), 502
        app.logger.info("completion ok model=%s", j.get("model"))
        return jsonify(reply=j["choices"][0]["message"]["content"], model=j.get("model"))
    except Exception as e:
        return jsonify(error=str(e)[:200]), 502
