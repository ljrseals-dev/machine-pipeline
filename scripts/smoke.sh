#!/usr/bin/env bash
# Usage: MT_TOKEN=... scripts/smoke.sh [base-url]
set -euo pipefail
BASE="${1:-http://127.0.0.1:8787}"; : "${MT_TOKEN:?set MT_TOKEN}"
echo "health:"; curl -fsS "$BASE/health"; echo
echo "run:"; curl -fsS -X POST "$BASE/run" -H "X-Token: $MT_TOKEN" -H 'Content-Type: application/json' \
  -d '{"source":"#include <cstdio>\nint main(){ printf(\"%d\\n\", 40+2); }"}'; echo
echo "policy block:"; curl -fsS -X POST "$BASE/run" -H "X-Token: $MT_TOKEN" -H 'Content-Type: application/json' \
  -d '{"source":"#include <cstdlib>\nint main(){ std::system(\"id\"); }"}'; echo
if [ "${WITH_MODEL:-0}" = 1 ]; then
  echo "think (needs Ollama):"; curl -fsS -X POST "$BASE/think" -H "X-Token: $MT_TOKEN" -H 'Content-Type: application/json' \
    -d '{"step":"exact sum of the first 100 primes"}'; echo
fi
