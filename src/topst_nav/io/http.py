# OWNER: P4
"""GET /view and POST /command without a new dependency (design doc: Pi160 › Worker › HTTP without a new dependency).

A ThreadingHTTPServer in its own thread; its handlers never touch NavState. GET serves the newest
immutable ViewState. POST submits the one command and answers once step() decides it. Only loopback
and the allowed addresses (the Server's Tailscale IP) are served; every other source is refused.
"""

from __future__ import annotations

import ipaddress
import json
import threading
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ..core.protocol import (
    COMMAND_KIND_RESTART,
    COMMAND_REJECT_BAD_COMMAND,
    COMMAND_RESULT_OK,
    COMMAND_RESULT_REJECTED,
)
from ..core.state import ReplyCommand, Restart, ViewState

MAX_BODY = 1024
OK_BODY = json.dumps({"result": COMMAND_RESULT_OK}, separators=(",", ":")).encode()
BAD_COMMAND_BODY = json.dumps(
    {"result": COMMAND_RESULT_REJECTED, "reason": COMMAND_REJECT_BAD_COMMAND}, separators=(",", ":")
).encode()

# Submit one command and block until step() answers it: the ReplyCommand, or None when the worker no longer
# takes commands (it is exiting). `written` is set once the HTTP reply is on the wire, for the drain.
Submit = Callable[[Restart, threading.Event], ReplyCommand | None]


def parse_command(body: bytes) -> Restart | None:
    """Exactly {"kind":"restart"} is Restart; any other body is None (400, never reaching step())."""
    try:
        obj = json.loads(body)
    except ValueError:
        return None
    return Restart() if obj == {"kind": COMMAND_KIND_RESTART} else None


def source_allowed(host: str, allow: frozenset[str]) -> bool:
    """Loopback, or an address in `allow` (the Server's Tailscale IP on Pi160); refuse every other source."""
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback or str(ip) in allow


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    owner: ViewServer

    def verify_request(self, request, client_address) -> bool:  # type: ignore[override]
        return source_allowed(client_address[0], self.owner.allow)


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass

    def _reply(self, status: HTTPStatus, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()

    def do_GET(self) -> None:
        if self.path != "/view":
            self._reply(HTTPStatus.NOT_FOUND, b'{"result":"not_found"}')
            return
        view = self.server.owner.latest
        if view is None:
            self._reply(HTTPStatus.SERVICE_UNAVAILABLE, b'{"result":"starting"}')
            return
        self._reply(HTTPStatus.OK, view.to_json().encode())

    def do_POST(self) -> None:
        if self.path != "/command":
            self._reply(HTTPStatus.NOT_FOUND, b'{"result":"not_found"}')
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.close_connection = True
            self._reply(HTTPStatus.BAD_REQUEST, BAD_COMMAND_BODY)
            return
        command = parse_command(self.rfile.read(length))
        if command is None:
            self._reply(HTTPStatus.BAD_REQUEST, BAD_COMMAND_BODY)
            return
        written = threading.Event()
        try:
            submit = self.server.owner.submit
            result = None if submit is None else submit(command, written)
            if result is None:
                self._reply(HTTPStatus.SERVICE_UNAVAILABLE, b'{"result":"exiting"}')
            else:
                self._reply(HTTPStatus.OK, OK_BODY)
        finally:
            written.set()


class ViewServer:
    """Binds at construction, so the port is open before READY=1."""

    def __init__(self, host: str, port: int, allow: frozenset[str] = frozenset()) -> None:
        self.allow = allow
        self.latest: ViewState | None = None  # replaced whole on each PublishView; never mutated
        self.submit: Submit | None = None
        self._httpd = _Server((host, port), _Handler)
        self._httpd.owner = self
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return self._httpd.server_address[1]

    def publish(self, view: ViewState) -> None:
        self.latest = view

    def start(self, submit: Submit) -> None:
        self.submit = submit
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="http", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self.submit = None
        if self._thread is not None:
            self._httpd.shutdown()
            self._thread.join()
        self._httpd.server_close()
