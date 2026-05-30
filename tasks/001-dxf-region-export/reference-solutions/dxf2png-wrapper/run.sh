#!/usr/bin/env bash
# Shim: activate the dxf2png venv and exec the CLI with whatever args runner injected.
set -euo pipefail

DXF2PNG_VENV="${DXF2PNG_VENV:-/home/z00841170/dev/dxf2png/.venv}"
if [[ ! -f "${DXF2PNG_VENV}/bin/activate" ]]; then
  echo "error: dxf2png venv not found at ${DXF2PNG_VENV}/bin/activate" >&2
  echo "       set DXF2PNG_VENV env var to override, or install dxf2png:" >&2
  echo "         cd /home/z00841170/dev/dxf2png && python3 -m venv .venv && source .venv/bin/activate && pip install -e ." >&2
  exit 2
fi

# shellcheck disable=SC1091
source "${DXF2PNG_VENV}/bin/activate"
exec dxf2png "$@"
