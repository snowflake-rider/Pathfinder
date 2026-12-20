"""io/runtime: the drain ends within DRAIN_BOUND_S, under WatchdogSec, even when every child ignores the polite way out.

Nothing pings the watchdog during the drain, so a stuck drain is still caught by systemd; a drain that is only slow
must end on its own first. The stand-ins ignore SIGTERM (`trap '' TERM`, which `exec sleep` keeps), so only SIGKILL
ends them. A child still alive after main() returns is a leak, checked by PID.
"""

import asyncio
import os
import signal
import time
from pathlib import Path

from tests.io.helpers import GREY_JPEG, CountingNotifier, FakeCore
from tests.io.test_runtime_crash import FAKE_SSH, alive
from topst_nav.core.state import CaptureStarted, Exit, ExitReason
from topst_nav.io import capture, launch, video
from topst_nav.io import runtime as runtime_mod
from topst_nav.io.capture import FfmpegCamera
from topst_nav.io.http import ViewServer
from topst_nav.io.launch import BoardLaunch, SshLauncher
from topst_nav.io.nats import ChildPublisher
from topst_nav.io.runtime import Io, Reducer, Runtime
from topst_nav.replay.boards import FakeBoards
from topst_nav.replay.scenarios import Scenario

UNIT = Path(__file__).resolve().parents[2] / "deploy" / "topst-nav.service"
IGNORE_TERM = "trap '' TERM; exec sleep 300"


def watchdog_sec() -> float:
    line = next(x for x in UNIT.read_text().splitlines() if x.startswith("WatchdogSec="))
    return float(line.partition("=")[2])


def test_the_drain_parts_fit_the_bound_and_the_bound_is_under_the_watchdog():
    from topst_nav.io import procs

    worst = (
        runtime_mod.REPLY_WRITTEN_S
        + runtime_mod.PUBLISHER_CLOSE_S + procs.KILL_REAP_S
        + video.CLOSE_WAIT_S
        + launch.SSH_CLOSE_BOUND_S
        + capture.CAMERA_CLOSE_BOUND_S
        + runtime_mod.HTTP_CLOSE_S
    )
    assert worst <= runtime_mod.DRAIN_BOUND_S < watchdog_sec()


def stubborn_ffmpeg(tmp_path: Path, monkeypatch) -> None:
    """FFmpeg's stand-in sends one JPEG, then ignores SIGTERM. The BEV-CAM link exists, as udev makes it."""
    jpeg = tmp_path / "one.jpg"
    jpeg.write_bytes(GREY_JPEG)
    (tmp_path / "video-device").touch()
    (tmp_path / "bev-cam").symlink_to(tmp_path / "video-device")
    monkeypatch.setattr(capture, "BEV_CAM_DEVICE", str(tmp_path / "bev-cam"))
    monkeypatch.setattr(capture, "capture_command", lambda: ["/bin/sh", "-c", f"cat '{jpeg}'; {IGNORE_TERM}"])


class ExitOnLive:
    """FakeCore that ends the session with Exit(RESTART) at CaptureStarted, so the drain is the clean one."""

    def __init__(self) -> None:
        self.core = FakeCore()
        self.exit_at: float | None = None

    def step(self, s, e, now, b):
        if isinstance(e, CaptureStarted):
            self.exit_at = time.monotonic()
            return s, [Exit(ExitReason.RESTART)]
        return self.core.step(s, e, now, b)

    def reducer(self) -> Reducer:
        return Reducer(init=self.core.init, step=self.step, view=self.core.view)


def run_bounded(rt: Runtime, pids) -> int:
    """main() under an outer limit, so a drain that never ends fails the test instead of hanging it."""
    try:
        return asyncio.run(asyncio.wait_for(rt.main(), 2 * runtime_mod.DRAIN_BOUND_S))
    finally:
        for pid in pids():
            if alive(pid):
                os.kill(pid, signal.SIGKILL)


def test_an_ffmpeg_that_ignores_sigterm_is_killed_and_the_drain_ends_within_the_bound(tmp_path, monkeypatch):
    stubborn_ffmpeg(tmp_path, monkeypatch)
    camera, core = FfmpegCamera(), ExitOnLive()
    io = Io(camera=camera, boards=FakeBoards(Scenario.CLEAR), http=ViewServer("127.0.0.1", 0), notify=CountingNotifier())
    rt = Runtime(io, reducer=core.reducer(), handle_signals=False)

    status = run_bounded(rt, lambda: [camera._proc.pid] if camera._proc else [])
    drained_s = time.monotonic() - core.exit_at
    assert status == 0
    assert camera._proc.returncode == -signal.SIGKILL
    assert not alive(camera._proc.pid)
    assert drained_s < capture.CAMERA_CLOSE_BOUND_S + runtime_mod.HTTP_CLOSE_S + 0.5


def test_every_stubborn_child_at_once_is_killed_within_the_bound(tmp_path, monkeypatch):
    """The worst case: a publisher that never exits on stdin EOF, an SSH session and FFmpeg that ignore SIGTERM."""
    stubborn_ffmpeg(tmp_path, monkeypatch)
    publisher_bin = tmp_path / "publisher"
    publisher_bin.write_text(f"#!/bin/sh\n{IGNORE_TERM}\n")
    publisher_bin.chmod(0o755)
    camera, core = FfmpegCamera(), ExitOnLive()
    publisher = ChildPublisher("nats://127.0.0.1:1", binary=publisher_bin)
    launcher = SshLauncher([BoardLaunch("aig", "x", ("sh", "-c", IGNORE_TERM))], ssh=FAKE_SSH)
    io = Io(
        camera=camera,
        boards=FakeBoards(Scenario.CLEAR),
        http=ViewServer("127.0.0.1", 0),
        notify=CountingNotifier(),
        publisher=publisher,
        launcher=launcher,
    )
    rt = Runtime(io, reducer=core.reducer(), handle_signals=False, board_connect_s=60)

    def pids() -> list[int]:
        found = list(launcher.pids.values())
        found += [p.pid for p in (camera._proc, publisher._proc) if p is not None]
        return found

    status = run_bounded(rt, pids)
    drained_s = time.monotonic() - core.exit_at
    assert status == 0
    assert drained_s < runtime_mod.DRAIN_BOUND_S
    assert len(pids()) == 3 and not any(alive(p) for p in pids())
    assert camera._proc.returncode == publisher._proc.returncode == -signal.SIGKILL
    assert launcher.statuses == {"aig": -signal.SIGKILL}
