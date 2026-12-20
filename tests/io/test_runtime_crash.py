"""io/runtime: anything that raises after start-up begins drains what was started and exits EXIT_CRASH (70).

Each SSH session runs `sleep 300` through tests/io/fakes/ssh, so no test reaches a board; the camera's stand-in for
FFmpeg is a `sleep 300` child too. A child still alive after main() returns is a leak, checked by PID.
"""

import asyncio
import logging
import os
import socket
from pathlib import Path

import pytest

from tests.io.helpers import CountingNotifier, FakeCore
from topst_nav import cli
from topst_nav.core.state import CaptureStarted
from topst_nav.io import http as http_mod
from topst_nav.io import runtime as runtime_mod
from topst_nav.io.boards import TcpBoards
from topst_nav.io.http import ViewServer
from topst_nav.io.launch import BoardLaunch, SshLauncher
from topst_nav.io.nats import ChildPublisher, NatsFeed
from topst_nav.io.runtime import EXIT_CRASH, Io, Reducer, Runtime
from topst_nav.replay.boards import FakeBoards
from topst_nav.replay.camera import FakeCamera
from topst_nav.replay.nats import RecordingPublisher
from topst_nav.replay.scenarios import Scenario

FAKE_SSH = str(Path(__file__).resolve().parent / "fakes" / "ssh")


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class SpyLauncher(SshLauncher):
    def __init__(self) -> None:
        super().__init__([BoardLaunch("aig", "x", ("sleep", "300"))], ssh=FAKE_SSH)
        self.closed = 0

    async def close(self) -> None:
        self.closed += 1
        await super().close()


class ChildCamera(FakeCamera):
    """FakeCamera frames, with a `sleep 300` child standing in for FFmpeg while capture is open."""

    def __init__(self) -> None:
        super().__init__(Scenario.CLEAR, period_s=0.005)
        self.proc: asyncio.subprocess.Process | None = None
        self.closed = 0

    async def jpegs(self):
        self.proc = await asyncio.create_subprocess_exec("sleep", "300")
        async for item in super().jpegs():
            yield item

    async def close(self) -> None:
        self.closed += 1
        if self.proc is not None and self.proc.returncode is None:
            self.proc.terminate()
            await self.proc.wait()


def run_main(rt: Runtime, *children) -> int:
    """rt.main(); every child left behind is killed afterwards so a failing test leaks nothing."""
    try:
        return asyncio.run(rt.main())
    finally:
        for pid in children_pids(*children):
            if alive(pid):
                os.kill(pid, 9)


def children_pids(launcher: SshLauncher, camera: ChildCamera | None = None) -> list[int]:
    pids = list(launcher.pids.values())
    if camera is not None and camera.proc is not None:
        pids.append(camera.proc.pid)
    return pids


def make(*, boards=None, publisher=None, reducer=None, camera=None):
    launcher = SpyLauncher()
    camera = camera or ChildCamera()
    io = Io(
        camera=camera,
        boards=boards or FakeBoards(Scenario.CLEAR),
        http=ViewServer("127.0.0.1", 0),
        notify=CountingNotifier(),
        publisher=publisher,
        launcher=launcher,
    )
    rt = Runtime(io, reducer=reducer or FakeCore().reducer(), handle_signals=False, board_connect_s=60)
    return io, rt, launcher, camera


def test_a_missing_publisher_binary_exits_70_and_closes_both_ssh_sessions(tmp_path, caplog):
    publisher = ChildPublisher("nats://127.0.0.1:1", binary=tmp_path / "no-such-publisher")
    io, rt, launcher, camera = make(publisher=publisher)
    with caplog.at_level(logging.ERROR, logger=runtime_mod.__name__):
        status = run_main(rt, launcher, camera)
    assert status == EXIT_CRASH
    pids = children_pids(launcher)
    assert pids, "the SSH session started before the publisher"
    assert launcher.closed == 1
    assert not any(alive(p) for p in pids)
    crashes = [r for r in caplog.records if r.exc_info and r.exc_info[0] is FileNotFoundError]
    assert len(crashes) == 1  # the exception, with its traceback, logged once


