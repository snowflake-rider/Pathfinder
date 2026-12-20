# OWNER: P4
"""The replay runner: the real io/runtime and core with the fake camera, fake boards and null video."""

from __future__ import annotations

from ..core.budgets import DEFAULT_BUDGETS
from ..core.protocol import REPLAY_HTTP_PORT
from ..io.http import ViewServer
from ..io.nats import ChildPublisher
from ..io.notify import Notifier
from ..io.runtime import Io, run
from .boards import FakeBoards
from .camera import FakeCamera
from .nats import RecordingPublisher
from .scenarios import Scenario
from .video import NullVideo


def replay(scenario: Scenario, port: int = REPLAY_HTTP_PORT, *, nats: str | None = None, video: str | None = None, broadcast: str | None = None) -> int:
    """Run one replay session on 127.0.0.1:port; return its exit status (0 Restart, 1 capture end)."""
    if video is not None:
        from ..io.video import BROADCAST, MoqVideo

        sink = MoqVideo(video, broadcast or BROADCAST)
    else:
        sink = NullVideo()
    io = Io(
        camera=FakeCamera(scenario),
        boards=FakeBoards(scenario),
        http=ViewServer("127.0.0.1", port),
        notify=Notifier(),
        video=sink,
        publisher=ChildPublisher(nats) if nats is not None else RecordingPublisher(),
    )
    return run(io, DEFAULT_BUDGETS)
