#!/usr/bin/env python3
"""002 grading driver — DO NOT MODIFY (this is the grader's client, not part of a solution).

This is the task's evaluation client. The runner invokes the candidate's wrapper with
`--sessions <sessions.json> --output-dir <dir>`; the wrapper starts the candidate's
service and then execs THIS driver, which:

  1. reads sessions.json,
  2. for each session, opens a WebSocket connection to the candidate service
     (ws://<host>:<port>/) — each connection is one interactive shell session,
  3. replays the session's steps (input / resize / expect / expectExit / wait),
  4. records every {"type":"output","data":...} message into an asciinema v2 `.cast`
     file (one per session) under a single timestamped sub-directory of --output-dir,
  5. writes an output.json manifest with succeeded/failed counters.

The WebSocket client is hand-rolled on the Python standard library (no third-party
deps) so the driver runs on any machine with python3, including Windows.

Protocol spoken to the candidate service (see problem.md §4):
  client -> service : {"type":"input","data":string}
                      {"type":"resize","cols":int,"rows":int}
  service -> client : {"type":"output","data":string}
Lifecycle: when the session's shell exits, the service MUST close the connection.

Exit code: 0 when the driver completed the run and wrote output.json (per-session
pass/fail is reflected in the counters, which the validator checks); non-zero only
on a driver-internal/usage error.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import struct
import sys
import threading
import time
from pathlib import Path

# --- cap how much output we persist into a .cast (keeps the driver from becoming
#     the bottleneck during the big-throughput case; the service still has to
#     stream everything, we just stop *recording* past this many bytes). ---
CAST_RECORD_CAP = 256 * 1024


# ----------------------------------------------------------------------------- #
#  Minimal RFC 6455 WebSocket client (text frames, client-side masking).
# ----------------------------------------------------------------------------- #
class WSConn:
    def __init__(self, sock: socket.socket, leftover: bytes = b""):
        self.sock = sock
        self.buf = bytearray(leftover)
        self.closed = False

    def _fill(self) -> bool:
        chunk = self.sock.recv(65536)
        if not chunk:
            self.closed = True
            return False
        self.buf += chunk
        return True

    def _need(self, n: int) -> None:
        while len(self.buf) < n:
            if not self._fill():
                raise ConnectionError("connection closed mid-frame")

    def _read_frame(self):
        self._need(2)
        b0, b1 = self.buf[0], self.buf[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        ln = b1 & 0x7F
        idx = 2
        if ln == 126:
            self._need(4)
            ln = struct.unpack_from(">H", self.buf, 2)[0]
            idx = 4
        elif ln == 127:
            self._need(10)
            ln = struct.unpack_from(">Q", self.buf, 2)[0]
            idx = 10
        mask = b""
        if masked:
            self._need(idx + 4)
            mask = bytes(self.buf[idx:idx + 4])
            idx += 4
        self._need(idx + ln)
        payload = bytes(self.buf[idx:idx + ln])
        del self.buf[:idx + ln]
        if masked and mask:
            payload = bytes(p ^ mask[i & 3] for i, p in enumerate(payload))
        return fin, opcode, payload

    def read_message(self):
        """Return a text str for one (possibly fragmented) message, or None on close."""
        frags = bytearray()
        data_opcode = None
        while True:
            try:
                fin, opcode, payload = self._read_frame()
            except (ConnectionError, OSError):
                self.closed = True
                return None
            if opcode == 0x8:  # close
                self.closed = True
                return None
            if opcode == 0x9:  # ping -> pong
                self._send(0xA, payload)
                continue
            if opcode == 0xA:  # pong
                continue
            if opcode == 0x0:  # continuation
                frags += payload
            else:               # 0x1 text / 0x2 binary (new message)
                data_opcode = opcode
                frags = bytearray(payload)
            if fin:
                if data_opcode == 0x1:
                    return frags.decode("utf-8", "replace")
                frags = bytearray()
                data_opcode = None  # ignore binary, keep reading

    def _send(self, opcode: int, payload: bytes) -> None:
        header = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        mask = os.urandom(4)
        header += mask
        masked = bytes(p ^ mask[i & 3] for i, p in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def send_text(self, text: str) -> None:
        self._send(0x1, text.encode("utf-8"))

    def close(self) -> None:
        try:
            self._send(0x8, b"")
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def ws_connect(host: str, port: int, path: str, deadline: float) -> WSConn:
    """Connect + perform the WebSocket upgrade, retrying until `deadline`."""
    last_err = None
    while time.monotonic() < deadline:
        try:
            sock = socket.create_connection((host, port), timeout=5)
        except OSError as e:
            last_err = e
            time.sleep(0.2)
            continue
        try:
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            req = (
                f"GET {path} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n"
                "Origin: http://localhost\r\n"
                "\r\n"
            )
            sock.sendall(req.encode("ascii"))
            buf = b""
            sock.settimeout(5)
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    raise ConnectionError("server closed during handshake")
                buf += chunk
            head, _, rest = buf.partition(b"\r\n\r\n")
            status = head.split(b"\r\n", 1)[0]
            if b" 101" not in status:
                raise ConnectionError(f"expected HTTP 101, got: {status!r}")
            sock.settimeout(None)
            return WSConn(sock, rest)
        except OSError as e:
            last_err = e
            try:
                sock.close()
            except OSError:
                pass
            time.sleep(0.2)
    raise ConnectionError(f"could not establish WebSocket within deadline: {last_err}")


# ----------------------------------------------------------------------------- #
#  asciinema v2 .cast writer (single writer guarded by a lock).
# ----------------------------------------------------------------------------- #
class CastWriter:
    def __init__(self, path: Path, cols: int, rows: int, timestamp: int):
        self._fh = path.open("w", encoding="utf-8", newline="\n")
        # NB: literal prefix `{"version": 2` is REQUIRED — validator checks it as magic.
        self._fh.write('{"version": 2, "width": %d, "height": %d, "timestamp": %d}\n'
                       % (cols, rows, timestamp))
        self._lock = threading.Lock()
        self._recorded = 0

    def event(self, t: float, code: str, data: str) -> None:
        with self._lock:
            if self._recorded >= CAST_RECORD_CAP and code == "o":
                return
            self._recorded += len(data)
            self._fh.write(json.dumps([round(t, 6), code, data], ensure_ascii=False) + "\n")

    def close(self) -> None:
        with self._lock:
            try:
                self._fh.close()
            except OSError:
                pass


# ----------------------------------------------------------------------------- #
#  Per-session replay.
# ----------------------------------------------------------------------------- #
RECENT_CAP = 65536


class Expectation:
    """Thread-safe expect state. The receiver feeds output; the main thread arms a
    pattern and waits. A bounded rolling buffer means output that arrives *before*
    the pattern is armed still counts (avoids a step-boundary race)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.recent = ""
        self.pattern = None
        self.matched = False
        self.event = threading.Event()  # set on match OR on EOF (to unblock waiter)

    def feed(self, data: str) -> None:
        with self.lock:
            self.recent = (self.recent + data)[-RECENT_CAP:]
            if self.pattern and not self.matched and self.pattern in self.recent:
                self.matched = True
                self.event.set()

    def arm(self, pattern: str) -> None:
        with self.lock:
            self.pattern = pattern
            self.matched = pattern in self.recent
            if self.matched:
                self.event.set()
            else:
                self.event.clear()

    def disarm(self) -> bool:
        with self.lock:
            self.pattern = None
            return self.matched


