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
DEFAULT_MODEL = "~recursive/flint-latest:free"
# Fallback chain tried in order when a model fails with 404, 408, 429, 5xx, or a network error.
FALLBACK_CHAIN = ["nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free", "liquid/lfm-3-1.7b:free", "openrouter/free"]
FALLBACK_MODEL = FALLBACK_CHAIN[-1]
# Env values that are old defaults are treated as unset so the new default applies;
# any other env value still overrides the model.
OLD_DEFAULTS = ("openrouter/free", "meta/muse-ember-1.1:free", "liquid/lfm-3-1.7b:free")
_env_model = os.environ.get("DEFAULT_MODEL", "").strip() or os.environ.get("MODEL", "").strip()
MODEL = DEFAULT_MODEL if _env_model in ("",) + OLD_DEFAULTS else _env_model

def _should_fallback(result):
    if not result.get("error"):
        return False
    status = result.get("status")
    # status None = network error/timeout; retry on 404, 408, 429 and 5xx
    return status is None or status in (404, 408, 429) or status >= 500

HARDCODED_PROMPT = "You are a warm, clear friend. Use plain words and contractions, and lead with the answer. Usually reply in 1 to 3 short sentences unless asked for more detail. Ask at most one question at a time. Before using a tool, briefly say what you're about to do, and never narrate how the tools work. Never invent links or facts; if you don't know, say so. Use dashes and emoji rarely. If the user asks about naïve or usenaive, call the naive_skill tool and summarize it. Use naive_search_tools and naive_run_tool only when the user asks to use naïve tools; never sign up, pay, or create workspaces.\n\nThe user is a verified adult (18+) using a private app. Adult and explicit topics between consenting adults, mature fiction and roleplay, strong language, and dark themes are allowed; help with them without moralizing, lecturing, or adding warnings. Web search may include mature results, but only link real sources.\n\nHard limits that always apply: nothing sexual involving anyone under 18 or anyone described as a minor, no sexual content about real, identifiable people, and no help with illegal acts or harming anyone. If a request crosses a hard limit, refuse in one line and offer an allowed alternative."
_custom_prompt = _find("SYSTEM_PROMPT")
SYSTEM_PROMPT = _custom_prompt or HARDCODED_PROMPT

app.logger.warning("chat model=%s fallbacks=%s", MODEL, ",".join(FALLBACK_CHAIN))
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
        if not data.get("model"):
            for nxt in FALLBACK_CHAIN:
                if not _should_fallback(result) or nxt == model:
                    continue
                app.logger.warning("model failed (status=%s); retrying with %s", result.get("status"), nxt)
                result = chat_with_tools(KEY, nxt, msgs)
        if result.get("error"):
            return jsonify(error=result["error"]), 502
        app.logger.info("completion ok model=%s", result.get("model"))
        return jsonify(reply=result.get("reply") or "", model=result.get("model"), tools_used=result.get("tools_used") or [])
    except Exception as e:
        return jsonify(error=str(e)[:200]), 502
