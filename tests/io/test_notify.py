"""io/notify: READY=1 once and WATCHDOG=1 on NOTIFY_SOCKET; nothing without it (Service › Liveness)."""

import socket
import tempfile
from pathlib import Path

from topst_nav.io.notify import Notifier


def test_ready_once_then_watchdog():
    # AF_UNIX paths are short on macOS, so the socket lives in a short temp dir.
    with tempfile.TemporaryDirectory(dir="/tmp") as d:
        path = str(Path(d) / "n.sock")
        sink = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        sink.bind(path)
        sink.settimeout(1)
        n = Notifier(path)
        n.ready()
        n.ready()
        n.watchdog()
        got = [sink.recv(64), sink.recv(64)]
        sink.setblocking(False)
        try:
            extra = sink.recv(64)
        except BlockingIOError:
            extra = None
        n.close()
        sink.close()
    assert got == [b"READY=1", b"WATCHDOG=1"] and extra is None


def test_without_notify_socket_every_write_is_skipped(monkeypatch):
    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    n = Notifier()
    n.ready()
    n.watchdog()
    n.close()


def test_abstract_socket_name(monkeypatch):
    monkeypatch.setenv("NOTIFY_SOCKET", "@topst/notify")
    assert Notifier()._addr == "\0topst/notify"
