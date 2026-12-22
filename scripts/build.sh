#!/usr/bin/env bash
# Build the MCPB bundle for Claude Desktop one-click install.
# Usage: ./scripts/build.sh
#
# The bundle uses the MCPB "uv" server type: Claude Desktop installs the
# dependencies from pyproject.toml + uv.lock on the user's machine, so nothing
# platform-specific is built here.
set -euo pipefail

cd "$(dirname "$0")/.."

if ! command -v mcpb >/dev/null 2>&1; then
  echo "ERROR: 'mcpb' CLI not found. Install with:" >&2
  echo "  npm install -g @anthropic-ai/mcpb" >&2
  exit 1
fi

echo "==> Cleaning previous build artifacts"
rm -rf lib/ dist/
mkdir -p dist

if [[ ! -f uv.lock ]]; then
  echo "ERROR: uv.lock missing: run 'uv lock' and commit it." >&2
  exit 1
fi

echo "==> Packing MCPB"
mcpb pack . dist/fattureincloud.mcpb

echo
echo "==> Bundle ready"
ls -lh dist/fattureincloud.mcpb
