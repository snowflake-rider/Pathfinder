# OWNER: P4
"""The event queue and the effect runner (design doc: Pi160 › Worker › Single-owner reducer, Session).

One asyncio loop. Every input becomes an Event on one queue; step() is the only reader, and this loop
runs each Effect it returns. Nothing here decides navigation. After Exit no event reaches step(): the
shell drains the HTTP reply and the publisher, then returns the exit status.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import signal
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from ..core import state as core
from ..core.budgets import DEFAULT_BUDGETS, Budgets
from ..core.ids import SessionId, parse_session_id
from ..core.state import (
    CaptureEnded,
    CaptureStarted,
    CommandReceived,
    Effect,
    Event,
    Exit,
    NavState,
    PublishFrame,
    PublishView,
    ReplyCommand,
    Restart,
    SendToBoards,
    Tick,
    ViewState,
    Watchdog,
)
from .boards import Boards
from .capture import Camera, capture_events
from .http import ViewServer
from .launch import BOARD_CONNECT_DEADLINE_S, SshLauncher
from .nats import NatsFeed, PublisherProcess
from .notify import Notifier
from .video import VideoSink

log = logging.getLogger(__name__)

EXIT_CRASH = 70  # EX_SOFTWARE: a board connection, a board SSH session or the publisher ended; systemd relaunches
# The whole drain ends within DRAIN_BOUND_S, under WatchdogSec=10. Nothing pings the watchdog during it, so a stuck
# drain is still caught. Each part has its own cap, and the caps sum to DRAIN_BOUND_S or less (tests/io/test_drain.py).
DRAIN_BOUND_S = 8.0
REPLY_WRITTEN_S = 0.5  # the HTTP reply to the Restart that ended the session
PUBLISHER_CLOSE_S = 1.5  # stdin closed, then SIGKILL; plus procs.KILL_REAP_S
HTTP_CLOSE_S = 0.5  # ThreadingHTTPServer.shutdown waits at most one poll interval
SUBMIT_WAIT_S = 10.0
CAPTURED_NS_KEPT = 64


@dataclass(frozen=True)
class Reducer:
    """core's three entry points; tests/io passes a fake."""

    init: Callable[[SessionId], NavState] = core.init
    step: Callable[[NavState, Event, int, Budgets], tuple[NavState, list[Effect]]] = core.step
    view: Callable[[NavState, int, Budgets], ViewState] = core.view


@dataclass
class Io:
    camera: Camera
    boards: Boards
    http: ViewServer
    notify: Notifier = field(default_factory=Notifier)
    video: VideoSink | None = None
    publisher: PublisherProcess | None = None  # io/nats runs only with one
    launcher: SshLauncher | None = None  # `run` only; replay never starts ssh


@dataclass
class _Command:
    event: CommandReceived
    reply: asyncio.Future[ReplyCommand]
    written: threading.Event  # set by the HTTP thread once the reply is on the wire


@dataclass(frozen=True)
class _Stop:
    """Not an Event: the loop ends without step(). A crash, or SIGTERM/SIGINT."""

    status: int
    why: str


Item = Event | _Command | _Stop


def new_session() -> SessionId:
    return parse_session_id(secrets.token_hex(16))


def run(io: Io, budgets: Budgets = DEFAULT_BUDGETS, reducer: Reducer = Reducer(), **kw) -> int:
    """Run one session to its end; return the process exit status."""
    return asyncio.run(Runtime(io, budgets, reducer, **kw).main())


