"""io/http: GET /view, POST /command parsing, and the source filter (Worker › HTTP without a new dependency)."""

import json
import threading

import pytest

from tests.conftest import VIEW
from tests.io.helpers import SESSION, FakeState, http, view_of
from topst_nav.core.state import ReplyCommand, Restart
from topst_nav.io.http import ViewServer, parse_command, source_allowed


@pytest.mark.parametrize(
    "body, ok",
    [
        (b'{"kind":"restart"}', True),
        (b'{ "kind" : "restart" }', True),
        (b'{"kind":"Restart"}', False),
        (b'{"kind":"restart","x":1}', False),
        (b'{"kind":"stop"}', False),
        (b'["restart"]', False),
        (b"", False),
        (b"restart", False),
        (b'{"kind":null}', False),
    ],
)
def test_parse_command(body, ok):
    assert (parse_command(body) == Restart()) is ok


@pytest.mark.parametrize(
    "host, allowed",
    [
        ("127.0.0.1", True),
        ("127.1.2.3", True),
        ("::1", True),
        ("::ffff:127.0.0.1", True),
        ("100.64.0.9", True),  # in the allow list (the Server's Tailscale IP)
        ("100.64.0.10", False),
        ("192.168.1.20", False),
        ("0.0.0.0", False),
        ("not-an-ip", False),
    ],
)
def test_source_filter(host, allowed):
    assert source_allowed(host, frozenset({"100.64.0.9"})) is allowed


@pytest.fixture
def server():
    srv = ViewServer("127.0.0.1", 0, allow=frozenset({"100.64.0.9"}))
    calls = []

    def submit(command, written):
        calls.append(command)
        return ReplyCommand()

    srv.start(submit)
    srv.calls = calls
    yield srv
    srv.close()


def test_get_view_serves_the_newest_view_json(server):
    view = view_of(FakeState(SESSION))
    server.publish(view)
    status, body = http(server.port, "GET", "/view")
    assert status == 200 and body == json.loads(view.to_json())
    assert body == json.loads((VIEW / "starting.json").read_text())
    assert body["path"] == [] and body["motion_clearance"] is None


def test_restart_replies_ok(server):
    assert http(server.port, "POST", "/command", b'{"kind":"restart"}') == (200, {"result": "ok"})
    assert server.calls == [Restart()]


@pytest.mark.parametrize("body", [b'{"kind":"stop"}', b"{}", b"x" * 2000])
def test_any_other_body_is_bad_command_and_never_submitted(server, body):
    assert http(server.port, "POST", "/command", body) == (400, {"result": "rejected", "reason": "BAD_COMMAND"})
    assert server.calls == []


def test_written_is_set_after_the_reply(server):
    seen = []

    def submit(command, written):
        seen.append(written)
        return ReplyCommand()

    server.submit = submit
    http(server.port, "POST", "/command", b'{"kind":"restart"}')
    assert seen and seen[0].is_set()


def test_other_sources_are_refused_at_accept(server):
    httpd = server._httpd
    assert httpd.verify_request(None, ("127.0.0.1", 5000))
    assert httpd.verify_request(None, ("100.64.0.9", 5000))
    assert not httpd.verify_request(None, ("192.168.1.20", 5000))
    assert not httpd.verify_request(None, ("100.64.0.10", 5000))


def test_exiting_worker_answers_503(server):
    server.submit = lambda command, written: None
    status, body = http(server.port, "POST", "/command", b'{"kind":"restart"}')
    assert status == 503


def test_handlers_run_off_the_loop_thread(server):
    threads = []

    def submit(command, written):
        threads.append(threading.current_thread().name)
        return ReplyCommand()

    server.submit = submit
    http(server.port, "POST", "/command", b'{"kind":"restart"}')
    assert threads and threads[0] != threading.main_thread().name
