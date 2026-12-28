"""Socket Unix local entre `clawd-bridge` (lado Claude Code) y la mascota.

Protocolo: el cliente abre una conexión, envía UNA línea JSON y, si pide
respuesta, lee UNA línea JSON. El socket vive en $XDG_RUNTIME_DIR con permisos
0600, así que solo tu usuario puede hablar con Clawd.
"""
from __future__ import annotations

import json
import os
import socket
import socketserver
import threading
from typing import Callable

PROTOCOL = 1


def socket_path() -> str:
    override = os.environ.get("CLAWD_SOCKET")
    if override:
        return override
    base = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/clawd-{os.getuid()}"
    return os.path.join(base, "clawd.sock")


def send(msg: dict, want_reply: bool = False, timeout: float = 0.4, path: str | None = None) -> dict | None:
    """Envía un mensaje. Nunca lanza excepciones: si Clawd no está, devuelve None."""
    path = path or socket_path()
    msg = {"v": PROTOCOL, **msg}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(path)
            sock.sendall(json.dumps(msg, ensure_ascii=False).encode() + b"\n")
            if not want_reply:
                return {"ok": True}
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buf += chunk
            return json.loads(buf.decode() or "null")
    except (OSError, ValueError):
        return None


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            line = self.rfile.readline(4 * 1024 * 1024)
            msg = json.loads(line.decode() or "null")
        except (OSError, ValueError):
            return
        if not isinstance(msg, dict):
            return
        try:
            reply = self.server.dispatch(msg)  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 - un error de UI no debe tumbar el servidor
            reply = {"ok": False, "error": str(exc)}
        if reply is not None:
            try:
                self.wfile.write(json.dumps(reply, ensure_ascii=False).encode() + b"\n")
            except OSError:
                pass


class _Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


class Server:
    """Servidor en un hilo. `dispatch(msg) -> dict | None` corre en hilos del servidor."""

    def __init__(self, dispatch: Callable[[dict], dict | None], path: str | None = None) -> None:
        self.path = path or socket_path()
        self.dispatch = dispatch
        self._srv: _Server | None = None

    def start(self) -> "Server":
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        if os.path.exists(self.path):
            # ¿Hay otra Clawd viva? Si responde, no la pisamos.
            if send({"kind": "ping"}, want_reply=True, path=self.path):
                raise RuntimeError("ya hay una Clawd escuchando en " + self.path)
            os.unlink(self.path)
        old = os.umask(0o177)
        try:
            self._srv = _Server(self.path, _Handler)
        finally:
            os.umask(old)
        os.chmod(self.path, 0o600)
        self._srv.dispatch = self.dispatch  # type: ignore[attr-defined]
        threading.Thread(target=self._srv.serve_forever, name="clawd-ipc", daemon=True).start()
        return self

    def stop(self) -> None:
        if self._srv:
            self._srv.shutdown()
            self._srv.server_close()
            self._srv = None
        try:
            os.unlink(self.path)
        except OSError:
            pass
