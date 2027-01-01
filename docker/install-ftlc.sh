#!/usr/bin/env bash
# Install a pinned, checksum-verified FTLC release as the unprivileged image user.
# Do not execute the floating https://ftlc.sh installer in a release build.
set -euo pipefail

readonly FTLC_VERSION="0.6.1"
readonly BASE_URL="https://github.com/rysana-os/ftlc/releases/download/${FTLC_VERSION}"

case "$(uname -m)" in
  x86_64)
    readonly ASSET="ftlc-x64-linux"
    readonly SHA256="f56505e5a38926543695e3bebd81381c1316384a6386f5229e3ba3570633ccee"
    ;;
  aarch64|arm64)
    readonly ASSET="ftlc-a64-linux"
    readonly SHA256="438dd4d96176ebb74bc7c5f2123ece3ee036b03ae09269c7b4734ee6498ac964"
    ;;
  *)
    echo "ERROR: FTLC ${FTLC_VERSION} has no pinned Linux asset for $(uname -m)" >&2
    exit 1
    ;;
esac

readonly DEST="$HOME/.local/bin"
readonly TMP="$(mktemp)"
cleanup() { rm -f "$TMP"; }
trap cleanup EXIT
mkdir -p "$DEST"

curl --fail --location --silent --show-error --retry 3 \
  "${BASE_URL}/${ASSET}" -o "$TMP"
printf '%s  %s\n' "$SHA256" "$TMP" | sha256sum --check --status || {
  echo "ERROR: FTLC ${FTLC_VERSION} SHA-256 verification failed for ${ASSET}" >&2
  exit 1
}
install -m 0755 "$TMP" "$DEST/ftlc"

VERSION_OUTPUT="$("$DEST/ftlc" --version 2>&1)" || {
  echo "ERROR: pinned FTLC binary did not pass --version" >&2
  exit 1
}
case "$VERSION_OUTPUT" in
  *"$FTLC_VERSION"*) ;;
  *) echo "ERROR: expected FTLC ${FTLC_VERSION}; got: $VERSION_OUTPUT" >&2; exit 1 ;;
esac

echo "FTLC ${FTLC_VERSION} installed and SHA-256 verified: ${ASSET}"
echo "$DEST/ftlc" > "$HOME/.ftlc-path"
