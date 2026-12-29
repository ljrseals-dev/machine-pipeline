#!/usr/bin/env bash
# Build-time: install FTLC with the official installer (as the unprivileged user) and record
# where the binary is. The Dockerfile then links it and runs a compile smoke test; any failure fails the build.
set -euo pipefail
curl -fsSL https://ftlc.sh -o /tmp/ftlc-install.sh
bash /tmp/ftlc-install.sh
rm -f /tmp/ftlc-install.sh

FT="$(command -v ftlc || true)"
if [ -z "$FT" ]; then
  for d in "$HOME/.ftlc/bin" "$HOME/.local/bin" "$HOME/bin"; do
    [ -x "$d/ftlc" ] && { FT="$d/ftlc"; break; }
  done
fi
if [ -z "$FT" ]; then
  FT="$(find "$HOME" -type f -name ftlc -perm -u+x 2>/dev/null | head -n1 || true)"
fi
[ -n "$FT" ] || { echo "ERROR: installed FTLC but could not find the ftlc binary under $HOME" >&2; exit 1; }
echo "FTLC found at: $FT"
echo "$FT" > "$HOME/.ftlc-path"   # the Dockerfile symlinks it into /usr/local/bin as root
