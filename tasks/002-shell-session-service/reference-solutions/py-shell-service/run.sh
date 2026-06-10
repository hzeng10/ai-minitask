#!/usr/bin/env bash
# Wrapper: pick a port, start the service, wait until it accepts connections,
# then run the task-provided grading driver. The runner invokes this with
# `--sessions <sessions.json> --output-dir <dir>`.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

SESSIONS=""; OUTDIR=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sessions)   SESSIONS="$2"; shift 2;;
    --output-dir) OUTDIR="$2";   shift 2;;
    *)            shift;;
  esac
done

# Locate the task-provided driver: inputs/<case>/sessions.json -> <task-root>/driver/
CASE_DIR="$(cd "$(dirname "$SESSIONS")" && pwd)"
TASK_ROOT="$(cd "$CASE_DIR/../.." && pwd)"
DRIVER="$TASK_ROOT/driver/driver.py"

# Pick a free port (fallback 3001).
PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()' 2>/dev/null || echo 3001)"
export APP_PORT="$PORT"

# === Start the service (reference). CANDIDATES: replace this line with your server. ===
python3 "$HERE/server.py" &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null; wait "$SERVER_PID" 2>/dev/null' EXIT

# Wait (briefly) for the service to start accepting connections; the driver also retries.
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

python3 "$DRIVER" --sessions "$SESSIONS" --output-dir "$OUTDIR" --port "$PORT"
