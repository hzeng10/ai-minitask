#!/usr/bin/env python3
"""003 mock upstream agent — 'openclaw' provider — DO NOT MODIFY.

Stands in for the real OpenClaw gateway, which already speaks an OpenAI-compatible
SSE stream. The CANDIDATE's chat-proxy service spawns this program and PASSES ITS
SSE FRAMES THROUGH (re-emitting them as the unified frames in problem.md §4) —
mirroring server/aiAgent/chatProxy.ts, which pipes OpenClaw's SSE straight through.

Invocation (the candidate decides the exact argv; this is the contract):

    python3 mock-openclaw.py --message "<user text>" [--continue]

Output: OpenAI-compatible Server-Sent Events on stdout, e.g.

    data: {"choices":[{"delta":{"content":"h"}}]}

    data: [DONE]

Frames are separated by a blank line (`\n\n`). Deterministic, selected by a
directive prefix in --message (openclaw implements @echo and @big only — slash
commands / permission cards are claudecode-specific). Pure stdlib; cross-platform.
"""
from __future__ import annotations

import argparse
import json
import sys

LINE = ("the quick brown fox jumps over the lazy dog while packing my box "
        "with five dozen liquor jugs ")
SENTINEL = "SENTINEL-1337"


try:
    # Emit '\n' verbatim on every OS (no Windows CRLF translation) so the byte
    # stream is platform-deterministic. A real OpenClaw gateway uses CRLF; the
    # grading driver tolerates both.
    sys.stdout.reconfigure(newline="")
except (AttributeError, ValueError):  # pragma: no cover
    pass


def sse(obj) -> None:
    """Write one SSE frame (`data: <json>\\n\\n`) and flush for incremental streaming."""
    if obj == "[DONE]":
        sys.stdout.write("data: [DONE]\n\n")
    else:
        sys.stdout.write("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n")
    sys.stdout.flush()


def delta(text: str) -> None:
    sse({"choices": [{"delta": {"content": text}}]})


def stream_text(text: str, chunk: int = 4) -> None:
    for i in range(0, len(text), chunk):
        delta(text[i:i + chunk])


def big_stream(mb: int) -> None:
    block = (LINE * 90)[:8192]
    total = mb * 1024 * 1024
    sent = 0
    while sent < total:
        delta(block)
        sent += len(block)
    delta("\n" + SENTINEL + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="003 mock openclaw upstream")
    ap.add_argument("--message", default="")
    ap.add_argument("--continue", dest="cont", action="store_true")
    args = ap.parse_args()

    msg = args.message
    if msg.startswith("@echo:"):
        stream_text(msg[len("@echo:"):])
    elif msg.startswith("@big:"):
        try:
            mb = int(msg[len("@big:"):])
        except ValueError:
            mb = 1
        big_stream(mb)
    elif msg == "@turn":
        stream_text("continued-turn" if args.cont else "first-turn")
    else:
        stream_text("unknown directive; echoing: " + msg)

    sse("[DONE]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
