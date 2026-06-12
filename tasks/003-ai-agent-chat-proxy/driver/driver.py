#!/usr/bin/env python3
"""003 grading driver — DO NOT MODIFY (this is the grader's client, not part of a solution).

This is the task's evaluation client. It plays the role of OmniCADVision's browser
chat front-end (src/aiAgent/.../chatClient.ts). The runner invokes the candidate's
wrapper with `--conversations <conversations.json> --output-dir <dir>`; the wrapper
starts the candidate's chat-proxy service and then execs THIS driver, which:

  1. reads conversations.json,
  2. for each conversation, talks HTTP to the candidate service:
       GET  /api/aiAgent/providers                       (provider discovery)
       POST /api/aiAgent/<provider>/chat   body {"message","continue"}  (streaming SSE)
  3. parses the unified SSE frames the candidate emits (see problem.md §4):
       data: {"slash_commands":[...]}
       data: {"choices":[{"delta":{"content":"..."}}]}
       data: {"permission":{"tool":...,"pattern":...}}
       data: {"error":{"message":...}}
       data: [DONE]
  4. records every received frame into a `.transcript` file (one per conversation)
     under a single timestamped sub-directory of --output-dir,
  5. writes an output.json manifest with succeeded/failed counters.

The HTTP/SSE client is hand-rolled on the Python standard library (http.client) so
the driver runs on any machine with python (incl. Windows).

Exit code: 0 when the driver completed the run and wrote output.json (per-conversation
pass/fail is reflected in the counters, which the validator checks); non-zero only
on a driver-internal/usage error.
"""
from __future__ import annotations

import argparse
import http.client
import json
import sys
import time
from pathlib import Path

# Cap how much we persist into a .transcript so the driver never becomes the
# bottleneck in the big-throughput case. The candidate service still has to STREAM
# everything (the sentinel only arrives after the full drain); we just stop
# *recording* past this many bytes. Mirrors 002's CAST_RECORD_CAP.
RECORD_CAP = 256 * 1024
# Rolling window kept in memory for `expect` substring matching (the big-output
# sentinel lands in this tail).
RECENT_CAP = 65536


# ----------------------------------------------------------------------------- #
#  Transcript writer.
# ----------------------------------------------------------------------------- #
class Transcript:
    def __init__(self, path: Path, sid: str, provider: str):
        self._fh = path.open("w", encoding="utf-8", newline="\n")
        # NB: literal prefix `{"version": 1` is REQUIRED — validator checks it as magic.
        self._fh.write('{"version": 1, "id": %s, "provider": %s}\n'
                       % (json.dumps(sid), json.dumps(provider)))
        self._recorded = 0

    def frame(self, kind: str, payload) -> None:
        if self._recorded >= RECORD_CAP:
            return
        line = json.dumps([kind, payload], ensure_ascii=False)
        self._recorded += len(line)
        self._fh.write(line + "\n")

    def close(self) -> None:
        try:
            self._fh.close()
        except OSError:
            pass


# ----------------------------------------------------------------------------- #
#  HTTP helpers.
# ----------------------------------------------------------------------------- #
def wait_ready(host: str, port: int, deadline: float) -> bool:
    """Poll GET /health until the candidate service answers or the deadline passes."""
    while time.monotonic() < deadline:
        try:
            conn = http.client.HTTPConnection(host, port, timeout=3)
            conn.request("GET", "/health")
            resp = conn.getresponse()
            resp.read()
            conn.close()
            if resp.status == 200:
                return True
        except OSError:
            pass
        time.sleep(0.2)
    return False


def get_providers(host: str, port: int):
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request("GET", "/api/aiAgent/providers")
        resp = conn.getresponse()
        body = resp.read()
        if resp.status != 200:
            return None
        return json.loads(body.decode("utf-8", "replace"))
    except (OSError, ValueError):
        return None
    finally:
        conn.close()


class ChatResult:
    def __init__(self):
        self.recent = ""          # rolling tail of assistant text
        self.slash = []           # slash command names seen
        self.permissions = []     # permission frame payloads
        self.errors = []          # error frame payloads
        self.done = False         # saw `data: [DONE]`
        self.status = None        # HTTP status

    def feed_text(self, text: str) -> None:
        self.recent = (self.recent + text)[-RECENT_CAP:]


def _handle_frame(payload: str, res: ChatResult, tx: Transcript) -> None:
    """Process one SSE `data:` payload string."""
    if payload == "[DONE]":
        res.done = True
        tx.frame("done", None)
        return
    try:
        obj = json.loads(payload)
    except ValueError:
        return
    if not isinstance(obj, dict):
        return
    if "slash_commands" in obj and isinstance(obj["slash_commands"], list):
        res.slash.extend(str(c) for c in obj["slash_commands"])
        tx.frame("slash", obj["slash_commands"])
    elif "choices" in obj:
        try:
            text = obj["choices"][0]["delta"].get("content", "")
        except (KeyError, IndexError, TypeError):
            text = ""
        if isinstance(text, str) and text:
            res.feed_text(text)
            tx.frame("delta", text)
    elif "permission" in obj:
        res.permissions.append(obj["permission"])
        tx.frame("permission", obj["permission"])
    elif "error" in obj:
        res.errors.append(obj["error"])
        tx.frame("error", obj["error"])


