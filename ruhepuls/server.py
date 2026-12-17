"""Small web server for the window. Only for this PC, only for our own page.

Protection against foreign websites: the server listens on 127.0.0.1 only, checks the host name of
every request, refuses requests that other sites have started, and demands a key for everything
below /api. The key is new on every start and only stands in our own page.

Protection against other users of the same PC: a connection is only accepted from programs that
run under the same account, and a running program is only trusted if it does, too.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import sys
import threading
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from typing import Any
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

from . import APP_ID
from .api import Api
from .core import loopback
from .jobs import JobFailed
from .service import Service
from .storage import guard, media
from .storage.service import Problem

# Windows or other programs may have reserved one of these ports, then the next one is taken
PORTS = range(18621, 18631)
PACKAGE = Path(__file__).parent
WEB = PACKAGE / "web"
TEXTS = PACKAGE / "texts"
IDLE_MINUTES = 30  # without an open window the program ends after this time
MAX_BODY = 60_000_000  # recordings of frame times can be large
MAX_LOG = 1_000_000  # then the error log starts anew
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}


class WrongKey(Exception):
    """A request without the key of our own page."""


def files() -> dict[str, Path]:
    """Everything the server hands out: the files of the window and the texts, nothing else."""
    found = {"/" + path.relative_to(WEB).as_posix(): path for path in WEB.rglob("*") if path.suffix in TYPES}
    found |= {f"/texts/{path.name}": path for path in TEXTS.glob("*.json")}
    return {**found, "/": WEB / "index.html"}


class Handler(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------------ requests

    def do_GET(self) -> None:
        self._guarded(self._get)

    def do_POST(self) -> None:
        self._guarded(self._post)

    def _guarded(self, action: Any) -> None:
        self.server.touched = time.monotonic()
        if self.headers.get("Host", "").lower() not in self.server.hosts:
            self._refuse("forbidden", HTTPStatus.FORBIDDEN)
            return
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            self._refuse("forbidden", HTTPStatus.FORBIDDEN)
            return
        try:
            action()
        except WrongKey:
            self._refuse("page-outdated", HTTPStatus.FORBIDDEN)
        except (Problem, JobFailed) as problem:
            self._refuse(problem.code, HTTPStatus.CONFLICT, problem.facts)
        except (ValueError, KeyError, TypeError):
            self.server.note_error(traceback.format_exc())
            self._refuse("bad-request", HTTPStatus.BAD_REQUEST)
        except ConnectionError:
            return
        except Exception:  # noqa: BLE001 - the details go into the log, a plain sentence to the window
            self.server.note_error(traceback.format_exc())
            self._refuse("unexpected", HTTPStatus.INTERNAL_SERVER_ERROR)

    def _get(self) -> None:
        parts = urlsplit(self.path)
        if parts.path == "/ping":
            self._send(APP_ID.encode(), "text/plain")
        elif parts.path in self.server.files:
            self._file(self.server.files[parts.path])
        elif parts.path.startswith("/api/"):
            query = {key: values[0] for key, values in parse_qs(parts.query).items()}
            self._need_key(query.pop("key", "") or self.headers.get("X-Key", ""))
            name = parts.path.removeprefix("/api/")
            if name == "storage/picture":
                self._picture(query["path"])
            else:
                self._json(self.server.api.get(name, query))
        else:
            self._refuse("unknown-page", HTTPStatus.NOT_FOUND)

    def _post(self) -> None:
        self._need_key(self.headers.get("X-Key", ""))
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            raise ValueError("JSON expected")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 <= length <= MAX_BODY:
            raise ValueError("too long")
        body = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(body, dict):
            raise ValueError("object expected")
        self._json(self.server.api.post(urlsplit(self.path).path.removeprefix("/api/"), body))

    def _need_key(self, given: str) -> None:
        if not secrets.compare_digest(given.encode(), self.server.key.encode()):
            raise WrongKey

    # ------------------------------------------------------------------ answers

    def _file(self, path: Path) -> None:
        content = path.read_bytes()
        if path.name == "index.html":
            content = content.replace(b"%KEY%", self.server.key.encode())
        self._send(content, TYPES[path.suffix])

    def _picture(self, path: str) -> None:
        if not guard.shape(path).allowed or os.path.splitext(path)[1].lower() not in media.VIDEO:
            raise Problem("guard.invalid")
        picture = self.server.api.storage.previews.picture(path)
        if picture is None:
            self._refuse("no-preview", HTTPStatus.NOT_FOUND)
            return
        self._send(picture.read_bytes(), "image/jpeg", {"Cache-Control": "private, max-age=86400"})

    def _refuse(self, code: str, status: HTTPStatus, facts: dict[str, Any] | None = None) -> None:
        self._json({"code": code, "facts": facts or {}}, status)

    def _json(self, data: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self._send(body, TYPES[".json"], status=status)

    def _send(self, body: bytes, kind: str, extra: Any = None, status: HTTPStatus = HTTPStatus.OK) -> None:
        self.send_response(status)
        for name, value in {**HEADERS, **(extra or {})}.items():
            self.send_header(name, value)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: Any) -> None:
        """There is no console to write to."""


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, port: int, data: Path | None = None) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.port = self.server_address[1]
        self.address = f"http://127.0.0.1:{self.port}/"
        self.key = secrets.token_urlsafe(32)
        self.hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        self.service = Service(data)
        self.api = Api(self.service, self.note_error)
        self.files = files()
        self.touched = time.monotonic()

    def server_bind(self) -> None:
        """Takes the port for this program alone. Leaves out the name lookup of the base class,
        which can take seconds."""
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def verify_request(self, _request: Any, client_address: Any) -> bool:
        """Other users of this PC are turned away before they can ask anything."""
        return loopback.caller_is_me(client_address[1], self.server_address[1])

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Broken connections are normal, everything else goes into the log."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            self.note_error(traceback.format_exc())

    def note_error(self, text: str) -> None:
        path = self.service.data / "error.log"
        mode = "w" if path.is_file() and path.stat().st_size > MAX_LOG else "a"
        with path.open(mode, encoding="utf-8") as log:
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}\n")

    def stop_when_idle(self) -> None:
        while True:
            time.sleep(60)
            quiet = time.monotonic() - self.touched > IDLE_MINUTES * 60
            if quiet and not self.api.busy():
                self.shutdown()
                return


def running_at(port: int) -> bool:
    """Does a Ruhepuls of this user answer here? Somebody else's program is never trusted."""
    if not loopback.listener_is_me(port):
        return False
    try:
        with urlopen(f"http://127.0.0.1:{port}/ping", timeout=2) as answer:
            return answer.read() == APP_ID.encode()
    except (URLError, OSError):
        return False


def open_server(data: Path | None = None) -> Server:
    """A server on the first free port."""
    for port in PORTS:
        try:
            return Server(port, data)
        except OSError:
            continue
    return Server(0, data)


def serve(show: bool = True) -> int:
    """Starts the program or, if it is running already, only opens its window."""
    from . import window

    running = next(filter(running_at, PORTS), None)
    if running:
        if show:
            window.open_window(f"http://127.0.0.1:{running}/")
        return 0
    server = open_server()
    threading.Thread(target=server.api.prepare, daemon=True).start()
    threading.Thread(target=server.stop_when_idle, daemon=True).start()
    if show:
        window.open_window(server.address)
    server.serve_forever()
    return 0
