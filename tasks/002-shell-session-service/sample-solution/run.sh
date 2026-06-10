#!/usr/bin/env bash
# Solution wrapper template (Linux/macOS).
#
# The runner invokes this with:  run.sh --sessions <sessions.json> --output-dir <dir>
# Your job: start YOUR service, then hand off to the provided grading client.
# In most cases you only need to change the ONE line marked "START YOUR SERVICE".
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

# --- parse the flags the runner injects ---
SESSIONS=""; OUTDIR=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sessions)   SESSIONS="$2"; shift 2;;
    --output-dir) OUTDIR="$2";   shift 2;;
    *)            shift;;
  esac
done

# --- locate the provided grading client (do not modify it) ---
#     <sessions.json> lives at <task>/inputs/<case>/sessions.json
CASE_DIR="$(cd "$(dirname "$SESSIONS")" && pwd)"
TASK_ROOT="$(cd "$CASE_DIR/../.." && pwd)"
DRIVER="$TASK_ROOT/driver/driver.py"

# --- pick a free port and expose it to your service via APP_PORT ---
PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()' 2>/dev/null || echo 3001)"
export APP_PORT="$PORT"

# === START YOUR SERVICE (replace this line with however you launch yours) ========
bash "$HERE/server-stub.sh" &
# =================================================================================
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null; wait "$SERVER_PID" 2>/dev/null' EXIT

# --- wait briefly until the service accepts connections (the client also retries) ---
python3 - "$PORT" <<'PY' || true
import socket, sys, time
port = int(sys.argv[1]); deadline = time.time() + 10
while time.time() < deadline:
    s = socket.socket(); s.settimeout(0.3)
    ok = s.connect_ex(("127.0.0.1", port)) == 0
    s.close()
    if ok:
        break
    time.sleep(0.1)
PY

# --- hand off to the provided grading client ---
python3 "$DRIVER" --sessions "$SESSIONS" --output-dir "$OUTDIR" --port "$PORT"