class Runtime:
    def __init__(
        self,
        io: Io,
        budgets: Budgets = DEFAULT_BUDGETS,
        reducer: Reducer = Reducer(),
        *,
        clock: Callable[[], int] = time.monotonic_ns,
        session: SessionId | None = None,
        nats_period_s: float = 1.0,
        handle_signals: bool = True,
        board_connect_s: float = BOARD_CONNECT_DEADLINE_S,
    ) -> None:
        budgets.validate()
        self.io, self.b, self.reducer, self.clock = io, budgets, reducer, clock
        self.session = new_session() if session is None else session
        self.nats_period_s = nats_period_s
        self.handle_signals = handle_signals
        self.board_connect_s = board_connect_s
        self.latest: ViewState | None = None
        self.steps = 0  # events fed to step(); tests read it
        self._captured_ns: dict[int, int] = {}
        self._to_drain: list[threading.Event] = []
        self._open_commands: set[asyncio.Future[ReplyCommand]] = set()
        self._accepting = True

    # ---- inputs, all onto one queue

    def _put(self, item: Item) -> None:
        self._q.put_nowait(item)

    def _crash(self, why: str) -> None:
        self._put(_Stop(EXIT_CRASH, why))

    def _spawn(self, tasks: list[asyncio.Task[None]], name: str, work: Awaitable[None]) -> None:
        """A background task; an exception in it is a crash: logged once with its traceback, then EXIT_CRASH."""
        task = asyncio.ensure_future(work)
        task.set_name(name)
        task.add_done_callback(self._task_done)
        tasks.append(task)

    def _task_done(self, task: asyncio.Task[None]) -> None:
        if task.cancelled() or (error := task.exception()) is None:
            return
        log.error("%s crashed", task.get_name(), exc_info=error)
        self._crash(f"{task.get_name()} crashed: {error!r}")

    async def _capture(self, first_jpeg: asyncio.Event) -> None:
        try:
            async for event in capture_events(self.io.camera):
                self._captured_ns[event.seq] = event.captured_ns
                self._captured_ns.pop(event.seq - CAPTURED_NS_KEPT, None)
                first_jpeg.set()
                self._put(event)
        except Exception:
            log.exception("capture failed")
        self._put(CaptureEnded())

    async def _start_capture(self, first_jpeg: asyncio.Event) -> None:
        """CaptureStarted only after the first JPEG and both board connections."""
        await asyncio.gather(first_jpeg.wait(), self.io.boards.connected())
        self._put(CaptureStarted())

    async def _connect_deadline(self) -> None:
        """The boards dial back once, with no retry: both connect within the deadline or the worker stops."""
        try:
            await asyncio.wait_for(self.io.boards.connected(), self.board_connect_s)
        except TimeoutError:
            self._crash(f"both boards not connected within {self.board_connect_s:g} s of the SSH launch")

    async def _ticks(self) -> None:
        while True:
            await asyncio.sleep(self.b.tick_ms / 1000)
            self._put(Tick())

    async def _command(self, command: Restart, written: threading.Event) -> ReplyCommand | None:
        if not self._accepting:
            return None
        reply: asyncio.Future[ReplyCommand] = asyncio.get_running_loop().create_future()
        self._open_commands.add(reply)
        self._put(_Command(CommandReceived(command), reply, written))
        try:
            return await reply
        except asyncio.CancelledError:
            return None
        finally:
            self._open_commands.discard(reply)

    def _submit(self, command: Restart, written: threading.Event) -> ReplyCommand | None:
        """Called from an HTTP thread; blocks until step() decides the command."""
        future = asyncio.run_coroutine_threadsafe(self._command(command, written), self._loop)
        try:
            return future.result(SUBMIT_WAIT_S)
        except Exception:
            return None

    # ---- the loop

    async def main(self) -> int:
        """Start, run to the end, drain. Whatever raises after start-up begins drains what was started: EXIT_CRASH."""
        self._loop = asyncio.get_running_loop()
        self._q: asyncio.Queue[Item] = asyncio.Queue()
        self._started: set[str] = set()  # what _drain closes; a part is added before its start, so a half start closes
        tasks: list[asyncio.Task[None]] = []
        status, clean = EXIT_CRASH, False
        try:
            status, clean = await self._start_and_loop(tasks)
        except Exception:
            log.exception("worker crashed")
            status, clean = EXIT_CRASH, False
        finally:
            self._accepting = False
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await self._drain(clean)
        return status

    async def _start_and_loop(self, tasks: list[asyncio.Task[None]]) -> tuple[int, bool]:
        s = self.reducer.init(self.session)
        self._publish_view(self.reducer.view(s, self.clock(), self.b))
        self._started.add("boards")
        await self.io.boards.open(self._put, self._crash)  # the listener is open before any board is launched
        if self.io.launcher is not None:
            self._started.add("launcher")
            await self.io.launcher.start(self._crash)
        if self.io.publisher is not None:
            self._started.add("publisher")
            await self.io.publisher.start(lambda status: self._put(_Stop(EXIT_CRASH, f"publisher exited {status}")))
        if self.io.video is not None:
            self.io.video.start()
            self._started.add("video")
        self.io.http.start(self._submit)
        self.io.notify.ready()  # the HTTP and board ports are open
        if self.handle_signals:
            for sig in (signal.SIGTERM, signal.SIGINT):
                self._loop.add_signal_handler(sig, self._put, _Stop(128 + sig, sig.name))

        first_jpeg = asyncio.Event()
        self._started.add("camera")
        self._spawn(tasks, "capture", self._capture(first_jpeg))
        self._spawn(tasks, "capture start", self._start_capture(first_jpeg))
        self._spawn(tasks, "ticks", self._ticks())
        if self.io.launcher is not None:
            self._spawn(tasks, "board connect deadline", self._connect_deadline())
        if self.io.publisher is not None:
            feed = NatsFeed(self.io.publisher, lambda: self.latest)
            self._spawn(tasks, "nats feed", feed.run(self.nats_period_s))

        return await self._loop_until_end(s)

    async def _loop_until_end(self, s: NavState) -> tuple[int, bool]:
        while True:
            item = await self._q.get()
            if isinstance(item, _Stop):
                log.warning("worker stops: %s", item.why)
                return item.status, item.status != EXIT_CRASH
            command = item if isinstance(item, _Command) else None
            event = item.event if isinstance(item, _Command) else item
            s, effects = self.reducer.step(s, event, self.clock(), self.b)
            self.steps += 1
            exit_effect = self._run_effects(effects, command)
            if exit_effect is not None:
                log.info("Exit(%s)", exit_effect.reason.name)
                return exit_effect.reason.value, True

    def _run_effects(self, effects: list[Effect], command: _Command | None) -> Exit | None:
        exit_effect = None
        for effect in effects:
            if isinstance(effect, SendToBoards):
                self.io.boards.send(effect.frame.key.seq, effect.frame.jpeg)
            elif isinstance(effect, PublishFrame):
                if self.io.video is not None:
                    self.io.video.put(effect.frame, self._captured_ns.get(effect.frame.key.seq, 0))
            elif isinstance(effect, PublishView):
                self._publish_view(effect.view)
            elif isinstance(effect, ReplyCommand):
                if command is not None and not command.reply.done():
                    command.reply.set_result(effect)
                    self._to_drain.append(command.written)
            elif isinstance(effect, Watchdog):
                self.io.notify.watchdog()
            elif isinstance(effect, Exit):
                exit_effect = effect
        return exit_effect

    def _publish_view(self, view: ViewState) -> None:
        self.latest = view
        self.io.http.publish(view)

    # ---- after the last step()

    def _left(self, deadline: float) -> float:
        return max(0.0, deadline - self._loop.time())

    async def _drain(self, clean: bool) -> None:
        """Close only what was started, in this order, each within its cap; a close that raises is logged and the
        rest still run."""
        replies_by = self._loop.time() + REPLY_WRITTEN_S
        for written in self._to_drain:  # the HTTP reply to the Restart that ended the session
            await asyncio.to_thread(written.wait, self._left(replies_by))
        for reply in list(self._open_commands):
            reply.cancel()
        if "publisher" in self._started:
            await _guarded("publisher", self._close_publisher(clean))
        if "video" in self._started:
            _guarded_sync("video", self.io.video.close)
        if "boards" in self._started:
            await _guarded("boards", self.io.boards.close())
        if "launcher" in self._started:  # after the connections close, so each board sees EOF first
            await _guarded("launcher", self.io.launcher.close())
        if "camera" in self._started:
            await _guarded("camera", self.io.camera.close())
        await _guarded("http", asyncio.to_thread(self.io.http.close))  # bound at construction: always closed
        _guarded_sync("notify", self.io.notify.close)

    async def _close_publisher(self, clean: bool) -> None:
        if clean:
            try:
                status = await asyncio.wait_for(self.io.publisher.close(), PUBLISHER_CLOSE_S)
                log.info("publisher exited %s", status)
            except TimeoutError:
                log.warning("publisher did not exit within %g s of its stdin closing: SIGKILL", PUBLISHER_CLOSE_S)
                self.io.publisher.kill()
        else:
            self.io.publisher.kill()


async def _guarded(part: str, close: Awaitable[object]) -> None:
    try:
        await close
    except Exception:
        log.exception("closing %s failed", part)


def _guarded_sync(part: str, close: Callable[[], object]) -> None:
    try:
        close()
    except Exception:
        log.exception("closing %s failed", part)
