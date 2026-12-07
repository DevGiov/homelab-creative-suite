#!/usr/bin/env bash
# Install the pinned SculptForge .deb and link its binaries into the suite bin dir.
# Idempotent: the download is skipped when this version is already installed, unless --force / -f.
# The symlinks are always refreshed. Run as root on the workstation.
#   deploy/install-sculptforge.sh [--force]
set -euo pipefail

SCULPTFORGE_VERSION="0.16.0"
SCULPTFORGE_SHA256="a964cb101c90b74186a856ce1dce7d0cd83ea52aec360176701e2f6f3c7d8ac2"
BIN_DIR="${CREATIVE_BIN_DIR:-/opt/creative-suite/bin}"
URL="https://github.com/islandmed/SculptForge/releases/download/v${SCULPTFORGE_VERSION}/sculptforge_${SCULPTFORGE_VERSION}_amd64.deb"

force=0
if [[ $# -gt 0 ]]; then
    case "$1" in
        --force|-f) force=1 ;;
        *) echo "install-sculptforge: unknown argument: $1" >&2; exit 64 ;;
    esac
    if [[ $# -gt 1 ]]; then
        echo "install-sculptforge: unexpected argument: $2" >&2
        exit 64
    fi
fi

installed="$(dpkg-query -W -f='${Version}' sculptforge 2>/dev/null || true)"
if [[ "$force" -eq 0 && "$installed" == "$SCULPTFORGE_VERSION" ]]; then
    echo "install-sculptforge: sculptforge ${SCULPTFORGE_VERSION} is already installed"
else
    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' EXIT
    curl -fsSL --retry 3 -o "$tmp/sculptforge.deb" "$URL"
    echo "$SCULPTFORGE_SHA256  $tmp/sculptforge.deb" | sha256sum -c
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q "$tmp/sculptforge.deb"
fi

mkdir -p "$BIN_DIR"
ln -sf /usr/bin/sculptforge "$BIN_DIR/sculptforge"
ln -sf /usr/bin/sculptforge-cli "$BIN_DIR/sculptforge-cli"
