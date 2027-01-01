#!/usr/bin/env bash
# Build all Machine Thought FTLC providers against the pinned real FTLC compiler API.
# This is a CI integration test; it intentionally fails rather than falling back to g++.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d)"
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT

readonly FTLC_VERSION="0.6.1"
readonly FTLC_SOURCE_SHA256="8dbe6a865f89b101736705abf69d240df5df6acdffe7960e4c81d8030c1a0f00"
readonly FTLC_SOURCE_URL="https://github.com/rysana-os/ftlc/releases/download/0.6.1/ftlc-0.6.1-src.tar.gz"

# Provider source commits are frozen here. Updating any one requires review of its source and license.
fetch_repo() {
  local name="$1" sha="$2" dir="$WORK/$1"
  git init -q "$dir"
  git -C "$dir" remote add origin "https://github.com/ljrseals-dev/$name.git"
  git -C "$dir" fetch --quiet --depth 1 origin "$sha"
  git -C "$dir" checkout --quiet --detach FETCH_HEAD
  printf '%s\n' "$dir"
}

bash "$ROOT/docker/install-ftlc.sh"
export PATH="$HOME/.local/bin:$PATH"
readonly FTLC_BIN="$HOME/.local/bin/ftlc"
export FTLC="$FTLC_BIN"
"$FTLC_BIN" --version | grep -F "$FTLC_VERSION"

curl --fail --location --silent --show-error --retry 3 "$FTLC_SOURCE_URL" -o "$WORK/ftlc-src.tar.gz"
printf '%s  %s\n' "$FTLC_SOURCE_SHA256" "$WORK/ftlc-src.tar.gz" | sha256sum --check --status
mkdir "$WORK/ftlc"
tar -xzf "$WORK/ftlc-src.tar.gz" --strip-components=1 -C "$WORK/ftlc"
readonly FTL_SRC="$WORK/ftlc"

FSM="$(fetch_repo ftlc-dotnet 610591491d4ec5fe0b3ce36f878c07145eecf6b5)"
SAT="$(fetch_repo Sat-Proof 7ec6b493d910e4320c0fe4437ee00bb837df2774)"
COST="$(fetch_repo cost 8bd6be57ef482561d8df22926ece4724aa95e3cd)"
CSV="$(fetch_repo cvs-data d9b2ae54edc39ceb572adbbc2f64f9f0cdbfa649)"
PHYS="$(fetch_repo Phys-cache 114dd2f3e50d2c64ba9f2e42c8e8f79e23e318d2)"

mkdir -p "$FTL_SRC/plugins/machine_thought"
cp "$FSM/plugins/fsm/fsm.cpp" "$FTL_SRC/plugins/machine_thought/fsm.cpp"
cp "$SAT/plugins/sat/sat.cpp" "$FTL_SRC/plugins/machine_thought/sat.cpp"
cp "$COST/plugins/costzoo/costzoo.cpp" "$FTL_SRC/plugins/machine_thought/costzoo.cpp"
cp "$CSV/plugins/csvdata/csvdata.cpp" "$FTL_SRC/plugins/machine_thought/csvdata.cpp"
cp "$PHYS/plugins/physcache/pcache.cpp" "$FTL_SRC/plugins/machine_thought/physcache.cpp"

cat > "$FTL_SRC/plugins/ftlc_plugins.inc" <<'EOF'
#include "machine_thought/fsm.cpp"
#include "machine_thought/sat.cpp"
#include "machine_thought/costzoo.cpp"
#include "machine_thought/csvdata.cpp"
#include "machine_thought/physcache.cpp"
EOF

# Compile the actual FTLC 0.6.1 compiler with all five providers. No stub plugin.h is used.
(cd "$FTL_SRC" && sh plugins/build.sh)
readonly PLUGIN_FTLC="$FTL_SRC/ftlc-plugins"
test -x "$PLUGIN_FTLC"
"$PLUGIN_FTLC" --plugins

# Compile and execute representative examples through the real plugin-enabled compiler.
(cd "$FSM/examples" && "$PLUGIN_FTLC" agent_loop.cpp -o "$WORK/fsm-example" && "$WORK/fsm-example")
(cd "$SAT" && "$PLUGIN_FTLC" examples/use_policy.cpp -o "$WORK/sat-example" && "$WORK/sat-example" > "$WORK/proof.json")
grep -q '"statements"' "$WORK/proof.json"
(cd "$COST" && "$PLUGIN_FTLC" examples/report.cpp -o "$WORK/cost-example" && "$WORK/cost-example" > "$WORK/cost-report.txt")
grep -q 'std::sort' "$WORK/cost-report.txt"
(cd "$CSV" && "$PLUGIN_FTLC" examples/sma.cpp -o "$WORK/csv-example" && "$WORK/csv-example")

# Exercise the Python cache wrapper with the real plugin-enabled compiler.
(cd "$PHYS" && FTLC="$PLUGIN_FTLC" python3 tools/physcache.py --cache-dir "$WORK/physcache" --verbose -- examples/physics.cpp -o "$WORK/physcache-example")
"$WORK/physcache-example"

echo "PASS: FTLC ${FTLC_VERSION} built and executed FSM, SAT, cost, CSV and Phys-cache provider examples."
