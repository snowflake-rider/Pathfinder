"""The SSH launch of both boards, simulated (design doc: Boards › Launch; Pi160 › Service › Children).

Every session runs through tests/io/fakes/ssh, which drops the destination and runs the remote command here, so
the real D3-G zipapp and the real AI-G stub worker dial the worker on loopback. No test reaches a real board.
AI-G dials 127.0.0.1 and D3-G ::1: TcpBoards admits each board by its source address, and this Server has two
loopback addresses, one per family (the C worker takes IPv4 only).
"""

import asyncio
import logging
import os
import shlex
import socket
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from tests.conftest import REPO, WIRE
from tests.fixtures.wire import make_wire
from tests.io.helpers import CountingNotifier, FakeCore, http, wait_until
from topst_nav import cli
from topst_nav.core import protocol as P
from topst_nav.core.floor import FloorReference
from topst_nav.core.state import BoardReplied, CaptureStarted
from topst_nav.io import launch as L
from topst_nav.io.boards import TcpBoards
from topst_nav.io.http import ViewServer
from topst_nav.io.runtime import EXIT_CRASH, Io, Runtime
from topst_nav.replay.camera import FakeCamera
from topst_nav.replay.scenarios import Scenario

FAKE_SSH = str(Path(__file__).resolve().parent / "fakes" / "ssh")
AIG_BUILD = REPO / "boards" / "aig"
LOOPBACK = ["127.0.0.1", "::1"]


@pytest.fixture(scope="module")
def aig_stub() -> str:
    """The AI-G C worker with the stub detector, built by its own Makefile."""
    out = subprocess.run(["make", "-C", str(AIG_BUILD)], capture_output=True, text=True)
    stub = AIG_BUILD / "build" / "aig_worker_stub"
    if out.returncode != 0 or not stub.exists():
        pytest.skip(f"AI-G-real: `make -C boards/aig` did not build {stub}: {out.stderr.strip()[-300:]}")
    return str(stub)


@pytest.fixture(scope="module")
def reference() -> bytes:
    """R for the golden frame without its block, as tests/boards/test_d3g_worker.py builds it."""
    image = np.full((P.FRAME_HEIGHT, P.FRAME_WIDTH, 3), 150, np.uint8)
    x1, y1, x2, y2 = make_wire.WALL
    image[y1 : y2 + 1, x1 : x2 + 1] = 40
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert ok
    return FloorReference(cv2.cvtColor(cv2.imdecode(buf, P.DECODE_FLAGS), cv2.COLOR_BGR2GRAY)).to_bytes()


def free_port() -> int:
    """A port free on both loopback addresses."""
    for _ in range(50):
        with socket.socket(socket.AF_INET6) as six:
            six.bind(("::1", 0))
            port = six.getsockname()[1]
            with socket.socket() as four:
                try:
                    four.bind(("127.0.0.1", port))
                except OSError:
                    continue
            return port
    raise RuntimeError("no port free on both loopback addresses")


def d3(port: int, ref: bytes | None) -> L.BoardLaunch:
    return L.d3_launch(L.D3_TARGET, "::1", port, ref, python=sys.executable)


def aig(port: int, stub: str) -> L.BoardLaunch:
    return L.aig_launch(L.AIG_TARGET, "127.0.0.1", port, worker=stub)


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def runtime(port: int, launches, **kw) -> tuple[Runtime, FakeCore, L.SshLauncher]:
    core, launcher = FakeCore(), L.SshLauncher(launches, ssh=FAKE_SSH)
    io = Io(
        camera=FakeCamera(Scenario.CLEAR, period_s=0.02),
        boards=TcpBoards({"aig": "127.0.0.1", "d3": "::1"}, host=LOOPBACK, port=port),
        http=ViewServer("127.0.0.1", 0),
        notify=CountingNotifier(),
        launcher=launcher,
    )
    return Runtime(io, reducer=core.reducer(), handle_signals=False, **kw), core, launcher


# ---- argv


