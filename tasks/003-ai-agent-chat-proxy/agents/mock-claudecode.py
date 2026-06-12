#!/usr/bin/env python3
"""003 mock upstream agent — 'claudecode' provider — DO NOT MODIFY.

This stands in for the real `claude -p --output-format stream-json` CLI that
OmniCADVision's server/aiAgent spawns. It is NOT part of a candidate solution:
the CANDIDATE's chat-proxy service spawns this program, reads its NDJSON
stream-json events on stdout, and TRANSLATES them into the unified SSE frames
defined in problem.md §4. The grading driver never spawns this — only the
candidate service does (exactly the proxy role of server/aiAgent/claudeCodeRunner.ts).

Invocation (the candidate decides the exact argv; this is the contract):

    python3 mock-claudecode.py --message "<user text>" [--continue]

Output: NDJSON on stdout, one JSON object per line, mirroring Claude Code's
`stream-json` event shapes:

    {"type":"system","subtype":"init","slash_commands":[...]}
    {"type":"stream_event","event":{"type":"content_block_delta",
        "delta":{"type":"text_delta","text":"<chunk>"}}}
    {"type":"system","subtype":"permission_denied","tool":"Bash","pattern":"Bash(ls /)"}
    {"type":"result","subtype":"success","is_error":false}
    {"type":"result","is_error":true,"error":"<msg>"}

Behaviour is fully deterministic, selected by a directive prefix in --message
(see problem.md §5). Pure Python standard library; runs on Linux/macOS/Windows.
"""
from __future__ import annotations

import argparse
import json
import sys

# A digit-free pangram line; the big-output body must stay digit-free so the
# end-of-stream sentinel (which DOES contain digits) is unambiguous.
LINE = ("the quick brown fox jumps over the lazy dog while packing my box "
        "with five dozen liquor jugs ")
SENTINEL = "SENTINEL-1337"
SLASH_COMMANDS = ["/clear", "/help", "/model", "/status", "/code-review",
                  "/deep-research"]


try:
    # Emit '\n' verbatim on every OS (no Windows CRLF translation) so the byte
    # stream is platform-deterministic.
    sys.stdout.reconfigure(newline="")
except (AttributeError, ValueError):  # pragma: no cover
    pass


def emit(obj: dict) -> None:
    """Write one NDJSON event and flush so the consumer can stream incrementally."""
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def delta(text: str) -> None:
    emit({"type": "stream_event",
          "event": {"type": "content_block_delta",
                    "delta": {"type": "text_delta", "text": text}}})


def stream_text(text: str, chunk: int = 4) -> None:
    """Split `text` into small chunks so the candidate must reassemble deltas."""
    for i in range(0, len(text), chunk):
        delta(text[i:i + chunk])


def big_stream(mb: int) -> None:
    """Stream ~`mb` MB of digit-free text as deltas, then the sentinel last.

    Each delta carries ~8 KB of text; we flush every event. A naive proxy that
    buffers the whole upstream before replying — or that stops reading us while
    blocked writing to its own client — will stall here (the case2 trap)."""
    block = (LINE * 90)[:8192]          # ~8 KB, digit-free
    total = mb * 1024 * 1024
    sent = 0
    while sent < total:
        delta(block)
        sent += len(block)
    delta("\n" + SENTINEL + "\n")        # appears ONLY after the full drain


def main() -> int:
    ap = argparse.ArgumentParser(description="003 mock claudecode upstream")
    ap.add_argument("--message", default="")
    ap.add_argument("--continue", dest="cont", action="store_true")
    args = ap.parse_args()

    msg = args.message
    is_continue = args.cont

    # Slash-command discovery is forwarded by the real claudecode on every turn
    # via the system.init event; we always emit it first.
    emit({"type": "system", "subtype": "init", "slash_commands": SLASH_COMMANDS})

    if msg.startswith("@echo:"):
        stream_text(msg[len("@echo:"):])

    elif msg == "@slash":
        stream_text("slash commands published in system.init")

    elif msg == "@turn":
        stream_text("continued-turn" if is_continue else "first-turn")

    elif msg == "@permission":
        emit({"type": "system", "subtype": "permission_denied",
              "tool": "Bash", "pattern": "Bash(ls /)"})
        stream_text("requested a tool that needs permission")
        emit({"type": "result", "subtype": "success", "is_error": False})
        return 0

    elif msg == "@error":
        emit({"type": "result", "is_error": True, "error": "upstream refused"})
        return 0

    elif msg.startswith("@big:"):
        try:
            mb = int(msg[len("@big:"):])
        except ValueError:
            mb = 1
        big_stream(mb)

    else:
        stream_text("unknown directive; echoing: " + msg)

    emit({"type": "result", "subtype": "success", "is_error": False})
    return 0


if __name__ == "__main__":
    sys.exit(main())
