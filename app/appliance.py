#!/usr/bin/env python3
"""Machine Thought appliance server (stdlib only).

ROLE=runner      compiles + runs kernels (POST /run). Needs no network. Deploy on an internal network.
ROLE=gateway     public face: POST /think (talks to Ollama, sends kernels to the runner), POST /run (forwarded).
ROLE=standalone  both in one process (development only: kernels then run next to the network).

Endpoints (JSON in/out, header X-Token required unless MT_ALLOW_NO_TOKEN=1):
    GET  /health
    POST /run    {"source": "...", "args": [], "optimize": true, "timeout": 5}
    POST /think  {"step": "...", "previous": "...", "backend": "ollama|openai", "model": "...", "retries": 2}
"""
from __future__ import annotations

import hmac
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import machine_thought_ftlc as mt

MAX_BODY = 256 * 1024
MODEL_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,100}$")


@dataclass
class Config:
    role: str = "standalone"
    token: str = ""
    runner_url: str = "http://runner:8788"
    max_parallel: int = 2
    default_model: str = ""
    backend: str = "ollama"
    verbose: bool = False

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            role=os.environ.get("ROLE", "gateway"),
            token=os.environ.get("MT_TOKEN", ""),
            runner_url=os.environ.get("RUNNER_URL", "http://runner:8788"),
            max_parallel=int(os.environ.get("MT_MAX_PARALLEL", "2")),
            default_model=os.environ.get("MT_MODEL", ""),
            backend=os.environ.get("MT_BACKEND", "ollama"),
            verbose=os.environ.get("MT_VERBOSE") == "1",
        )


def _public(result: dict) -> dict:
    result = dict(result)
    result.pop("exe", None)  # internal paths are not the client's business
    return result


def _post_json(url: str, payload: dict, token: str, timeout: float) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "X-Token": token})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def make_remote_runner(cfg: Config):
    def remote_run(source: str, **kw) -> dict:
        try:
            return _post_json(cfg.runner_url.rstrip("/") + "/run", {"source": source, **kw}, cfg.token, 30)
        except urllib.error.HTTPError as e:
            try:
                return mt._res(False, "runner", error=f"runner said {e.code}: {json.load(e).get('error')}")
            except Exception:
                return mt._res(False, "runner", error=f"runner said HTTP {e.code}")
        except Exception as e:
            return mt._res(False, "runner", error=f"runner unreachable: {type(e).__name__}: {e}")
    return remote_run


