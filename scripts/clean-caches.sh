#!/usr/bin/env bash
# Remove suspicious cache artifacts from inputs/ directories.
# Runner does this between cases too; this is a manual cleanup hook.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

find "$REPO_ROOT/tasks" -type f \
    \( -name '*.cache' -o -name '*.dxf2png-cache-v2' \) -print -delete 2>/dev/null || true
find "$REPO_ROOT/tasks" -type d -name '__pycache__' -print -exec rm -rf {} + 2>/dev/null || true
echo "[clean-caches] done."