def chat(host: str, port: int, provider: str, message: str, cont: bool,
         tx: Transcript, read_timeout: float) -> ChatResult:
    """POST one chat turn and consume the streaming SSE response incrementally."""
    res = ChatResult()
    body = json.dumps({"message": message, "continue": cont}).encode("utf-8")
    conn = http.client.HTTPConnection(host, port, timeout=read_timeout)
    try:
        conn.request("POST", f"/api/aiAgent/{provider}/chat", body=body,
                     headers={"Content-Type": "application/json",
                              "Accept": "text/event-stream",
                              "Content-Length": str(len(body))})
        resp = conn.getresponse()
        res.status = resp.status
        if resp.status != 200:
            resp.read()
            return res
        buf = ""
        while True:
            try:
                chunk = resp.read1(65536)
            except (OSError, AttributeError):
                # read1 should exist on HTTPResponse; fall back defensively.
                chunk = resp.read(65536)
            if not chunk:
                break
            # SSE frames are separated by a blank line; servers may use either LF
            # or CRLF (real OpenClaw/HTTP SSE uses CRLF), so normalise first.
            buf += chunk.decode("utf-8", "replace").replace("\r\n", "\n")
            while "\n\n" in buf:
                raw, buf = buf.split("\n\n", 1)
                for line in raw.split("\n"):
                    line = line.rstrip("\r")
                    if line.startswith("data:"):
                        _handle_frame(line[5:].lstrip(), res, tx)
            if res.done:
                break
        return res
    except OSError:
        return res
    finally:
        try:
            conn.close()
        except OSError:
            pass


# ----------------------------------------------------------------------------- #
#  Per-conversation replay.
# ----------------------------------------------------------------------------- #
def run_conversation(convo: dict, run_dir: Path, host: str, port: int) -> dict:
    sid = str(convo.get("id"))
    provider = str(convo.get("provider", "claudecode"))
    tx_path = run_dir / f"{sid}.transcript"
    tx = Transcript(tx_path, sid, provider)
    result = {"id": sid, "provider": provider, "transcriptPath": str(tx_path),
              "ok": False}

    ok = True
    try:
        for step in convo.get("steps", []):
            stype = step.get("type")
            if stype == "providers":
                want = step.get("expect", [])
                info = get_providers(host, port)
                installed = set()
                if info and isinstance(info.get("providers"), list):
                    for p in info["providers"]:
                        if isinstance(p, dict) and p.get("installed"):
                            installed.add(p.get("name"))
                tx.frame("providers", sorted(installed))
                if not all(name in installed for name in want):
                    sys.stderr.write(f"[driver] {sid}: providers missing "
                                     f"{set(want) - installed}\n")
                    ok = False
                    break

            elif stype == "chat":
                p = str(step.get("provider", provider))
                msg = step.get("message", "")
                cont = bool(step.get("continue", False))
                timeout = float(step.get("timeoutMs", 480000)) / 1000.0
                res = chat(host, port, p, msg, cont, tx, timeout)
                if res.status != 200:
                    sys.stderr.write(f"[driver] {sid}: chat HTTP {res.status}\n")
                    ok = False
                    break
                if not res.done:
                    sys.stderr.write(f"[driver] {sid}: stream did not terminate "
                                     f"with [DONE]\n")
                    ok = False
                    break
                if "expect" in step and step["expect"] not in res.recent:
                    sys.stderr.write(f"[driver] {sid}: expected {step['expect']!r} "
                                     f"not in assembled reply\n")
                    ok = False
                    break
                if "expectSlash" in step and step["expectSlash"] not in res.slash:
                    sys.stderr.write(f"[driver] {sid}: slash {step['expectSlash']!r} "
                                     f"not discovered\n")
                    ok = False
                    break
                if "expectPermission" in step:
                    want = step["expectPermission"]
                    got = any(isinstance(pm, dict) and pm.get("pattern") == want
                              for pm in res.permissions)
                    if not got:
                        sys.stderr.write(f"[driver] {sid}: permission {want!r} "
                                         f"not surfaced\n")
                        ok = False
                        break
                if step.get("expectError") and not res.errors:
                    sys.stderr.write(f"[driver] {sid}: expected an error frame\n")
                    ok = False
                    break

            else:
                sys.stderr.write(f"[driver] {sid}: unknown step type {stype!r}\n")
                ok = False
                break
    finally:
        tx.close()

    result["ok"] = ok
    return result


# ----------------------------------------------------------------------------- #
#  Main.
# ----------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="003 ai-agent-chat-proxy grading driver")
    ap.add_argument("--conversations", required=True)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--connect-timeout", type=float, default=20.0,
                    help="seconds to wait for the candidate service to become ready")
    args = ap.parse_args()

    conv_path = Path(args.conversations).resolve()
    spec = json.loads(conv_path.read_text(encoding="utf-8"))
    conversations = spec.get("conversations", [])

    out_root = Path(args.output_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H-%M-%S", time.gmtime())
    run_dir = out_root / f"conversations-{ts}"
    run_dir.mkdir(exist_ok=False)

    # Give the candidate service time to come up before the first conversation.
    if not wait_ready(args.host, args.port,
                      time.monotonic() + args.connect_timeout):
        sys.stderr.write("[driver] WARNING: /health never returned 200; "
                         "proceeding anyway\n")

    t0 = time.monotonic()
    results = []
    for convo in conversations:
        results.append(run_conversation(convo, run_dir, args.host, args.port))

    succeeded = sum(1 for r in results if r["ok"])
    failed = len(results) - succeeded
    manifest = {
        "metadata": {
            "outputSchemaVersion": "1.0.0",
            "totalConversations": len(results),
            "succeeded": succeeded,
            "failed": failed,
            "elapsedSeconds": round(time.monotonic() - t0, 3),
        },
        "conversations": results,
    }
    (run_dir / "output.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    sys.stderr.write(f"[driver] {succeeded}/{len(results)} conversations ok -> {run_dir}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
