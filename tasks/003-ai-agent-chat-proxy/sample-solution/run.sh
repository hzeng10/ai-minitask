#!/usr/bin/env bash
# Solution wrapper template (Linux/macOS).
#
# The runner invokes this with:  run.sh --conversations <conversations.json> --output-dir <dir>
# Your job: start YOUR chat-proxy service, then hand off to the provided grading client.
# In most cases you only need to change the ONE line marked "START YOUR SERVICE".
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

# --- parse the flags the runner injects ---
CONVERSATIONS=""; OUTDIR=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --conversations) CONVERSATIONS="$2"; shift 2;;
    --output-dir)    OUTDIR="$2";        shift 2;;
    *)               shift;;
  esac
done

# --- locate the provided grading client + mock upstream agents (do not modify them) ---
#     <conversations.json> lives at <task>/inputs/<case>/conversations.json
CASE_DIR="$(cd "$(dirname "$CONVERSATIONS")" && pwd)"
TASK_ROOT="$(cd "$CASE_DIR/../.." && pwd)"
DRIVER="$TASK_ROOT/driver/driver.py"

# --- pick a free port and expose the run env to your service ---
PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()' 2>/dev/null || echo 3001)"
export APP_PORT="$PORT"
# Your service spawns the mock upstream agents from here (see problem.md §4/§5):
#   $MOCK_AGENT_DIR/mock-claudecode.py , $MOCK_AGENT_DIR/mock-openclaw.py
export MOCK_AGENT_DIR="$TASK_ROOT/agents"
export PYTHON="${PYTHON:-python3}"   # interpreter to run the mock agents with

# === START YOUR SERVICE (replace this line with however you launch yours) ========
bash "$HERE/server-stub.sh" &
# =================================================================================
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null; wait "$SERVER_PID" 2>/dev/null' EXIT

# --- wait briefly until the service answers /health (the driver also retries) ---
python3 - "$PORT" <<'PY' || true
import http.client, sys, time
port = int(sys.argv[1]); deadline = time.time() + 10
while time.time() < deadline:
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=0.5)
        c.request("GET", "/health"); r = c.getresponse(); r.read(); c.close()
        if r.status == 200:
            break
    except OSError:
        pass
    time.sleep(0.1)
PY

# --- hand off to the provided grading client ---
python3 "$DRIVER" --conversations "$CONVERSATIONS" --output-dir "$OUTDIR" --port "$PORT"
