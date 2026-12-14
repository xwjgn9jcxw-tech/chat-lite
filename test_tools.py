"""Local tests for chat-lite tools and the Flask fallback paths. Does not call OpenRouter."""
from __future__ import annotations

import importlib
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

# Tests must never use the real OpenRouter key from this computer.
for _name in list(os.environ):
    if any(s in _name.upper() for s in ("OPENROUTER", "OPENAI", "API_KEY")):
        os.environ.pop(_name, None)

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.environ["WORK_DIR"] = tempfile.mkdtemp(prefix="chat-lite-work-")
os.environ["SHELL_TIMEOUT"] = "2"

import tools  # noqa: E402

tools.WORK_ROOT = os.path.abspath(os.environ["WORK_DIR"])


class FileSandboxTests(unittest.TestCase):
    def test_write_read_list_roundtrip(self):
        msg = tools.write_file("notes/hello.txt", "hi there")
        self.assertIn("hello.txt", msg)
        self.assertEqual(tools.read_file("notes/hello.txt"), "hi there")
        listing = tools.list_files(".")
        self.assertIn("notes/", listing)
        self.assertIn("notes/hello.txt", listing)

    def test_blocks_parent_traversal(self):
        with self.assertRaises(ValueError):
            tools.safe_path("../app.py")
        self.assertTrue(tools.run_tool("read_file", {"path": "../app.py"}).startswith("error:"))
        self.assertTrue(tools.run_tool("write_file", {"path": "../escape.txt", "content": "no"}).startswith("error:"))

    def test_blocks_absolute_path(self):
        with self.assertRaises(ValueError):
            tools.safe_path("/etc/passwd")
        self.assertTrue(tools.run_tool("read_file", {"path": "/etc/passwd"}).startswith("error:"))

    def test_blocks_symlink_escape(self):
        root = Path(tools._ensure_work_root())
        target = ROOT / "app.py"
        link = root / "outside"
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(target)
        with self.assertRaises(ValueError):
            tools.safe_path("outside")


class ShellTests(unittest.TestCase):
    def test_shell_runs_in_work_dir(self):
        Path(tools._ensure_work_root(), "marker.txt").write_text("ok", encoding="utf-8")
        out = tools.run_shell("cat marker.txt")
        self.assertEqual(out.strip(), "ok")

    def test_shell_timeout(self):
        start = time.time()
        out = tools.run_shell("sleep 10")
        elapsed = time.time() - start
        self.assertIn("timed out", out)
        self.assertLess(elapsed, 6)

    def test_shell_output_cap(self):
        tools.MAX_SHELL_OUTPUT = 64
        try:
            out = tools.run_shell("python3 -c 'print(\"x\"*5000)'")
            self.assertIn("truncated", out)
            self.assertLess(len(out), 200)
        finally:
            tools.MAX_SHELL_OUTPUT = 8000

    def test_shell_scrubs_secrets(self):
        os.environ["OPENROUTER_API_KEY"] = "sk-should-not-leak"
        os.environ["APP_PASSWORD"] = "secret-password"
        try:
            out = tools.run_shell("python3 -c 'import os; print(os.environ.get(\"OPENROUTER_API_KEY\",\"\")); print(os.environ.get(\"APP_PASSWORD\",\"\"))'")
            self.assertNotIn("sk-should-not-leak", out)
            self.assertNotIn("secret-password", out)
        finally:
            os.environ.pop("OPENROUTER_API_KEY", None)
            os.environ.pop("APP_PASSWORD", None)


class FetchTests(unittest.TestCase):
    def test_fetch_example_page(self):
        text = tools.fetch_page("https://example.com", timeout=20)
        self.assertIn("Example Domain", text)
        self.assertGreater(len(text), 20)


class LoopFallbackTests(unittest.TestCase):
    def test_plain_reply_when_no_tool_calls(self):
        class Resp:
            status_code = 200

            def json(self):
                return {"model": "fake", "choices": [{"message": {"content": "hello", "tool_calls": []}}]}

        with patch.object(tools, "_post_openrouter", return_value=Resp()):
            result = tools.chat_with_tools("sk-fake", "openrouter/free", [{"role": "user", "content": "hi"}])
        self.assertEqual(result["reply"], "hello")
        self.assertEqual(result["tools_used"], [])

    def test_fallback_when_api_rejects_tools(self):
        class Reject:
            status_code = 400

            def json(self):
                return {"error": {"message": "This model does not support tool calling"}}

        class Plain:
            status_code = 200

            def json(self):
                return {"model": "fake", "choices": [{"message": {"content": "plain fallback"}}]}

        calls = {"n": 0}

        def fake_post(key, payload):
            calls["n"] += 1
            if "tools" in payload:
                return Reject()
            return Plain()

        with patch.object(tools, "_post_openrouter", side_effect=fake_post):
            result = tools.chat_with_tools("sk-fake", "openrouter/free", [{"role": "user", "content": "hi"}])
        self.assertEqual(result["reply"], "plain fallback")
        self.assertGreaterEqual(calls["n"], 2)
        self.assertNotIn("error", result)

    def test_executes_tool_then_final_reply(self):
        class WithTools:
            status_code = 200

            def json(self):
                return {
                    "model": "fake",
                    "choices": [{
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [{
                                "id": "c1",
                                "type": "function",
                                "function": {"name": "write_file", "arguments": '{"path":"a.txt","content":"abc"}'},
                            }],
                        }
                    }],
                }

        class Final:
            status_code = 200

            def json(self):
                return {"model": "fake", "choices": [{"message": {"content": "wrote it"}}]}

        calls = {"n": 0}

        def fake_post(key, payload):
            calls["n"] += 1
            return WithTools() if calls["n"] == 1 else Final()

        with patch.object(tools, "_post_openrouter", side_effect=fake_post):
            result = tools.chat_with_tools("sk-fake", "openrouter/free", [{"role": "user", "content": "write a file"}])
        self.assertEqual(result["reply"], "wrote it")
        self.assertEqual(result["tools_used"], ["write_file"])
        self.assertEqual(tools.read_file("a.txt"), "abc")


