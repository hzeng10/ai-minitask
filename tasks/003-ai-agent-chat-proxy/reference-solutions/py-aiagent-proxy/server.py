#!/usr/bin/env python3
"""INTERNAL reference service for task 003 — used by runner-equivalence regression
tests and threshold calibration. NOT shown to candidates.

A self-contained AI-Agent chat-proxy on the Python standard library, mirroring
OmniCADVision's server/aiAgent:

  * GET  /health                       -> {"ok": true}
  * GET  /api/aiAgent/providers        -> discovery (scans $MOCK_AGENT_DIR)
  * POST /api/aiAgent/<provider>/chat  -> spawns the provided mock upstream agent and
        STREAMS its events, translated into the unified SSE frames (problem.md §4):
          - claudecode: parse stream-json NDJSON -> slash/delta/permission/error frames
          - openclaw  : already OpenAI SSE -> pass through unchanged
        then `data: [DONE]`.

The proxy reads the upstream incrementally and writes each frame to the client with
a flush, so a 32 MB upstream stream never has to be buffered whole and back-pressure
from the client naturally throttles the read — no deadlock (the case2 lesson).
This is the reference design that defines the grade-S baseline.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("APP_PORT", "3001"))
MOCK_AGENT_DIR = os.environ.get("MOCK_AGENT_DIR", "")
PYTHON = os.environ.get("PYTHON", "python3" if os.name != "nt" else "python")

PROVIDERS = {
    "claudecode": "mock-claudecode.py",
    "openclaw": "mock-openclaw.py",
}


def agent_path(provider: str):
    fn = PROVIDERS.get(provider)
    if not fn or not MOCK_AGENT_DIR:
        return None
    p = os.path.join(MOCK_AGENT_DIR, fn)
    return p if os.path.exists(p) else None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"   # no content-length => client streams until close

    def log_message(self, *_args):  # silence default logging
        pass

    # --- small helpers ------------------------------------------------------- #
    def _json(self, code: int, obj) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _sse_open(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

    def _frame(self, obj) -> None:
        if obj == "[DONE]":
            self.wfile.write(b"data: [DONE]\n\n")
        else:
            self.wfile.write(b"data: " + json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n\n")
        self.wfile.flush()

    # --- routes -------------------------------------------------------------- #
    def do_GET(self):
        if self.path == "/health":
            self._json(200, {"ok": True})
        elif self.path == "/api/aiAgent/providers":
            providers = [{"name": name, "installed": agent_path(name) is not None}
                         for name in PROVIDERS]
            self._json(200, {"providers": providers})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        prefix = "/api/aiAgent/"
        suffix = "/chat"
        if not (self.path.startswith(prefix) and self.path.endswith(suffix)):
            self._json(404, {"error": "not found"})
            return
        provider = self.path[len(prefix):-len(suffix)]
        path = agent_path(provider)
        if path is None:
            self._json(404, {"error": f"unknown provider {provider}"})
            return

        length = int(self.headers.get("Content-Length", "0") or "0")
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        except ValueError:
            body = {}
        message = str(body.get("message", ""))
        cont = bool(body.get("continue", False))

        cmd = [PYTHON, path, "--message", message]
        if cont:
            cmd.append("--continue")

        self._sse_open()
        if provider == "claudecode":
            self._stream_claudecode(cmd)
        else:
            self._stream_openclaw(cmd)

    # --- per-provider upstream translation ----------------------------------- #
    def _stream_claudecode(self, cmd) -> None:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, bufsize=1,
                                text=True, encoding="utf-8")
        try:
            for line in proc.stdout:          # incremental, one NDJSON event per line
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                t = ev.get("type")
                if t == "system" and ev.get("subtype") == "init":
                    self._frame({"slash_commands": ev.get("slash_commands", [])})
                elif t == "stream_event":
                    inner = ev.get("event", {})
                    if inner.get("type") == "content_block_delta":
                        d = inner.get("delta", {})
                        if d.get("type") == "text_delta":
                            self._frame({"choices": [{"delta": {"content": d.get("text", "")}}]})
                elif t == "system" and ev.get("subtype") == "permission_denied":
                    self._frame({"permission": {"tool": ev.get("tool"),
                                                "pattern": ev.get("pattern")}})
                elif t == "result" and ev.get("is_error"):
                    self._frame({"error": {"message": ev.get("error", "upstream error")}})
        except (BrokenPipeError, OSError):
            pass
        finally:
            self._reap(proc)
        try:
            self._frame("[DONE]")
        except OSError:
            pass

    def _stream_openclaw(self, cmd) -> None:
        # OpenClaw already speaks OpenAI SSE; pass its bytes straight through
        # (server/aiAgent/chatProxy.ts pipes the upstream SSE unchanged).
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)
        try:
            while True:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, OSError):
            pass
        finally:
            self._reap(proc)

    @staticmethod
    def _reap(proc) -> None:
        try:
            if proc.stdout:
                proc.stdout.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except OSError:
                pass


def main() -> int:
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    sys.stderr.write(f"[ref-proxy] listening on http://127.0.0.1:{PORT} "
                     f"(MOCK_AGENT_DIR={MOCK_AGENT_DIR})\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
