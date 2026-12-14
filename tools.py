"""Tools chat-lite can call: web search, page fetch, sandboxed files, capped shell, and naïve tools.

Web search and page fetch reuse the research-agent helpers in agent_tools.py
(DuckDuckGo with a Wikipedia backup, then readable page text).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (chat-lite)"}
MAX_SHELL_OUTPUT = 8000
MAX_FILE_CHARS = 200_000
MAX_TOOL_ROUNDS = 6
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

STOPWORDS = {
    "what", "is", "are", "the", "a", "an", "of", "to", "in", "for", "and", "or", "how", "does",
    "do", "why", "who", "when", "where", "which", "explained", "explain", "simply", "simple",
    "best", "ways", "way", "tips", "about", "with", "on", "can", "it", "its", "be", "actually",
    "work", "works", "beginners", "beginner", "guide", "intro", "introduction", "basics",
}

WORK_ROOT = os.path.abspath(os.environ.get("WORK_DIR") or os.path.join(os.path.dirname(__file__), "work"))


def keywords(topic: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", topic.lower())
    return {w for w in words if w not in STOPWORDS and len(w) > 1}


def is_relevant(text: str, topic: str) -> bool:
    kws = keywords(topic)
    if not kws:
        return True
    low = text.lower()
    hits = sum(1 for w in kws if w in low)
    return hits >= max(1, (len(kws) + 1) // 2)


def _search_ddg(topic: str, max_results: int) -> list[dict]:
    from ddgs import DDGS

    with DDGS() as ddgs:
        results = ddgs.text(topic, max_results=max_results, safesearch="off") or []
    return [{"title": r.get("title", ""), "url": r.get("href", "")} for r in results if r.get("href")]


def _search_wikipedia(topic: str, max_results: int) -> list[dict]:
    query = " ".join(sorted(keywords(topic))) or topic
    resp = requests.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": max_results,
            "format": "json",
        },
        headers=HEADERS,
        timeout=15,
    )
    resp.raise_for_status()
    hits = resp.json().get("query", {}).get("search", [])
    return [
        {"title": h["title"], "url": "https://en.wikipedia.org/wiki/" + quote(h["title"].replace(" ", "_"))}
        for h in hits
    ]


def search_web(topic: str, max_results: int = 5) -> list[dict]:
    """Top on-topic results from DuckDuckGo, topped up from Wikipedia when needed."""
    results = []
    try:
        results = [r for r in _search_ddg(topic, max_results) if is_relevant(r["title"] + " " + r["url"], topic)]
    except Exception:
        results = []
    if len(results) < max_results:
        try:
            seen = {r["url"] for r in results}
            results += [r for r in _search_wikipedia(topic, max_results) if r["url"] not in seen]
        except Exception:
            pass
    if not results:
        raise RuntimeError("no search results from any source")
    return results[:max_results]


def fetch_page(url: str, timeout: int = 15, max_chars: int = 8000) -> str:
    """Download a page and return its visible text."""
    resp = requests.get(url, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ").split())
    if not text:
        raise ValueError("page had no readable text")
    return text[:max_chars]


def _ensure_work_root() -> str:
    root = os.path.realpath(WORK_ROOT)
    os.makedirs(root, exist_ok=True)
    return root


def safe_path(rel: str) -> str:
    """Resolve a path inside the work folder; raise if it would escape."""
    if rel is None or not str(rel).strip():
        raise ValueError("path required")
    raw = str(rel).strip()
    if os.path.isabs(raw) or Path(raw).is_absolute():
        raise ValueError("path must be inside the work folder")
    root = _ensure_work_root()
    full = os.path.realpath(os.path.join(root, raw))
    if full != root and not full.startswith(root + os.sep):
        raise ValueError("path is outside the work folder")
    return full


def _clip(text: str, limit: int | None = None) -> str:
    if limit is None:
        limit = MAX_SHELL_OUTPUT
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...[truncated, {len(text)} chars total]"


def list_files(path: str = ".") -> str:
    full = safe_path(path or ".")
    if not os.path.exists(full):
        raise FileNotFoundError(f"not found: {path}")
    if not os.path.isdir(full):
        raise NotADirectoryError(f"not a folder: {path}")
    root = _ensure_work_root()
    lines = []
    for dirpath, dirnames, filenames in os.walk(full, followlinks=False):
        real = os.path.realpath(dirpath)
        if real != root and not real.startswith(root + os.sep):
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        rel_dir = os.path.relpath(real, root)
        for name in sorted(dirnames):
            rel = name if rel_dir == "." else os.path.join(rel_dir, name)
            lines.append(rel + "/")
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            rel = name if rel_dir == "." else os.path.join(rel_dir, name)
            lines.append(rel)
        if len(lines) >= 200:
            lines = lines[:200]
            lines.append("...[truncated]")
            break
    return "\n".join(lines) if lines else "(empty)"


def read_file(path: str) -> str:
    full = safe_path(path)
    if not os.path.isfile(full):
        raise FileNotFoundError(f"not a file: {path}")
    data = Path(full).read_text(encoding="utf-8", errors="replace")
    return _clip(data, MAX_FILE_CHARS)


def write_file(path: str, content: str) -> str:
    full = safe_path(path)
    if full == _ensure_work_root():
        raise ValueError("cannot overwrite the work folder itself")
    parent = os.path.dirname(full)
    root = _ensure_work_root()
    if parent != root and not parent.startswith(root + os.sep):
        raise ValueError("path is outside the work folder")
    os.makedirs(parent, exist_ok=True)
    text = "" if content is None else str(content)
    if len(text) > MAX_FILE_CHARS:
        raise ValueError(f"content too large (max {MAX_FILE_CHARS} chars)")
    Path(full).write_text(text, encoding="utf-8")
    rel = os.path.relpath(full, root)
    return f"wrote {len(text)} chars to {rel}"


def _scrubbed_env() -> dict[str, str]:
    env = {}
    for k, v in os.environ.items():
        ku = k.upper()
        if any(s in ku for s in ("KEY", "SECRET", "TOKEN", "PASSWORD", "PASSWD", "CREDENTIAL", "AUTH")):
            continue
        env[k] = v
    env["PATH"] = os.environ.get("PATH", "/usr/bin:/bin")
    env["HOME"] = _ensure_work_root()
    env["TMPDIR"] = _ensure_work_root()
    return env


def run_shell(command: str) -> str:
    if not command or not str(command).strip():
        raise ValueError("command required")
    timeout = int(os.environ.get("SHELL_TIMEOUT", "20"))
    root = _ensure_work_root()
    try:
        proc = subprocess.run(
            str(command),
            shell=True,
            cwd=root,
            env=_scrubbed_env(),
            capture_output=True,
            text=True,
            timeout=timeout,
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") + (("\n" + exc.stderr) if exc.stderr else "")
        return f"timed out after {timeout}s\n{_clip(out)}"
    parts = []
    if proc.stdout:
        parts.append(proc.stdout)
    if proc.stderr:
        parts.append(proc.stderr)
    body = _clip("\n".join(parts))
    if proc.returncode != 0:
        return f"exit {proc.returncode}\n{body}".rstrip()
    return body or "(no output)"


# ---- naïve (usenaive.ai) tools -------------------------------------------------
# Docs: skills/naive.md (copy of https://usenaive.ai/skill.md).
# The tool gateway API lives at https://api.vetta.sh and needs NAIVE_API_KEY.
NAIVE_API_BASE = "https://api.vetta.sh"
NAIVE_SKILL_PATH = os.path.join(os.path.dirname(__file__), "skills", "naive.md")
NAIVE_MAX_RESULT_CHARS = 12000
NAIVE_NOT_CONFIGURED = (
    "not configured: NAIVE_API_KEY is not set. Get a key at "
    "https://developers.usenaive.ai/connect (Connect -> API keys) and add it as NAIVE_API_KEY."
)
# Only read-only data/web tools may be run from chat. Anything that sends, posts,
# buys, moves money, or provisions resources is refused.
NAIVE_BLOCKED_WORDS = (
    "email", "sms", "send", "reply", "forward", "post", "publish", "buy", "purchase",
    "domain", "card", "wallet", "trade", "order", "pay", "transfer", "phone", "number",
    "company", "identity", "identities", "workspace", "agent", "session", "browser",
    "computer", "sandbox", "deploy", "vault", "connection", "connect", "delete", "create",
)
NAIVE_ALLOWED_PREFIXES = ("web.", "search.", "data.", "social_data.")


def _naive_key() -> str:
    for k, v in os.environ.items():
        if k.strip().upper() == "NAIVE_API_KEY" and v.strip():
            return v.strip()
    return ""


def naive_skill() -> str:
    """Return the bundled naïve skill guide."""
    try:
        text = Path(NAIVE_SKILL_PATH).read_text(encoding="utf-8")
    except OSError:
        return "error: naïve skill file is missing"
    status = "configured" if _naive_key() else "NOT configured (NAIVE_API_KEY missing)"
    return f"naïve API key: {status}\n\n" + _clip(text, 30000)


def _naive_request(method: str, path: str, **kw):
    key = _naive_key()
    if not key:
        return None, NAIVE_NOT_CONFIGURED
    try:
        resp = requests.request(
            method,
            NAIVE_API_BASE + path,
            headers={"Authorization": "Bearer " + key, "Accept": "application/json"},
            timeout=60,
            **kw,
        )
    except Exception as exc:
        return None, f"error: naïve request failed: {str(exc)[:200]}"
    try:
        data = resp.json()
    except Exception:
        data = {"raw": (resp.text or "")[:2000]}
    if resp.status_code >= 400:
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            return None, f"error: naïve {resp.status_code} {err.get('code') or ''}: {err.get('message') or ''}".strip()
        return None, f"error: naïve HTTP {resp.status_code}"
    return data, None


def naive_search_tools(query: str, limit: int = 8) -> str:
    query = str(query or "").strip()[:200]
    if not query:
        raise ValueError("query required")
    data, err = _naive_request("GET", "/v1/tools", params={"q": query, "limit": str(max(1, min(int(limit or 8), 20)))})
    if err:
        return err
    return _clip(json.dumps(data, ensure_ascii=False), NAIVE_MAX_RESULT_CHARS)


def _naive_tool_allowed(tool: str) -> bool:
    low = tool.lower()
    if not re.fullmatch(r"[a-z0-9_.:-]{1,450}", low):
        return False
    if any(w in low for w in NAIVE_BLOCKED_WORDS):
        return False
    return low.startswith(NAIVE_ALLOWED_PREFIXES)


def naive_run_tool(tool: str, tool_input: dict | None = None) -> str:
    tool = str(tool or "").strip()
    if not tool:
        raise ValueError("tool id required")
    if not _naive_tool_allowed(tool):
        return (f"refused: '{tool}' is not a read-only data/web tool. chat-lite only runs naïve tools "
                "starting with web., search., data. or social_data., and never ones that send, post, buy or change things.")
    if tool_input is None:
        tool_input = {}
    if isinstance(tool_input, str):
        try:
            tool_input = json.loads(tool_input) if tool_input.strip() else {}
        except Exception:
            raise ValueError("input must be a JSON object")
    if not isinstance(tool_input, dict):
        raise ValueError("input must be a JSON object")
    data, err = _naive_request("POST", "/v1/tools/runs", json={"tool": tool, "input": tool_input})
    if err:
        return err
    return _clip(json.dumps(data, ensure_ascii=False), NAIVE_MAX_RESULT_CHARS)


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_web",
            "description": "Search the web. Returns titles and URLs from DuckDuckGo, with Wikipedia as backup.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "max_results": {"type": "integer", "description": "Number of results, default 5"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_page",
            "description": "Download a web page and return its visible text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "http or https URL to fetch"},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file from the private work folder.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Path relative to the work folder"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write a text file inside the private work folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path relative to the work folder"},
                    "content": {"type": "string", "description": "File contents"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files and folders inside the private work folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative folder to list, default is the work root"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": "Run a shell command in the work folder. Output is capped and the command times out.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string", "description": "Shell command to run"}},
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "naive_skill",
            "description": "Read the bundled naïve (usenaive.ai) skill guide: what naïve is, its CLI, API and rules. Use when the user asks about naïve or usenaive.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "naive_search_tools",
            "description": "Find naïve (usenaive.ai) tools by describing the job, e.g. 'x posts by keyword' or 'read a web page'. Returns tool ids and prices. Needs NAIVE_API_KEY.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "The job in words"},
                    "limit": {"type": "integer", "description": "Max tools to return, default 8"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "naive_run_tool",
            "description": "Run one read-only naïve data or web tool by id (from naive_search_tools), e.g. web.read. Costs prepaid naïve credit. Needs NAIVE_API_KEY.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tool": {"type": "string", "description": "Tool id, e.g. web.read"},
                    "input": {"type": "object", "description": "Input object for the tool, e.g. {\"url\": \"https://example.com\"}"},
                },
                "required": ["tool"],
            },
        },
    },
]


def run_tool(name: str, args: dict) -> str:
    try:
        if name == "search_web":
            query = str(args.get("query") or args.get("topic") or "").strip()
            max_results = int(args.get("max_results") or 5)
            results = search_web(query, max_results=max(1, min(max_results, 8)))
            return json.dumps(results, ensure_ascii=False)
        if name == "fetch_page":
            return fetch_page(str(args.get("url") or ""))
        if name == "read_file":
            return read_file(str(args.get("path") or ""))
        if name == "write_file":
            return write_file(str(args.get("path") or ""), args.get("content", ""))
        if name == "list_files":
            return list_files(str(args.get("path") or "."))
        if name == "run_shell":
            return run_shell(str(args.get("command") or ""))
        if name == "naive_skill":
            return naive_skill()
        if name == "naive_search_tools":
            return naive_search_tools(str(args.get("query") or ""), int(args.get("limit") or 8))
        if name == "naive_run_tool":
            return naive_run_tool(str(args.get("tool") or ""), args.get("input"))
        return f"unknown tool: {name}"
    except Exception as exc:
        return f"error: {exc}"


def _tools_rejected(status: int, message: str) -> bool:
    if status == 200:
        return False
    low = (message or "").lower()
    hints = ("tool", "tools", "function calling", "tool_choice", "not supported", "unsupported", "does not support")
    return status in (400, 404, 422) or any(h in low for h in hints)


def _error_message(payload: dict, fallback: str = "model error") -> str:
    err = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(err, dict):
        return str(err.get("message") or fallback)
    if isinstance(err, str) and err.strip():
        return err
    return fallback


def _post_openrouter(key: str, payload: dict):
    return requests.post(
        OPENROUTER_URL,
        headers={"Authorization": "Bearer " + key},
        json=payload,
        timeout=90,
    )


def chat_with_tools(key: str, model: str, messages: list) -> dict:
    """OpenRouter chat loop with tools. Falls back to plain chat if tools are unavailable."""
    override = os.environ.get("TOOL_MODEL", "").strip()
    use_model = override or model
    msgs = list(messages)
    used: list[str] = []
    use_tools = True

    def _plain_payload(m: str) -> dict:
        return {"model": m, "messages": msgs}

    def _tools_payload(m: str) -> dict:
        return {"model": m, "messages": msgs, "tools": TOOL_SCHEMAS, "tool_choice": "auto"}

    rounds = 0
    while rounds <= MAX_TOOL_ROUNDS:
        payload = _tools_payload(use_model) if use_tools else _plain_payload(use_model)
        try:
            resp = _post_openrouter(key, payload)
            data = resp.json()
        except Exception as exc:
            if use_tools:
                use_tools = False
                continue
            if override and use_model != model:
                use_model = model
                use_tools = False
                override = ""
                continue
            return {"error": str(exc)[:200], "status": None}

        if resp.status_code != 200:
            msg = _error_message(data)
            if use_tools and _tools_rejected(resp.status_code, msg):
                use_tools = False
                continue
            if override and use_model != model:
                use_model = model
                use_tools = False
                override = ""
                continue
            return {"error": msg, "status": resp.status_code}

        choices = data.get("choices") or []
        if not choices:
            # OpenRouter can return HTTP 200 with an error body (e.g. upstream 429/5xx)
            code = (data.get("error") or {}).get("code") if isinstance(data.get("error"), dict) else None
            try:
                code = int(code)
            except (TypeError, ValueError):
                code = 502
            return {"error": _error_message(data), "status": code}
        message = choices[0].get("message") or {}
        tool_calls = message.get("tool_calls") or []
        if not tool_calls or not use_tools or rounds >= MAX_TOOL_ROUNDS:
            return {
                "reply": message.get("content") or "",
                "model": data.get("model") or use_model,
                "tools_used": used,
            }

        msgs.append(message)
        for call in tool_calls:
            fn = call.get("function") or {}
            name = fn.get("name") or ""
            raw = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else (raw or {})
                if not isinstance(args, dict):
                    args = {}
            except Exception:
                args = {}
                result = "error: invalid tool arguments"
            else:
                result = run_tool(name, args)
            if name:
                used.append(name)
            msgs.append({
                "role": "tool",
                "tool_call_id": call.get("id") or "",
                "content": result if isinstance(result, str) else json.dumps(result),
            })
        rounds += 1

    return {"reply": "", "model": use_model, "tools_used": used}
