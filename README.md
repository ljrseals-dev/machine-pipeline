# Machine Thought Appliance

A turnkey, locked-down container pair that lets a local LLM (Ollama) write small C++ "thought kernels",
compiles them with [FTLC](https://github.com/rysana-os/ftlc), runs them, and returns JSON. Companion to `machine-thought-ftlc`.

```
you ──HTTP──► gateway ──► Ollama (on your host)
(127.0.0.1)      │
                 └──► runner  (internal network: no internet, no host access)
                        └─ policy check → ftlc → run with limits → JSON
```

## Quick start
```bash
cp .env.example .env                       # set MT_TOKEN (any long random string)
docker compose up --build -d               # first build installs FTLC and runs a compile smoke test
export MT_TOKEN=...                        # same value
scripts/smoke.sh                           # health + run + policy block
WITH_MODEL=1 scripts/smoke.sh              # also asks Ollama (ollama serve must be running)
```
API (header `X-Token` required except `/health`):
```bash
curl -s localhost:8787/run   -H "X-Token: $MT_TOKEN" -H 'Content-Type: application/json' \
  -d '{"source":"#include <cstdio>\nint main(){ printf(\"%d\\n\", 40+2); }"}'
curl -s localhost:8787/think -H "X-Token: $MT_TOKEN" -H 'Content-Type: application/json' \
  -d '{"step":"exact sum of the first 100 primes","model":"qwen2.5-coder:7b"}'
```
`/think` returns `ok, stdout, stderr, exit, error, stage, source, attempts, diagnostics`. On compile/run errors the model gets the error back and retries (`retries` 0-3, default 2).

## Hardening in the compose file
| Control | Effect |
|---|---|
| runner only on an `internal` network | kernels cannot reach the internet or your host |
| only gateway publishes a port, bound to `127.0.0.1` | not reachable from your LAN |
| shared `X-Token`, constant-time compare; server refuses to start without one | no anonymous code execution |
| non-root user (uid 10001), `read_only` rootfs, tmpfs scratch, `cap_drop: ALL`, `no-new-privileges`, pids/memory/CPU limits | contains a misbehaving kernel |
| policy screen always on server-side (clients cannot disable it), CPU/file/memory rlimits, timeout, output cap | stops honest mistakes and runaway loops |
| request size, arg and model-name validation, `429` when the runner is busy | basic abuse limits |

## What this is not
- Not a VM-grade boundary. A container shares the host kernel; a determined attacker with a kernel exploit could escape. For hostile input add gVisor/Kata/a VM.
- The policy screen is textual and evadable; the container is the real barrier.
- The gateway can reach Ollama (and the internet); the runner cannot.

## Verification status (be aware)
- Tested here: the server code, auth, validation, retries, runner/gateway split and the policy/limits, via `python3 -m unittest discover tests -v` (16 tests, using a g++ stand-in for ftlc and fake Ollama / OpenAI-style servers).
- **Not tested here: the Docker build and compose run** (no Docker in the authoring environment). The Dockerfile installs FTLC with its official installer and fails the build if the binary can't be found or a smoke compile fails. FTLC's README lists arm64 Linux as supported, so compose uses your native architecture. The docs I found don't say where the Linux installer puts the binary. If `docker compose build` fails, the error message from `install-ftlc.sh` will say which step.
- Check after first start: `docker compose exec runner ftlc --version`.

## Model backends
`ollama` (default) or `openai` (any OpenAI-compatible local server: LM Studio, llama.cpp `llama-server`, `mlx_lm.server`, vLLM). Set `MT_BACKEND` in `.env`, or per request: `{"step":"...","backend":"openai","model":"<name>"}`. Server addresses come only from the environment, so clients cannot make the gateway call arbitrary URLs.

## Env vars
`MT_TOKEN` (required), `MT_BACKEND`, `OLLAMA_HOST` (default `http://host.docker.internal:11434`), `OPENAI_BASE_URL` (default `http://host.docker.internal:1234/v1`), `OPENAI_API_KEY`, `MT_MODEL`, `MT_MAX_PARALLEL` (runner, default 2), `MT_VERBOSE=1`.
Local dev without Docker: `ROLE=standalone MT_TOKEN=x FTLC=/path/to/ftlc python3 app/appliance.py` (kernels then run beside the network; not for production).