def run_session(session: dict, run_dir: Path, host: str, port: int,
                input_dir: Path, connect_deadline: float) -> dict:
    sid = str(session.get("id"))
    cols = int(session.get("cols", 80))
    rows = int(session.get("rows", 24))
    cast_path = run_dir / f"{sid}.cast"
    cast = CastWriter(cast_path, cols, rows, int(time.time()))

    result = {"id": sid, "castPath": str(cast_path), "cols": cols, "rows": rows,
              "exitCode": None, "ok": False}

    try:
        conn = ws_connect(host, port, "/", connect_deadline)
    except Exception as e:  # noqa: BLE001 — connect failure => session failed
        sys.stderr.write(f"[driver] session {sid}: connect failed: {e}\n")
        cast.close()
        return result

    start = time.monotonic()
    expect = Expectation()
    ended = threading.Event()

    def receiver():
        while True:
            msg = conn.read_message()
            if msg is None:
                ended.set()
                expect.event.set()  # unblock any waiter so it can re-check
                return
            try:
                obj = json.loads(msg)
            except (ValueError, TypeError):
                continue
            if obj.get("type") != "output":
                continue
            data = obj.get("data", "")
            if not isinstance(data, str):
                continue
            cast.event(time.monotonic() - start, "o", data)
            expect.feed(data)

    rx = threading.Thread(target=receiver, daemon=True)
    rx.start()

    # Initial window size for this session.
    try:
        conn.send_text(json.dumps({"type": "resize", "cols": cols, "rows": rows}))
    except OSError:
        pass

    ok = True
    for step in session.get("steps", []):
        stype = step.get("type")
        if stype == "input":
            data = step.get("data", "")
            if os.name == "nt" and "dataWin" in step:
                data = step["dataWin"]
            data = data.replace("{{INPUT_DIR}}", str(input_dir))
            try:
                conn.send_text(json.dumps({"type": "input", "data": data}))
            except OSError:
                ok = False
                break
        elif stype == "resize":
            cols = int(step.get("cols", cols))
            rows = int(step.get("rows", rows))
            result["cols"], result["rows"] = cols, rows
            cast.event(time.monotonic() - start, "r", f"{cols}x{rows}")
            try:
                conn.send_text(json.dumps({"type": "resize", "cols": cols, "rows": rows}))
            except OSError:
                ok = False
                break
        elif stype == "wait":
            time.sleep(int(step.get("ms", 0)) / 1000.0)
        elif stype == "expect":
            pat = step.get("pattern", "")
            timeout = int(step.get("timeoutMs", 8000)) / 1000.0
            expect.arm(pat)
            expect.event.wait(timeout)
            if not expect.disarm():
                reason = "connection ended" if ended.is_set() else "timed out"
                sys.stderr.write(f"[driver] session {sid}: expect {pat!r} {reason}\n")
                ok = False
                break
        elif stype == "expectExit":
            timeout = int(step.get("timeoutMs", 8000)) / 1000.0
            if not ended.wait(timeout):
                sys.stderr.write(f"[driver] session {sid}: expectExit timed out\n")
                ok = False
                break
        else:
            sys.stderr.write(f"[driver] session {sid}: unknown step type {stype!r}\n")
            ok = False
            break

    conn.close()
    ended.wait(2.0)
    rx.join(timeout=2.0)
    cast.close()
    result["ok"] = ok
    result["exitCode"] = 0 if ok else None
    return result