def test_b_board_port_taken_exits_70_and_starts_no_ssh():
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen()
    try:
        boards = TcpBoards({"aig": "127.0.0.1", "d3": "::1"}, host="127.0.0.1", port=blocker.getsockname()[1])
        io, rt, launcher, camera = make(boards=boards)
        status = run_main(rt, launcher, camera)
    finally:
        blocker.close()
    assert status == EXIT_CRASH
    assert launcher.pids == {}  # the listener opens before any board is launched
    assert camera.proc is None


def test_c_a_bug_in_step_exits_70_and_stops_ffmpeg_and_ssh():
    core = FakeCore()

    def bad_step(s, e, now, b):
        if isinstance(e, CaptureStarted):
            raise RuntimeError("bug in step")
        return core.step(s, e, now, b)

    io, rt, launcher, camera = make(reducer=Reducer(init=core.init, step=bad_step, view=core.view))
    status = run_main(rt, launcher, camera)
    assert status == EXIT_CRASH
    pids = children_pids(launcher, camera)
    assert camera.proc is not None and len(pids) == 2
    assert camera.closed == 1 and launcher.closed == 1
    assert not any(alive(p) for p in pids)


class RaisingBoards(FakeBoards):
    async def close(self) -> None:
        raise RuntimeError("close failed")


def test_a_close_that_raises_does_not_skip_the_rest_of_the_drain():
    core = FakeCore()

    def bad_step(s, e, now, b):
        if isinstance(e, CaptureStarted):
            raise RuntimeError("bug in step")
        return core.step(s, e, now, b)

    io, rt, launcher, camera = make(
        boards=RaisingBoards(Scenario.CLEAR), reducer=Reducer(init=core.init, step=bad_step, view=core.view)
    )
    status = run_main(rt, launcher, camera)
    assert status == EXIT_CRASH
    assert camera.closed == 1 and launcher.closed == 1
    assert not any(alive(p) for p in children_pids(launcher, camera))


def test_cli_run_maps_a_start_up_failure_before_the_runtime_to_70(monkeypatch):
    def taken(*a, **kw):
        raise OSError(48, "Address already in use")

    def never(*a, **kw):
        raise AssertionError("the runtime must not start")

    monkeypatch.setattr(http_mod, "ViewServer", taken)
    monkeypatch.setattr(runtime_mod, "run", never)
    argv = ["run", "--port", "0", "--aig-addr", "127.0.0.1", "--d3-addr", "::1", "--ssh", FAKE_SSH]
    assert cli.main(argv) == EXIT_CRASH


async def _raises(*a, **kw) -> None:
    await asyncio.sleep(0.05)
    raise RuntimeError("bug in a background task")


@pytest.mark.parametrize(
    "owner, name",
    [(NatsFeed, "run"), (Runtime, "_ticks"), (Runtime, "_start_capture"), (Runtime, "_connect_deadline")],
    ids=["nats-feed", "ticks", "capture-start", "connect-deadline"],
)
def test_a_crash_in_a_background_task_exits_70_and_stops_every_child(owner, name, monkeypatch, caplog):
    monkeypatch.setattr(owner, name, _raises)
    publisher = RecordingPublisher()
    io, rt, launcher, camera = make(publisher=publisher)
    try:
        with caplog.at_level(logging.ERROR, logger=runtime_mod.__name__):
            status = asyncio.run(asyncio.wait_for(rt.main(), 10))  # a swallowed crash runs forever: fail, not hang
    finally:
        pids = children_pids(launcher, camera)
        for pid in pids:
            if alive(pid):
                os.kill(pid, 9)
    assert status == EXIT_CRASH
    assert camera.proc is not None and len(pids) == 2
    assert not any(alive(p) for p in pids)
    assert publisher.killed and not publisher.closed  # the crash path: no clean publisher close
    crashes = [r for r in caplog.records if r.exc_info and r.exc_info[0] is RuntimeError]
    assert len(crashes) == 1  # the exception, with its traceback, logged once
