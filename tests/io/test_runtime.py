"""io/runtime with a fake step(): start-up order, effects, Exit 0 and 1, the drain, and the crash path."""

import asyncio

from tests.io.helpers import CountingNotifier, FakeCore, http, wait_until
from topst_nav.core.state import (
    BoardReplied,
    CaptureEnded,
    CaptureStarted,
    CommandReceived,
    FrameCaptured,
    Restart,
    Tick,
)
from topst_nav.io.http import ViewServer
from topst_nav.io.runtime import EXIT_CRASH, Io, Runtime
from topst_nav.replay.boards import FakeBoards
from topst_nav.replay.camera import FakeCamera
from topst_nav.replay.nats import RecordingPublisher
from topst_nav.replay.scenarios import Scenario
from topst_nav.replay.video import NullVideo
from topst_nav.proto import crosswalk_pb2 as pb


class GatedBoards(FakeBoards):
    """FakeBoards whose connections open only when the test says so."""

    def __init__(self, scenario=Scenario.CLEAR):
        super().__init__(scenario)
        self.gate = asyncio.Event()
        self.lost = None

    async def open(self, on_reply, on_lost):
        await super().open(on_reply, on_lost)
        self.lost = on_lost

    async def connected(self):
        await self.gate.wait()


class EndingCamera(FakeCamera):
    def __init__(self, frames: int):
        super().__init__(Scenario.CLEAR, period_s=0.005)
        self.frames = frames

    async def jpegs(self):
        n = 0
        async for item in super().jpegs():
            if n == self.frames:
                return
            yield item
            n += 1


def make(core, *, camera=None, boards=None, publisher=None, video=None, notify=None):
    io = Io(
        camera=camera or FakeCamera(Scenario.CLEAR, period_s=0.005),
        boards=boards or FakeBoards(Scenario.CLEAR),
        http=ViewServer("127.0.0.1", 0),
        notify=notify or CountingNotifier(),
        video=video,
        publisher=publisher if publisher is not None else RecordingPublisher(),
    )
    rt = Runtime(io, reducer=core.reducer(), nats_period_s=0.02, handle_signals=False)
    return io, rt


def test_capture_starts_only_after_first_jpeg_and_both_boards():
    core = FakeCore()
    boards = GatedBoards()
    io, rt = make(core, boards=boards)

    async def drive():
        task = asyncio.create_task(rt.main())
        await wait_until(lambda: len(core.of_type(FrameCaptured)) >= 3)
        assert core.of_type(CaptureStarted) == []
        assert boards.requests == 0  # no SendToBoards before a board is connected
        boards.gate.set()
        await wait_until(lambda: core.of_type(CaptureStarted) and boards.requests > 0)
        boards.lost("test over")
        return await task

    assert asyncio.run(drive()) == EXIT_CRASH
    first_frame = next(i for i, e in enumerate(core.events) if isinstance(e, FrameCaptured))
    started = next(i for i, e in enumerate(core.events) if isinstance(e, CaptureStarted))
    assert first_frame < started


def test_restart_replies_ok_exits_0_and_closes_the_publisher():
    core = FakeCore()
    pub = RecordingPublisher()
    io, rt = make(core, publisher=pub)

    async def drive():
        task = asyncio.create_task(rt.main())
        await wait_until(lambda: len(core.of_type(BoardReplied)) >= 4)
        reply = await asyncio.to_thread(http, io.http.port, "POST", "/command", b'{"kind":"restart"}')
        status = await task
        return reply, status

    reply, status = asyncio.run(drive())
    assert reply == (200, {"result": "ok"})
    assert status == 0
    assert pub.closed and not pub.killed
    # After Exit the shell feeds no more events to step().
    assert isinstance(core.events[-1], CommandReceived) and core.events[-1].command == Restart()
    assert rt.steps == len(core.events)


def test_bad_command_never_reaches_step():
    core = FakeCore()
    io, rt = make(core)

    async def drive():
        task = asyncio.create_task(rt.main())
        await wait_until(lambda: core.of_type(CaptureStarted))
        bad = await asyncio.to_thread(http, io.http.port, "POST", "/command", b'{"kind":"stop"}')
        await asyncio.to_thread(http, io.http.port, "POST", "/command", b'{"kind":"restart"}')
        await task
        return bad

    assert asyncio.run(drive())[0] == 400
    assert len(core.of_type(CommandReceived)) == 1


def test_capture_end_exits_1():
    core = FakeCore()
    pub = RecordingPublisher()
    io, rt = make(core, camera=EndingCamera(frames=10), publisher=pub)
    assert asyncio.run(rt.main()) == 1
    assert isinstance(core.events[-1], CaptureEnded)
    assert pub.closed


def test_board_loss_is_the_crash_path():
    core = FakeCore()
    boards = GatedBoards()
    pub = RecordingPublisher()
    io, rt = make(core, boards=boards, publisher=pub)

    async def drive():
        task = asyncio.create_task(rt.main())
        boards.gate.set()
        await wait_until(lambda: core.of_type(CaptureStarted))
        boards.lost("d3 closed its connection")
        return await task

    assert asyncio.run(drive()) == EXIT_CRASH
    assert pub.killed and not pub.closed
    assert core.of_type(CaptureEnded) == [] and core.of_type(CommandReceived) == []


def test_publisher_exiting_with_stdin_open_is_the_crash_path():
    core = FakeCore()
    pub = RecordingPublisher()
    io, rt = make(core, publisher=pub)

    async def drive():
        task = asyncio.create_task(rt.main())
        await wait_until(lambda: core.of_type(CaptureStarted))
        pub.exit_on_its_own(69)
        return await task

    assert asyncio.run(drive()) == EXIT_CRASH


def test_effects_reach_boards_video_notify_view_and_nats():
    core = FakeCore()
    pub, video, notify = RecordingPublisher(), NullVideo(), CountingNotifier()
    io, rt = make(core, publisher=pub, video=video, notify=notify)

    async def drive():
        task = asyncio.create_task(rt.main())
        await wait_until(lambda: len(pub.frames) >= 3 and video.frames >= 3)
        view = await asyncio.to_thread(http, io.http.port, "GET", "/view")
        await asyncio.to_thread(http, io.http.port, "POST", "/command", b'{"kind":"restart"}')
        await task
        return view

    status, view = asyncio.run(drive())
    assert status == 200 and view["capture"] == "LIVE" and view["session_id"] == rt.session
    assert notify.sent[0] == b"READY=1" and notify.sent.count(b"READY=1") == 1
    assert notify.sent.count(b"WATCHDOG=1") == video.frames  # one ping per drawn frame
    seqs = [pb.GridState.FromString(f).frame_seq for f in pub.frames]
    assert seqs == sorted(set(seqs))  # only new seqs, rising
    assert all(pb.GridState.FromString(f).session_id == rt.session for f in pub.frames)
    assert core.of_type(Tick)  # the shell feeds Ticks


def test_each_process_mints_a_new_session():
    core = FakeCore()
    _, rt1 = make(core)
    _, rt2 = make(core)
    assert rt1.session != rt2.session and len(rt1.session) == 32
    rt1.io.http.close()
    rt2.io.http.close()
