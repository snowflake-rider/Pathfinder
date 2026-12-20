# OWNER: P4
"""ViewState to GridState for the C NATS publisher (design doc: Mac mini › NATS path › Publisher and transport).

Once a second io/nats reads the newest ViewState and, only in LIVE and only for a seq new since its
last write, writes one GridState to the stdin of nats/publisher/topst-publisher: a 4-byte big-endian
length, then the bytes. It reads Pi160's wall clock for captured_at_ms, so core/ stays clock-free.
The worker links no NATS library; the child starts only with a URL: $TOPST_NATS_URL, or --nats in dev,
and it gets the URL only through its environment, never its argv.
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import struct
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from ..core.state import Capture, PersonState, RouteStatus, ViewState
from ..proto import crosswalk_pb2 as pb

REPO = Path(__file__).resolve().parents[3]

# The same values as nats/include/topst_nats.h; tests/io checks the two against each other.
LEN_BYTES = 4
MAX_FRAME = 65536
PUB_BIN = "nats/publisher/topst-publisher"
ENV_URL = "TOPST_NATS_URL"
ENV_NODE_ID = "TOPST_NATS_NODE_ID"
BEV_NODE_ID = "bev-01"
PUB_EXIT_OK = 0

READ_PERIOD_S = 1.0


def _load_event_id() -> Callable[[str, str, int], str]:
    """proto/event_id.py, the one shared function. It is not an installed package, so under `python -I` it
    is loaded from the repository by path."""
    try:
        from proto.event_id import event_id
    except ImportError:
        spec = importlib.util.spec_from_file_location("topst_proto_event_id", REPO / "proto" / "event_id.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        event_id = module.event_id
    return event_id


event_id = _load_event_id()

_PERSON = {PersonState.UNKNOWN: pb.PERSON_UNKNOWN, PersonState.NONE: pb.PERSON_NONE, PersonState.SEEN: pb.PERSON_SEEN}
_ROUTE = {
    RouteStatus.UNKNOWN: pb.ROUTE_UNKNOWN,
    RouteStatus.HIDDEN: pb.ROUTE_HIDDEN,
    RouteStatus.NO_PATH: pb.ROUTE_NO_PATH,
    RouteStatus.READY: pb.ROUTE_READY,
}


def grid_state(view: ViewState, captured_at_ms: int, node_id: str = BEV_NODE_ID) -> pb.GridState:
    """The Protobuf plan's mapping; obstacle_count stays absent when the view has none."""
    assert view.seq is not None
    g = pb.GridState(
        event_id=event_id(node_id, view.session_id, view.seq),
        session_id=view.session_id,
        frame_seq=view.seq,
        captured_at_ms=captured_at_ms,
        person=_PERSON[view.person],
        route=_ROUTE[view.route_status],
        route_points=[pb.GridPoint(x=p.x, y=p.y) for p in view.route_points],
    )
    if view.obstacle_count is not None:
        g.obstacle_count = view.obstacle_count
    return g


def frame(message: bytes) -> bytes:
    if not 0 < len(message) <= MAX_FRAME:
        raise ValueError(f"GridState of {len(message)} bytes outside (0, {MAX_FRAME}]")
    return struct.pack("!I", len(message)) + message


class PublisherProcess(Protocol):
    """The publisher child as io/nats sees it. replay/nats.py fakes it by recording the stdin frames."""

    async def start(self, on_exit: Callable[[int], None]) -> None:
        """Start the child; on_exit(status) runs on the loop if it exits while its stdin is still open."""

    def write(self, data: bytes) -> None: ...

    async def close(self) -> int:
        """Close stdin and wait for the child to send what is queued and exit; return its status."""

    def kill(self) -> None:
        """The crash path: end the child at once."""


class ChildPublisher:
    def __init__(self, url: str, node_id: str = BEV_NODE_ID, binary: Path = REPO / PUB_BIN) -> None:
        self.url, self.node_id, self.binary = url, node_id, binary
        self._proc: asyncio.subprocess.Process | None = None
        self._closing = False
        self._watch: asyncio.Task[None] | None = None

    async def start(self, on_exit: Callable[[int], None]) -> None:
        env = {**os.environ, ENV_URL: self.url, ENV_NODE_ID: self.node_id}
        self._proc = await asyncio.create_subprocess_exec(str(self.binary), stdin=asyncio.subprocess.PIPE, env=env)

        async def watch() -> None:
            assert self._proc is not None
            status = await self._proc.wait()
            if not self._closing:
                on_exit(status)

        self._watch = asyncio.create_task(watch())

    def write(self, data: bytes) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        self._proc.stdin.write(data)

    async def close(self) -> int:
        assert self._proc is not None and self._proc.stdin is not None
        self._closing = True
        self._proc.stdin.close()
        return await self._proc.wait()

    def kill(self) -> None:
        self._closing = True
        if self._proc is not None and self._proc.returncode is None:
            self._proc.kill()


class NatsFeed:
    """The asyncio task navigation never awaits: read the newest view once a second, write it when new."""

    def __init__(
        self,
        process: PublisherProcess,
        latest: Callable[[], ViewState | None],
        wall_ms: Callable[[], int] = lambda: time.time_ns() // 1_000_000,
        node_id: str = BEV_NODE_ID,
    ) -> None:
        self.process, self.latest, self.wall_ms, self.node_id = process, latest, wall_ms, node_id
        self.last_seq: int | None = None

    def read_once(self) -> bytes | None:
        """One read: write a frame only in LIVE and only for a seq new since the last write."""
        view = self.latest()
        if view is None or view.capture is not Capture.LIVE or view.seq is None or view.seq == self.last_seq:
            return None
        data = frame(grid_state(view, self.wall_ms(), self.node_id).SerializeToString())
        self.process.write(data)
        self.last_seq = view.seq
        return data

    async def run(self, period_s: float = READ_PERIOD_S) -> None:
        while True:
            await asyncio.sleep(period_s)
            self.read_once()