# ----------------------------------------------------------------------------- #
#  Main.
# ----------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="002 shell-session-service grading driver")
    ap.add_argument("--sessions", required=True)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--connect-timeout", type=float, default=20.0,
                    help="seconds to wait for the candidate service to accept the first connection")
    args = ap.parse_args()

    sessions_path = Path(args.sessions).resolve()
    input_dir = sessions_path.parent
    spec = json.loads(sessions_path.read_text(encoding="utf-8"))
    sessions = spec.get("sessions", [])

    out_root = Path(args.output_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H-%M-%S", time.gmtime())
    run_dir = out_root / f"sessions-{ts}"
    run_dir.mkdir(exist_ok=False)

    t0 = time.monotonic()
    results = []
    for i, session in enumerate(sessions):
        # First session waits the full connect-timeout (service may still be starting);
        # later ones should connect promptly.
        deadline = time.monotonic() + (args.connect_timeout if i == 0 else 5.0)
        results.append(run_session(session, run_dir, args.host, args.port, input_dir, deadline))

    succeeded = sum(1 for r in results if r["ok"])
    failed = len(results) - succeeded
    manifest = {
        "metadata": {
            "outputSchemaVersion": "1.0.0",
            "totalSessions": len(results),
            "succeeded": succeeded,
            "failed": failed,
            "elapsedSeconds": round(time.monotonic() - t0, 3),
        },
        "sessions": results,
    }
    (run_dir / "output.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    sys.stderr.write(f"[driver] {succeeded}/{len(results)} sessions ok -> {run_dir}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