def test_argv_for_both_boards(reference):
    a = L.aig_launch("topst@topst-ai-g", "192.168.0.50", 37482)
    assert a.argv() == [
        "ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oConnectTimeout=6",
        "-oServerAliveInterval=5", "-oServerAliveCountMax=2",
        "--", "topst@topst-ai-g", "exec ./aig_worker 192.168.0.50 37482",
    ]  # fmt: skip
    assert a.payload is None

    d = L.d3_launch("topst@topst-d3-g", "192.168.0.50", 37482, reference)
    argv = d.argv("/bin/fake-ssh")
    assert argv[0] == "/bin/fake-ssh" and argv[1:-2] == [*L.SSH_OPTIONS, "--"] and argv[-2] == "topst@topst-d3-g"
    remote = ["python3", "-I", "-c", L.D3_BOOT, "--host", "192.168.0.50", "--port", "37482"]
    assert shlex.split(argv[-1]) == ["exec", *remote]
    assert d.payload == L.build_zipapp(reference) != L.build_zipapp(None)


def test_run_flags_build_both_launches(tmp_path, reference):
    base = ["run", "--aig-addr", "192.168.0.11", "--d3-addr", "192.168.0.12"]
    missing = cli._launcher(cli._parser().parse_args(base + ["--reference", str(tmp_path / "none.bin")]))
    assert missing.ssh == "ssh"
    d3_remote = ("python3", "-I", "-c", L.D3_BOOT, "--host", "192.168.0.50", "--port", "37482")
    assert [x.argv()[-2:] for x in missing.launches] == [
        ["topst@topst-ai-g", "exec ./aig_worker 192.168.0.50 37482"],
        ["topst@topst-d3-g", "exec " + shlex.join(d3_remote)],
    ]
    assert missing.launches[1].payload == L.build_zipapp(None)  # no R: every D3-G reply is NO_REFERENCE

    r = tmp_path / "floor-reference.bin"
    r.write_bytes(reference)
    flags = ["--reference", str(r), "--ssh", FAKE_SSH, "--aig-ssh", "me@a", "--d3-ssh", "me@d"]
    flags += ["--pi160-addr", "10.0.0.1", "--board-port", "4000", "--aig-worker", "/opt/aig"]
    got = cli._launcher(cli._parser().parse_args(base + flags))
    assert got.ssh == FAKE_SSH
    assert got.launches[0].argv()[-2:] == ["me@a", "exec /opt/aig 10.0.0.1 4000"]
    assert got.launches[1].target == "me@d" and got.launches[1].remote[-4:] == ("--host", "10.0.0.1", "--port", "4000")
    assert got.launches[1].payload == L.build_zipapp(reference)


def test_a_reference_the_board_would_refuse_ships_none(tmp_path, caplog):
    bad = tmp_path / "bad.bin"
    bad.write_bytes(b"not a reference")
    assert L.read_reference(bad) is None and "refused" in caplog.text
    assert L.read_reference(tmp_path / "missing.bin") is None


# ---- the exchange over the launched sessions


@pytest.mark.parametrize("bundled", [True, False], ids=["with-R", "without-R"])
def test_zipapp_goes_down_d3_stdin_and_both_boards_answer_golden(aig_stub, reference, bundled, monkeypatch):
    monkeypatch.setenv("AIG_STUB_BOXES", str(WIRE / "aig_boxes_mixed.json"))  # the fake passes the env through
    port = free_port()
    seq, jpeg = make_wire.SEQ, (WIRE / "aig_request.bin").read_bytes()[P.HEADER_SIZE :]
    launcher = L.SshLauncher([aig(port, aig_stub), d3(port, reference if bundled else None)], ssh=FAKE_SSH)
    boards = TcpBoards({"aig": "127.0.0.1", "d3": "::1"}, host=LOOPBACK, port=port)
    replies: list[BoardReplied] = []
    lost: list[str] = []

    async def drive() -> float:
        await boards.open(replies.append, lost.append)
        start = time.monotonic()
        await launcher.start(lost.append)
        try:
            await asyncio.wait_for(boards.connected(), L.BOARD_CONNECT_DEADLINE_S)
            connected_s = time.monotonic() - start
            boards.send(seq, jpeg)
            await wait_until(lambda: len(replies) == 2, 20)
        finally:
            await boards.close()
            await launcher.close()
        return connected_s

    connected_s = asyncio.run(drive())
    assert connected_s < L.BOARD_CONNECT_DEADLINE_S
    by_board = {r.board: r.raw for r in replies}
    golden = "d3_reply_ok.jsonl" if bundled else "d3_reply_no_reference.jsonl"
    assert by_board["d3"] + b"\n" == (WIRE / golden).read_bytes()
    assert by_board["aig"] + b"\n" == (WIRE / "aig_reply_golden.jsonl").read_bytes()
    assert lost == []
    assert launcher.statuses == {"aig": 0, "d3": 0}  # each board saw EOF and exited on its own
    assert all(gone(pid) for pid in launcher.pids.values())


