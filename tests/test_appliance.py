#!/usr/bin/env python3
"""End-to-end tests of the appliance servers (no Docker needed). Run: python3 -m unittest discover tests -v"""
import json, os, sys, threading, time, unittest, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import appliance  # noqa: E402
import machine_thought_ftlc as mt  # noqa: E402

TOKEN = "t0ken-for-tests"
ADD = '#include <cstdio>\nint main(){ printf("%d\\n", 40 + 2); }\n'


def serve(srv):
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}"


def call(base, path, payload=None, token=TOKEN, raw=None):
    data = raw if raw is not None else (json.dumps(payload).encode() if payload is not None else None)
    h = {"Content-Type": "application/json"}
    if token is not None:
        h["X-Token"] = token
    req = urllib.request.Request(base + path, data=data, headers=h, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


class FakeOllama(BaseHTTPRequestHandler):
    replies = []
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        text = FakeOllama.replies.pop(0) if FakeOllama.replies else "no code"
        data = json.dumps({"message": {"content": text}}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def log_message(self, *a): pass


class FakeOpenAI(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        data = json.dumps({"choices": [{"message": {"content": "```cpp\n" + ADD + "```"}}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def log_message(self, *a): pass


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        shim = ROOT / "tests" / "ftlc_shim.py"
        shim.chmod(0o755)  # GitHub contents API stores new text files as 100644; subprocess needs an executable shim.
        os.environ["FTLC"] = os.environ.get("MT_TEST_FTLC") or str(ROOT / "tests" / "ftlc_shim.py")
        os.environ["MACHINE_THOUGHT_CACHE"] = tempfile.mkdtemp()
        mt._version_of.cache_clear()
        cls.runner = serve(appliance.make_server(appliance.Config(role="runner", token=TOKEN), "127.0.0.1", 0))
        cfg = appliance.Config(role="gateway", token=TOKEN, runner_url=cls.runner)
        cls.gateway = serve(appliance.make_server(cfg, "127.0.0.1", 0))
        ollama = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        os.environ["OLLAMA_HOST"] = serve(ollama)
        os.environ["OPENAI_BASE_URL"] = serve(ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenAI)) + "/v1"

    # ---- runner
    def test_health_needs_no_token(self):
        c, b = call(self.runner, "/health", token=None)
        self.assertEqual(c, 200); self.assertTrue(b["ok"]); self.assertEqual(b["role"], "runner")

    def test_run_ok_and_exe_hidden(self):
        c, b = call(self.runner, "/run", {"source": ADD})
        self.assertEqual((c, b["ok"], b["stdout"]), (200, True, "42")); self.assertNotIn("exe", b)

    def test_auth(self):
        self.assertEqual(call(self.runner, "/run", {"source": ADD}, token=None)[0], 401)
        self.assertEqual(call(self.runner, "/run", {"source": ADD}, token="wrong")[0], 401)

    def test_policy_cannot_be_disabled(self):
        src = '#include <cstdlib>\nint main(){ std::system("id"); }'
        c, b = call(self.runner, "/run", {"source": src, "check_policy": False})
        self.assertEqual((c, b["stage"], b["ok"]), (200, "policy", False))

    def test_bad_requests(self):
        self.assertEqual(call(self.runner, "/run", raw=b"{nope")[0], 400)
        self.assertEqual(call(self.runner, "/run", [1, 2])[0], 400)
        self.assertEqual(call(self.runner, "/run", {"source": ""})[0], 400)
        self.assertEqual(call(self.runner, "/run", {"source": ADD, "args": "x"})[0], 400)
        self.assertEqual(call(self.runner, "/run", {"source": ADD, "timeout": "9"})[0], 400)
        self.assertEqual(call(self.runner, "/run", raw=b"x" * (appliance.MAX_BODY + 1))[0], 413)
        self.assertEqual(call(self.runner, "/nope", {"a": 1})[0], 404)
        self.assertEqual(call(self.runner, "/think", {"step": "x"})[0], 404)  # runner has no /think

    def test_timeout_is_clamped_and_enforced(self):
        t = time.time()
        c, b = call(self.runner, "/run", {"source": "int main(){ for(;;){} }", "timeout": 0.5})
        self.assertFalse(b["ok"]); self.assertLess(time.time() - t, 8)

    def test_busy_returns_429(self):
        srv = appliance.make_server(appliance.Config(role="runner", token=TOKEN, max_parallel=1), "127.0.0.1", 0)
        base = serve(srv)
        slow = {"source": "int main(){ for(;;){} }", "timeout": 2}
        th = threading.Thread(target=call, args=(base, "/run", slow)); th.start()
        time.sleep(0.8)
        c, b = call(base, "/run", {"source": ADD})
        th.join(); self.assertEqual(c, 429)

    # ---- gateway
    def test_gateway_health_sees_runner(self):
        c, b = call(self.gateway, "/health", token=None)
        self.assertEqual((c, b["role"], b["runner"]), (200, "gateway", True))

    def test_gateway_forwards_run(self):
        c, b = call(self.gateway, "/run", {"source": ADD})
        self.assertEqual((c, b["stdout"]), (200, "42"))

    def test_gateway_think_with_retry(self):
        FakeOllama.replies = ["```cpp\nint main(){ oops }\n```", "```cpp\n" + ADD + "```"]
        c, b = call(self.gateway, "/think", {"step": "add", "model": "fake:1"})
        self.assertEqual(c, 200); self.assertTrue(b["ok"], b)
        self.assertEqual((b["stdout"], b["attempts"], b["demo"]), ("42", 2, False)); self.assertNotIn("exe", b)

    def test_gateway_think_openai_backend(self):
        c, b = call(self.gateway, "/think", {"step": "add", "backend": "openai", "model": "my-model"})
        self.assertEqual(c, 200); self.assertTrue(b["ok"], b); self.assertEqual(b["stdout"], "42")

    def test_gateway_rejects_unknown_backend_and_url_fields(self):
        self.assertEqual(call(self.gateway, "/think", {"step": "x", "backend": "evil"})[0], 400)
        # a client-supplied base_url is simply ignored (URLs come from the environment only)
        FakeOllama.replies = ["```cpp\n" + ADD + "```"]
        c, b = call(self.gateway, "/think", {"step": "add", "base_url": "http://169.254.169.254/"})
        self.assertTrue(b["ok"], b)

    def test_gateway_think_validation(self):
        self.assertEqual(call(self.gateway, "/think", {"step": ""})[0], 400)
        self.assertEqual(call(self.gateway, "/think", {"step": "x", "model": "bad name; rm"})[0], 400)
        self.assertEqual(call(self.gateway, "/think", {"step": "x", "retries": 99})[0], 400)
        self.assertEqual(call(self.gateway, "/think", {"step": "x"}, token=None)[0], 401)

    def test_gateway_survives_dead_runner(self):
        cfg = appliance.Config(role="gateway", token=TOKEN, runner_url="http://127.0.0.1:9")
        base = serve(appliance.make_server(cfg, "127.0.0.1", 0))
        c, b = call(base, "/run", {"source": ADD})
        self.assertEqual((c, b["ok"], b["stage"]), (200, False, "runner"))
        self.assertFalse(call(base, "/health", token=None)[1]["runner"])

    def test_standalone_think(self):
        base = serve(appliance.make_server(appliance.Config(role="standalone", token=TOKEN), "127.0.0.1", 0))
        FakeOllama.replies = ["```cpp\n" + ADD + "```"]
        c, b = call(base, "/think", {"step": "add"})
        self.assertTrue(b["ok"], b)

    def test_refuses_to_start_without_token(self):
        os.environ.pop("MT_TOKEN", None); os.environ.pop("MT_ALLOW_NO_TOKEN", None)
        os.environ["ROLE"] = "runner"
        self.assertEqual(appliance.main(), 2)


if __name__ == "__main__":
    unittest.main()
