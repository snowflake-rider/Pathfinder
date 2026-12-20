# OWNER: P1 (step, init, route_visible, view). Every type here, and ViewState.to_json(), is P0's contract:
# keep their names, fields and JSON shape (tests/fixtures/view/, tests/test_contracts.py).
"""Navigation state, events, effects and the reducer (design doc: Pi160 › Core, Viewer › ViewState).

All navigation state lives in NavState and changes only through step(). Pure: no I/O, no clock reads.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import ClassVar, Literal, Union

from .budgets import Budgets
from .frame import Frame
from .gate import Gate
from .grid import GridPoint
from .ids import FrameKey, SessionId, parse_session_id
from .plan import NoRoute, RenderedFrame, Route
from .replies import AigReply, D3Reply, Pair, Reject, RejectCounts


class Capture(Enum):
    STARTING = "STARTING"
    LIVE = "LIVE"


@dataclass(frozen=True)
class Inflight:
    """Sent to both boards; the step() that completes or holds it also draws it and clears it."""

    frame: Frame
    aig: AigReply | Reject | None
    d3: D3Reply | Reject | None


@dataclass(frozen=True)
class Planned:
    """The newest frame whose plan is done; its points leave Pi160 only as ViewState.route_points."""

    pair: Pair
    route: Route | NoRoute


@dataclass(frozen=True)
class Drawn:
    key: FrameKey
    route_points: tuple[GridPoint, ...]  # () for a held frame or one drawn without the route


@dataclass(frozen=True)
class NavState:
    capture: Capture
    session: SessionId  # set by init(session) and never changed; scopes FrameKeys, never a navigation decision
    inflight: Inflight | None  # set only when both boards are free
    aig_pending: int | None  # seq sent to AI-G and not yet answered; AI-G is free when None
    d3_pending: int | None  # the same for D3-G; a hold clears inflight but not these
    shown: Planned | None  # the newest plan; drawn again only as part of a new pair's frame
    drawn: Drawn | None  # the newest frame step() drew, planned or held; view() reports it
    gate: Gate
    rejects: RejectCounts  # shown in /view, never silent


# ---- Events. The shell feeds them; step() is their only reader.


@dataclass(frozen=True)
class Restart:
    """The only command, no fields; step() answers it with ReplyCommand("Ok"), then Exit(RESTART)."""


@dataclass(frozen=True)
class FrameCaptured:
    jpeg: bytes
    captured_ns: int
    seq: int  # io/capture numbers every JPEG from 0 in each process


Board = Literal["aig", "d3"]


@dataclass(frozen=True)
class BoardReplied:
    board: Board
    seq: int
    raw: bytes  # one reply line as read; step() parses raw only when seq is inflight's


@dataclass(frozen=True)
class CommandReceived:
    command: Restart


@dataclass(frozen=True)
class CaptureStarted:
    """The shell feeds it once the first JPEG and both board connections are in."""


@dataclass(frozen=True)
class CaptureEnded:
    """A software fault in any state: step() emits Exit(CAPTURE_ENDED) and changes nothing else."""


@dataclass(frozen=True)
class Tick:
    """The shell feeds one every tick_ms; board timeouts are decided here."""


Event = Union[FrameCaptured, BoardReplied, CommandReceived, CaptureStarted, CaptureEnded, Tick]


# ---- Effects. step() emits them; the shell is their only reader.


class ExitReason(Enum):
    """The value is the process exit status the shell uses after draining."""

    RESTART = 0
    CAPTURE_ENDED = 1


@dataclass(frozen=True)
class SendToBoards:
    frame: Frame  # io/boards sends frame.key.seq and frame.jpeg to both boards


@dataclass(frozen=True)
class PublishFrame:
    frame: RenderedFrame  # for the encoder's one-frame slot


@dataclass(frozen=True)
class PublishView:
    view: ViewState  # the shell serves the newest one on GET /view


@dataclass(frozen=True)
class ReplyCommand:
    result: Literal["Ok"] = "Ok"


@dataclass(frozen=True)
class Exit:
    reason: ExitReason  # the shell feeds no more events, drains, and exits with reason.value


@dataclass(frozen=True)
class Watchdog:
    """No fields; emitted on progress: in LIVE only by a step() that draws a frame."""


Effect = Union[SendToBoards, PublishFrame, PublishView, ReplyCommand, Exit, Watchdog]


# ---- ViewState: GET /view (design doc: Viewer › Page › ViewState).


class RouteStatus(Enum):
    UNKNOWN = "UNKNOWN"
    HIDDEN = "HIDDEN"
    NO_PATH = "NO_PATH"
    READY = "READY"


class PersonState(Enum):
    UNKNOWN = "UNKNOWN"
    NONE = "NONE"
    SEEN = "SEEN"


class HiddenReason(Enum):
    """Why the route is hidden; ViewState.reason is None exactly when the route shows."""

    PERSON = "person"
    STALE = "stale"
    MISSING_REPLY = "missing_reply"
    REJECTED = "rejected"
    GATE_CLOSED = "gate_closed"
    NO_PATH = "no_path"
    RECALIBRATE = "recalibrate"  # D3-G rejected the frame with NO_REFERENCE: run `topst calibrate`


@dataclass(frozen=True)
class ViewState:
    session_id: SessionId
    capture: Capture
    seq: int | None  # drawn.key.seq; None before the first drawn frame
    route_visible: bool
    route_status: RouteStatus
    reason: HiddenReason | None
    person: PersonState
    obstacle_count: int | None  # every D3-G region of the drawn frame; None when D3-G gave none
    route_points: tuple[GridPoint, ...]  # drawn.route_points; a record for the recorder, never a path
    rejects: RejectCounts

    # Always [] and null: nothing here commands rover motion, so neither is a field.
    PATH: ClassVar[tuple[()]] = ()
    MOTION_CLEARANCE: ClassVar[None] = None
    JSON_KEYS: ClassVar[tuple[str, ...]] = (
        "session_id",
        "capture",
        "seq",
        "route_visible",
        "route_status",
        "reason",
        "person",
        "obstacle_count",
        "route_points",
        "rejects",
        "path",
        "motion_clearance",
    )

    def __post_init__(self) -> None:
        parse_session_id(self.session_id)
        if self.route_visible != (self.reason is None):
            raise ValueError("reason must be None exactly when the route is visible")
        if self.route_visible and (self.capture is not Capture.LIVE or self.route_status is not RouteStatus.READY):
            raise ValueError("a visible route needs capture LIVE and route_status READY")
        if self.seq is not None and (type(self.seq) is not int or self.seq < 0):
            raise ValueError(f"seq must be None or a non-negative int, got {self.seq!r}")
        if self.obstacle_count is not None and (type(self.obstacle_count) is not int or self.obstacle_count < 0):
            raise ValueError(f"obstacle_count must be None or a non-negative int, got {self.obstacle_count!r}")

    def to_dict(self) -> dict[str, object]:
        """The JSON object, keys in JSON_KEYS order; route_points as [[x, y], ...] floats."""
        return {
            "session_id": self.session_id,
            "capture": self.capture.value,
            "seq": self.seq,
            "route_visible": self.route_visible,
            "route_status": self.route_status.value,
            "reason": None if self.reason is None else self.reason.value,
            "person": self.person.value,
            "obstacle_count": self.obstacle_count,
            "route_points": [[float(p.x), float(p.y)] for p in self.route_points],
            "rejects": self.rejects.to_json(),
            "path": list(self.PATH),
            "motion_clearance": self.MOTION_CLEARANCE,
        }

    def to_json(self) -> str:
        """The exact body of GET /view: compact JSON, keys in JSON_KEYS order."""
        return json.dumps(self.to_dict(), separators=(",", ":"), allow_nan=False)


# ---- The reducer.


def init(session: SessionId) -> NavState:
    """Capture STARTING, gate closed, nothing inflight; the shell calls it once, before the first step()."""
    raise NotImplementedError


def step(s: NavState, e: Event, now_ns: int, b: Budgets) -> tuple[NavState, list[Effect]]:
    raise NotImplementedError


def route_visible(s: NavState, now_ns: int, b: Budgets) -> bool:
    """The only answer to "can the route be shown"."""
    raise NotImplementedError


def view(s: NavState, now_ns: int, b: Budgets) -> ViewState:
    """Status for the browser; every step() emits PublishView with it."""
    raise NotImplementedError