def test_worker_exit_closes_both_sessions_and_leaves_no_process(aig_stub, reference):
    port = free_port()
    rt, core, launcher = runtime(port, [aig(port, aig_stub), d3(port, reference)])

    async def drive() -> int:
        task = asyncio.create_task(rt.main())
        await wait_until(lambda: len(core.of_type(BoardReplied)) >= 4, 20)
        reply = await asyncio.to_thread(http, rt.io.http.port, "POST", "/command", b'{"kind":"restart"}')
        assert reply == (200, {"result": "ok"})
        return await task

    assert asyncio.run(drive()) == 0
    assert core.of_type(CaptureStarted)
    pids = launcher.pids
    assert set(pids) == {"aig", "d3"} and all(gone(pid) for pid in pids.values())
    assert launcher.statuses == {"aig": 0, "d3": 0}  # ended on EOF, not by a signal


def test_a_board_that_never_connects_is_the_crash_path(reference, caplog):
    caplog.set_level(logging.INFO)
    port = free_port()
    silent = L.BoardLaunch("aig", L.AIG_TARGET, ("sleep", "60"))  # the session runs, the board never dials back
    rt, core, launcher = runtime(port, [silent, d3(port, reference)], board_connect_s=3.0)
    start = time.monotonic()
    assert asyncio.run(rt.main()) == EXIT_CRASH
    assert 3.0 <= time.monotonic() - start < 3.0 + L.SSH_CLOSE_GRACE_S + L.SSH_KILL_GRACE_S + 2
    assert "both boards not connected within 3 s" in caplog.text
    assert core.of_type(CaptureStarted) == []
    assert all(gone(pid) for pid in launcher.pids.values())
    assert launcher.statuses["aig"] < 0  # sleep got SIGTERM; D3-G saw EOF
    assert launcher.statuses["d3"] == 0


def test_an_ssh_session_that_exits_is_the_crash_path_with_its_stderr_logged(reference, caplog):
    caplog.set_level(logging.INFO)
    port = free_port()
    failing = L.BoardLaunch("aig", L.AIG_TARGET, ("sh", "-c", "echo 'detector_open: no model' >&2; exit 3"))
    rt, _, launcher = runtime(port, [failing, d3(port, reference)])
    assert asyncio.run(rt.main()) == EXIT_CRASH
    assert "aig: detector_open: no model" in caplog.text
    assert "worker stops: aig ssh exited 3" in caplog.text
    assert all(gone(pid) for pid in launcher.pids.values())


def test_a_missing_ssh_executable_is_the_crash_path(tmp_path, caplog):
    port = free_port()
    rt, _, launcher = runtime(port, [L.BoardLaunch("aig", L.AIG_TARGET, ("true",))])
    launcher.ssh = str(tmp_path / "no-ssh")
    assert asyncio.run(rt.main()) == EXIT_CRASH
    assert "aig ssh did not start" in caplog.text


def test_replay_never_runs_ssh(tmp_path):
    """`topst replay` with an ssh on PATH that leaves a mark if anything runs it."""
    bin_dir, mark = tmp_path / "bin", tmp_path / "ssh-ran"
    bin_dir.mkdir()
    (bin_dir / "ssh").write_text(f"#!/bin/sh\ntouch {shlex.quote(str(mark))}\nexit 255\n")
    (bin_dir / "ssh").chmod(0o755)
    port = free_port()
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    proc = subprocess.Popen(
        [sys.executable, "-I", "-m", "topst_nav", "replay", "--port", str(port)],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        end = time.monotonic() + 30
        while True:
            try:
                status, view = http(port, "GET", "/view")
                if status == 200 and view["capture"] == "LIVE" and view["seq"] is not None:
                    break
            except OSError:
                pass
            assert time.monotonic() < end and proc.poll() is None, "replay did not go LIVE"
            time.sleep(0.1)
        assert http(port, "POST", "/command", b'{"kind":"restart"}') == (200, {"result": "ok"})
        assert proc.wait(timeout=15) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert not mark.exists()
