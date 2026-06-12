#!/usr/bin/env bash
# Placeholder service — DOES NOTHING. The sample solution FAILS on purpose.
# Replace this with your real chat-proxy service (and update the "START YOUR SERVICE"
# line in run.sh to launch it). Your service must listen on http://localhost:$APP_PORT
# and implement the contract in problem.md §4:
#   GET  /health                       -> {"ok": true}
#   GET  /api/aiAgent/providers        -> {"providers":[{"name","installed"}...]}
#   POST /api/aiAgent/<provider>/chat  -> streaming text/event-stream
# spawning the mock upstream agents under $MOCK_AGENT_DIR.
echo "[stub] no service implemented — see problem.md §4 and §7. APP_PORT=$APP_PORT MOCK_AGENT_DIR=$MOCK_AGENT_DIR" >&2
exit 1