def make_server(cfg: Config, host: str, port: int) -> ThreadingHTTPServer:
    slots = threading.BoundedSemaphore(max(cfg.max_parallel, 1))
    remote = make_remote_runner(cfg) if cfg.role == "gateway" else None

    class Handler(BaseHTTPRequestHandler):
        server_version = "MachineThoughtAppliance"
        timeout = 15  # slow clients cannot hold a thread forever

        def log_message(self, fmt, *args):
            if cfg.verbose:
                sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

        def _send(self, code: int, obj: dict) -> None:
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _authed(self) -> bool:
            if not cfg.token:
                return True  # only possible with MT_ALLOW_NO_TOKEN=1 (checked at startup)
            given = self.headers.get("X-Token", "")
            return hmac.compare_digest(given.encode(), cfg.token.encode())

        def _body(self):
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, {"error": "bad Content-Length"}); return None
            if n <= 0:
                self._send(400, {"error": "empty body"}); return None
            if n > MAX_BODY:
                self._send(413, {"error": f"body larger than {MAX_BODY} bytes"}); return None
            try:
                obj = json.loads(self.rfile.read(n))
            except ValueError:
                self._send(400, {"error": "invalid JSON"}); return None
            if not isinstance(obj, dict):
                self._send(400, {"error": "JSON object expected"}); return None
            return obj

        # ---- routes
        def do_GET(self):
            if self.path != "/health":
                return self._send(404, {"error": "not found"})
            info = {"ok": True, "role": cfg.role, "version": mt.__version__}
            if cfg.role in ("runner", "standalone"):
                info["ftlc"] = mt._version_of(mt._ftlc())
            if cfg.role == "gateway":
                try:
                    with urllib.request.urlopen(cfg.runner_url.rstrip("/") + "/health", timeout=2) as r:
                        info["runner"] = bool(json.load(r).get("ok"))
                except Exception:
                    info["runner"] = False
            self._send(200, info)

        def do_POST(self):
            if self.path not in ("/run", "/think"):
                return self._send(404, {"error": "not found"})
            if not self._authed():
                return self._send(401, {"error": "missing or wrong X-Token"})
            body = self._body()
            if body is None:
                return
            if self.path == "/run":
                return self._run(body)
            if cfg.role == "runner":
                return self._send(404, {"error": "not found"})
            return self._think(body)

        def _run_args(self, body):
            src = body.get("source")
            if not isinstance(src, str) or not src.strip():
                self._send(400, {"error": "'source' must be a non-empty string"}); return None
            if len(src) > mt.MAX_SOURCE_BYTES:
                self._send(413, {"error": "source too large"}); return None
            args = body.get("args", [])
            if (not isinstance(args, list) or len(args) > 8
                    or not all(isinstance(a, str) and len(a) <= 200 for a in args)):
                self._send(400, {"error": "'args' must be up to 8 short strings"}); return None
            optimize = body.get("optimize", True)
            timeout = body.get("timeout", mt.RUN_TIMEOUT)
            if not isinstance(optimize, bool) or isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
                self._send(400, {"error": "'optimize' must be boolean, 'timeout' a number"}); return None
            return src, args, optimize, min(max(float(timeout), 0.5), 10.0)

        def _run(self, body):
            parsed = self._run_args(body)
            if parsed is None:
                return
            src, args, optimize, timeout = parsed
            if cfg.role == "gateway":
                r = remote(src, args=args, optimize=optimize, timeout=timeout)
                return self._send(200, _public(r))
            if not slots.acquire(blocking=False):
                return self._send(429, {"error": "runner busy, retry shortly"})
            try:  # policy check is always on; clients cannot switch it off
                r = mt.compile_and_run(src, args, optimize=optimize, timeout=timeout, check_policy=True)
            finally:
                slots.release()
            self._send(200, _public(r))

        def _think(self, body):
            step = body.get("step")
            prev = body.get("previous")
            model = body.get("model", cfg.default_model) or None
            backend = body.get("backend", cfg.backend)
            retries = body.get("retries", 2)
            if not isinstance(step, str) or not step.strip() or len(step) > 2000:
                return self._send(400, {"error": "'step' must be a string of 1-2000 chars"})
            if prev is not None and (not isinstance(prev, str) or len(prev) > 4000):
                return self._send(400, {"error": "'previous' must be a string up to 4000 chars"})
            if backend not in mt.BACKENDS:
                return self._send(400, {"error": f"backend must be one of {list(mt.BACKENDS)}"})
            if model is not None and (not isinstance(model, str) or not MODEL_RE.match(model)):
                return self._send(400, {"error": "invalid model name"})
            if isinstance(retries, bool) or not isinstance(retries, int) or not 0 <= retries <= 3:
                return self._send(400, {"error": "'retries' must be an integer 0-3"})
            runner = remote
            if cfg.role == "standalone":
                def runner(source, **kw):
                    if not slots.acquire(blocking=False):
                        return mt._res(False, "runner", error="busy")
                    try:
                        return mt.compile_and_run(source, **kw)
                    finally:
                        slots.release()
            r = mt.think(step, prev, generate=mt.make_generator(backend, model), retries=retries, runner=runner)
            self._send(200, _public(r))

    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    return srv


def main() -> int:
    cfg = Config.from_env()
    if cfg.role not in ("runner", "gateway", "standalone"):
        print(f"ROLE must be runner, gateway or standalone (got {cfg.role!r})", file=sys.stderr)
        return 2
    if not cfg.token and os.environ.get("MT_ALLOW_NO_TOKEN") != "1":
        print("MT_TOKEN is not set. Set it, or set MT_ALLOW_NO_TOKEN=1 for local experiments.", file=sys.stderr)
        return 2
    if cfg.backend not in mt.BACKENDS:
        print(f"MT_BACKEND must be one of {list(mt.BACKENDS)}", file=sys.stderr)
        return 2
    port = int(os.environ.get("PORT", "8788" if cfg.role == "runner" else "8787"))
    srv = make_server(cfg, os.environ.get("BIND", "0.0.0.0"), port)
    print(f"machine-thought appliance: role={cfg.role} port={port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
