"""Fakes for tests/io: a stand-in for core's init/step/view (P4 fakes step; the real one meets it at merge)."""

from __future__ import annotations

import asyncio
import json
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field, replace

from tests.conftest import SESSION, frame_from_jpeg
from topst_nav.core.ids import FrameKey, SessionId
from topst_nav.core.plan import RenderedFrame
from topst_nav.core.replies import RejectCounts
from topst_nav.core.state import (
    BoardReplied,
    Capture,
    CaptureEnded,
    CaptureStarted,
    CommandReceived,
    Exit,
    ExitReason,
    FrameCaptured,
    HiddenReason,
    PersonState,
    PublishFrame,
    PublishView,
    ReplyCommand,
    RouteStatus,
    SendToBoards,
    ViewState,
    Watchdog,
)
from topst_nav.io.runtime import Reducer


@dataclass(frozen=True)
class FakeState:
    session: SessionId
    live: bool = False
    busy: int | None = None  # seq sent and not yet answered by both boards
    answered: frozenset[str] = frozenset()
    drawn: int | None = None


def view_of(s: FakeState) -> ViewState:
    return ViewState(
        session_id=s.session,
        capture=Capture.LIVE if s.live else Capture.STARTING,
        seq=s.drawn,
        route_visible=False,
        route_status=RouteStatus.HIDDEN if s.live else RouteStatus.UNKNOWN,
        reason=HiddenReason.GATE_CLOSED,
        person=PersonState.NONE if s.live else PersonState.UNKNOWN,
        obstacle_count=1 if s.drawn is not None else None,
        route_points=(),
        rejects=RejectCounts(),
    )


@dataclass
class FakeCore:
    """Sends a frame when both boards are free, draws it when both answer; Restart and CaptureEnded exit."""

    events: list = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def init(self, session: SessionId) -> FakeState:
        return FakeState(session)

    def view(self, s: FakeState, now_ns: int, b) -> ViewState:
        return view_of(s)

    def step(self, s: FakeState, e, now_ns: int, b):
        with self.lock:
            self.events.append(e)
        effects: list = []
        if isinstance(e, CommandReceived):
            return s, [ReplyCommand(), PublishView(view_of(s)), Exit(ExitReason.RESTART)]
        if isinstance(e, CaptureEnded):
            return s, [PublishView(view_of(s)), Exit(ExitReason.CAPTURE_ENDED)]
        if isinstance(e, CaptureStarted):
            s = replace(s, live=True)
        elif isinstance(e, FrameCaptured) and s.live and s.busy is None:
            frame = frame_from_jpeg(e.jpeg, FrameKey(s.session, e.seq), e.captured_ns)
            s = replace(s, busy=e.seq, answered=frozenset())
            effects.append(SendToBoards(frame))
        elif isinstance(e, BoardReplied) and e.seq == s.busy:
            s = replace(s, answered=s.answered | {e.board})
            if s.answered == {"aig", "d3"}:
                s = replace(s, busy=None, drawn=e.seq)
                pixels = frame_from_jpeg(GREY_JPEG, FrameKey(s.session, e.seq)).pixels.copy()
                effects += [PublishFrame(RenderedFrame(FrameKey(s.session, e.seq), pixels)), Watchdog()]
        effects.append(PublishView(view_of(s)))
        return s, effects

    def reducer(self) -> Reducer:
        return Reducer(init=self.init, step=self.step, view=self.view)

    def of_type(self, kind) -> list:
        with self.lock:
            return [e for e in self.events if isinstance(e, kind)]


def _grey_jpeg() -> bytes:
    from topst_nav.replay.camera import floor_jpeg

    return floor_jpeg()


GREY_JPEG = _grey_jpeg()


class CountingNotifier:
    def __init__(self) -> None:
        self.sent: list[bytes] = []

    def ready(self) -> None:
        if b"READY=1" not in self.sent:
            self.sent.append(b"READY=1")

    def watchdog(self) -> None:
        self.sent.append(b"WATCHDOG=1")

    def close(self) -> None:
        pass


def http(port: int, method: str, path: str, body: bytes | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


async def wait_until(pred, timeout: float = 5.0) -> None:
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while not pred():
        if loop.time() > end:
            raise AssertionError("condition not met in time")
        await asyncio.sleep(0.01)


__all__ = ["SESSION", "FakeCore", "CountingNotifier", "GREY_JPEG", "http", "wait_until", "view_of", "FakeState"]
