#!/usr/bin/env bash
# Wrapper (Linux/macOS): start the reference chat-proxy, then run the task-provided
# grading driver. CANDIDATES: this is the internal reference; your own solution lives
# in your own directory — see ../../sample-solution/.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

CONVERSATIONS=""; OUTDIR=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --conversations) CONVERSATIONS="$2"; shift 2;;
    --output-dir)    OUTDIR="$2";        shift 2;;
    *)               shift;;
  esac
done

CASE_DIR="$(cd "$(dirname "$CONVERSATIONS")" && pwd)"
TASK_ROOT="$(cd "$CASE_DIR/../.." && pwd)"
DRIVER="$TASK_ROOT/driver/driver.py"

PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()' 2>/dev/null || echo 3001)"
export APP_PORT="$PORT"
export MOCK_AGENT_DIR="$TASK_ROOT/agents"
export PYTHON="${PYTHON:-python3}"

# === Start the reference service. ===
python3 "$HERE/server.py" &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null; wait "$SERVER_PID" 2>/dev/null' EXIT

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

python3 "$DRIVER" --conversations "$CONVERSATIONS" --output-dir "$OUTDIR" --port "$PORT"
