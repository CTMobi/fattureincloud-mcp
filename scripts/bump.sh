#!/usr/bin/env bash
# Bump the version for a release PR: ./scripts/bump.sh patch|minor|major
#
# The new version is computed from the version on the tip of main-ctmobi (not
# from the current branch), so running it twice gives the same result. It
# writes every version point, turns "## Unreleased" in CHANGELOG.md into
# "## vX.Y.Z" (or adds that heading) and refreshes uv.lock.
set -euo pipefail

cd "$(dirname "$0")/.."

case "${1:-}" in
  patch|minor|major) level=$1 ;;
  *) echo "usage: $0 patch|minor|major" >&2; exit 2 ;;
esac

git fetch --quiet origin main-ctmobi
version=$(python3 scripts/release_tools.py bump "$level" --base-ref origin/main-ctmobi)
uv lock --quiet
echo "version: $version (fill the '## v$version' section of CHANGELOG.md)"
