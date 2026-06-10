#!/usr/bin/env python3
"""INTERNAL reference service for task 002 (Linux/macOS) — used by runner-equivalence
regression tests and threshold calibration. NOT shown to candidates.

A self-contained interactive-shell session service on the Python standard library:
  * HTTP `GET /health` -> {"ok": true}
  * WebSocket upgrade on "/"; each connection spawns a real interactive shell in a
    pseudo-terminal (os via the `pty` module) so REPLs, line editing, `stty size`,
    Ctrl+C, etc. behave like a real terminal.
  * Protocol:  client -> {"type":"input","data"} / {"type":"resize","cols","rows"}
               server -> {"type":"output","data"}
  * When the shell exits, the connection is closed.

This is the reference design that defines the grade-S baseline; a Windows reference
would use ConPTY instead of `pty` and is intentionally out of scope here.
"""
import base64
import fcntl
import hashlib
import json
import os
import pty
import select
import signal
import socket
import struct
import sys
import termios
import threading

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
PORT = int(os.environ.get("APP_PORT", "3001"))


def set_winsize(fd: int, cols: int, rows: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def ws_frame(payload: bytes, opcode: int = 0x1) -> bytes:
    header = bytearray([0x80 | opcode])
    n = len(payload)
    if n < 126:
        header.append(n)
    elif n < 65536:
        header.append(126)
        header += struct.pack(">H", n)
    else:
        header.append(127)
        header += struct.pack(">Q", n)
    return bytes(header) + payload


class FrameReader:
    """Reads (and unmasks) client frames from a blocking socket buffer."""

    def __init__(self, sock: socket.socket, leftover: bytes = b""):
        self.sock = sock
        self.buf = bytearray(leftover)

    def _need(self, n: int) -> bool:
        while len(self.buf) < n:
            try:
                chunk = self.sock.recv(65536)
            except OSError:
                return False
            if not chunk:
                return False
            self.buf += chunk
        return True

    def read(self):
        """Return (opcode, payload) or None on close/error."""
        if not self._need(2):
            return None
        b0, b1 = self.buf[0], self.buf[1]
        opcode = b0 & 0x0F
        masked = b1 & 0x80
        ln = b1 & 0x7F
        idx = 2
        if ln == 126:
            if not self._need(4):
                return None
            ln = struct.unpack_from(">H", self.buf, 2)[0]
            idx = 4
        elif ln == 127:
            if not self._need(10):
                return None
            ln = struct.unpack_from(">Q", self.buf, 2)[0]
            idx = 10
        mask = b""
        if masked:
            if not self._need(idx + 4):
                return None
            mask = bytes(self.buf[idx:idx + 4])
            idx += 4
        if not self._need(idx + ln):
            return None
        payload = bytes(self.buf[idx:idx + ln])
        del self.buf[:idx + ln]
        if masked and mask:
            payload = bytes(p ^ mask[i & 3] for i, p in enumerate(payload))
        return opcode, payload


def handle_ws(sock: socket.socket, reader: FrameReader) -> None:
    pid, master_fd = pty.fork()
    if pid == 0:  # child -> exec the shell
        os.environ["TERM"] = "xterm-256color"
        os.environ["COLORTERM"] = "truecolor"
        os.environ["PS1"] = "$ "
        shell = os.environ.get("SHELL", "/bin/bash")
        try:
            os.execvp(shell, [shell, "--login"])
        except OSError:
            os._exit(127)

    set_winsize(master_fd, 80, 24)
    alive = True

    def pump_client():
        nonlocal alive
        while alive:
            frame = reader.read()
            if frame is None:
                break
            opcode, payload = frame
            if opcode == 0x8:  # close
                break
            if opcode in (0x9, 0xA):  # ping/pong — ignore
                continue
            try:
                msg = json.loads(payload.decode("utf-8", "replace"))
            except ValueError:
                continue
            if msg.get("type") == "input" and isinstance(msg.get("data"), str):
                try:
                    os.write(master_fd, msg["data"].encode("utf-8"))
                except OSError:
                    break
            elif msg.get("type") == "resize":
                try:
                    set_winsize(master_fd, int(msg["cols"]), int(msg["rows"]))
                except (OSError, KeyError, ValueError, TypeError):
                    pass
        alive = False
        try:
            os.close(master_fd)
        except OSError:
            pass

    t = threading.Thread(target=pump_client, daemon=True)
    t.start()

    # Main loop: drain the PTY master and stream output to the client.
    try:
        while alive:
            r, _, _ = select.select([master_fd], [], [], 0.2)
            if not r:
                continue
            try:
                data = os.read(master_fd, 65536)
            except OSError:
                break
            if not data:  # shell exited
                break
            text = data.decode("utf-8", "replace")
            try:
                sock.sendall(ws_frame(json.dumps({"type": "output", "data": text}).encode("utf-8")))
            except OSError:
                break
    finally:
        alive = False
        try:
            sock.sendall(ws_frame(json.dumps(
                {"type": "output", "data": "\r\n[session ended]\r\n"}).encode("utf-8")))
        except OSError:
            pass
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            os.waitpid(pid, 0)
        except OSError:
            pass
        try:
            sock.sendall(ws_frame(b"", opcode=0x8))  # ws close
        except OSError:
            pass
        sock.close()


def handle_conn(sock: socket.socket) -> None:
    sock.settimeout(10)
    buf = b""
    try:
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                sock.close()
                return
            buf += chunk
    except OSError:
        sock.close()
        return
    head, _, rest = buf.partition(b"\r\n\r\n")
    lines = head.split(b"\r\n")
    request = lines[0].decode("latin1", "replace")
    headers = {}
    for ln in lines[1:]:
        if b":" in ln:
            k, _, v = ln.partition(b":")
            headers[k.strip().lower().decode("latin1")] = v.strip().decode("latin1")

    if request.startswith("GET /health"):
        body = b'{"ok": true}'
        sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                     b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
        sock.close()
        return

    key = headers.get("sec-websocket-key")
    if "upgrade" in headers.get("connection", "").lower() and key:
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        sock.sendall(
            b"HTTP/1.1 101 Switching Protocols\r\n"
            b"Upgrade: websocket\r\nConnection: Upgrade\r\n"
            b"Sec-WebSocket-Accept: " + accept.encode() + b"\r\n\r\n")
        sock.settimeout(None)
        handle_ws(sock, FrameReader(sock, rest))
        return

    sock.sendall(b"HTTP/1.1 404 Not Found\r\n\r\n")
    sock.close()


def main() -> int:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", PORT))
    srv.listen(64)
    sys.stderr.write(f"[ref-server] listening on ws://127.0.0.1:{PORT}\n")
    try:
        while True:
            conn, _ = srv.accept()
            threading.Thread(target=handle_conn, args=(conn,), daemon=True).start()
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
