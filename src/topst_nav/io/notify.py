# OWNER: P4
"""sd_notify through the standard-library socket module (design doc: Pi160 › Service › Liveness).

READY=1 once, when the ports are open; WATCHDOG=1 on each Watchdog effect. With no NOTIFY_SOCKET set
(the worker run by hand, or replay) every write is skipped.
"""

from __future__ import annotations

import os
import socket

READY = b"READY=1"
WATCHDOG = b"WATCHDOG=1"


class Notifier:
    def __init__(self, path: str | None = None) -> None:
        path = os.environ.get("NOTIFY_SOCKET") if path is None else path
        self._addr = None if not path else ("\0" + path[1:] if path.startswith("@") else path)
        self._sock = None if self._addr is None else socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self._ready_sent = False

    def _send(self, message: bytes) -> None:
        if self._sock is not None:
            self._sock.sendto(message, self._addr)

    def ready(self) -> None:
        if not self._ready_sent:
            self._ready_sent = True
            self._send(READY)

    def watchdog(self) -> None:
        self._send(WATCHDOG)

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