class FlaskFallbackTests(unittest.TestCase):
    def test_healthz(self):
        import app as appmod
        importlib.reload(appmod)
        client = appmod.app.test_client()
        self.assertEqual(client.get("/healthz").data, b"ok")

    def test_chat_missing_key(self):
        os.environ.pop("OPENROUTER_API_KEY", None)
        os.environ["APP_PASSWORD"] = "test-pass"
        import app as appmod
        importlib.reload(appmod)
        client = appmod.app.test_client()
        resp = client.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]}, headers={"X-App-Password": "test-pass"})
        self.assertEqual(resp.status_code, 500)
        self.assertIn("OPENROUTER_API_KEY is not set", resp.get_json()["error"])

    def test_chat_unauthorized(self):
        os.environ["APP_PASSWORD"] = "test-pass"
        import app as appmod
        importlib.reload(appmod)
        client = appmod.app.test_client()
        resp = client.post("/api/chat", json={"messages": []})
        self.assertEqual(resp.status_code, 401)

    def test_chat_fallback_with_fake_key(self):
        os.environ["APP_PASSWORD"] = "test-pass"
        os.environ["OPENROUTER_API_KEY"] = "sk-fake-not-real"
        import app as appmod
        importlib.reload(appmod)

        class Resp:
            status_code = 200

            def json(self):
                return {"model": "fake-model", "choices": [{"message": {"content": "ok from fallback"}}]}

        client = appmod.app.test_client()
        with patch.object(tools, "_post_openrouter", return_value=Resp()):
            resp = client.post(
                "/api/chat",
                json={"messages": [{"role": "user", "content": "hi"}]},
                headers={"X-App-Password": "test-pass"},
            )
        os.environ.pop("OPENROUTER_API_KEY", None)
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertEqual(body["reply"], "ok from fallback")
        self.assertEqual(body["tools_used"], [])


class NaiveTests(unittest.TestCase):
    def setUp(self):
        os.environ.pop("NAIVE_API_KEY", None)

    def test_skill_loads(self):
        out = tools.run_tool("naive_skill", {})
        self.assertIn("name: naive", out)
        self.assertIn("NOT configured", out)

    def test_missing_key_reports_not_configured(self):
        self.assertIn("not configured", tools.run_tool("naive_search_tools", {"query": "web search"}))
        self.assertIn("not configured", tools.run_tool("naive_run_tool", {"tool": "web.read", "input": {"url": "https://example.com"}}))

    def test_refuses_non_readonly_tools(self):
        for bad in ("email.send", "email.reply", "video.generate", "workspaces.create", "../x", "web.read/../email"):
            self.assertTrue(tools.run_tool("naive_run_tool", {"tool": bad}).startswith("refused:"), bad)

    def test_search_and_run_with_fake_key(self):
        calls = []

        class Resp:
            status_code = 200
            text = ""

            def json(self):
                return {"data": [{"id": "web.read"}]}

        def fake(method, url, **kw):
            calls.append((method, url, kw.get("headers", {}).get("Authorization")))
            return Resp()

        os.environ["NAIVE_API_KEY"] = "sk_live_fake"
        try:
            with patch.object(tools.requests, "request", side_effect=fake):
                self.assertIn("web.read", tools.run_tool("naive_search_tools", {"query": "read page"}))
                self.assertIn("web.read", tools.run_tool("naive_run_tool", {"tool": "web.read", "input": {"url": "https://example.com"}}))
        finally:
            os.environ.pop("NAIVE_API_KEY", None)
        self.assertEqual([c[0] for c in calls], ["GET", "POST"])
        self.assertTrue(calls[0][1].endswith("/v1/tools"))
        self.assertTrue(calls[1][1].endswith("/v1/tools/runs"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
