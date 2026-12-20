# OWNER: P1 (step, init, route_visible, view). Every type here, and ViewState.to_json(), is P0's contract:
# keep their names, fields and JSON shape (tests/fixtures/view/, tests/test_contracts.py).
"""Navigation state, events, effects and the reducer (design doc: Pi160 › Core, Viewer › ViewState).

All navigation state lives in NavState and changes only through step(). Pure: no I/O, no clock reads.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, ClassVar, Literal, Union, cast

from .budgets import Budgets
from .frame import Frame, decode_strict
from .gate import Gate, gate_after, gate_open
from .grid import GridPoint, to_points
from .ids import FrameKey, SessionId, parse_session_id
from .plan import NoRoute, RenderedFrame, Route, draw, observe, plan
from .replies import AigReply, D3Reply, Missing, Pair, Reject, RejectCounts, RejectReason, has_person, parse_aig, parse_d3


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
    RECALIBRATE = "recalibrate"  # D3-G rejected the frame with NO_REFERENCE: run `python -m topst_nav calibrate`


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


# ---- The reducer (Pi160 › Core › Rules).
#
# Two machines, both in NavState:
#   capture  STARTING --CaptureStarted--> LIVE; Restart and CaptureEnded end the process from either.
#   a frame  boards free --FrameCaptured--> Inflight --replies or a Tick--> drawn (planned or held), inflight cleared;
#            a board that still owes a reply for a held frame stays busy until that reply comes.
# _RULES lists every event each capture state takes; step() ignores any other.


@dataclass(frozen=True)
class _DrawnFrame(Drawn):
    """Drawn plus what view() reports about that frame, which Drawn alone cannot say."""

    person: PersonState = PersonState.UNKNOWN  # NONE or SEEN once AI-G's reply to this frame parsed
    obstacle_count: int | None = None  # every D3-G region of this frame; None when D3-G gave none
    hidden: HiddenReason | None = None  # why this frame has no route whatever the clock: a hold, or NO_PATH


@dataclass(frozen=True)
class _Hold:
    """How an inflight frame ends without a plan: Early person stop, Empty list, a Reject or Board timeout."""

    why: HiddenReason
    reject: RejectReason | None  # counted in rejects; None for a person or a timeout
    gate_input: Pair | Missing  # an EMPTY pair is complete, so it still moves the gate's last capture time


_Step = tuple[NavState, list[Effect], ExitReason | None]
_Rule = Callable[[NavState, Any, int, Budgets], _Step]


def init(session: SessionId) -> NavState:
    """Capture STARTING, gate closed, nothing inflight; the shell calls it once, before the first step()."""
    return NavState(
        capture=Capture.STARTING,
        session=parse_session_id(session),
        inflight=None,
        aig_pending=None,
        d3_pending=None,
        shown=None,
        drawn=None,
        gate=Gate(0, None),
        rejects=RejectCounts(),
    )


def step(s: NavState, e: Event, now_ns: int, b: Budgets) -> tuple[NavState, list[Effect]]:
    rule = _RULES.get((s.capture, type(e)))
    if rule is None:
        return s, [PublishView(view(s, now_ns, b))]  # Capture transitions: an event no rule names is ignored
    s2, effects, exit_reason = rule(s, e, now_ns, b)
    if s.capture is Capture.LIVE and any(isinstance(x, PublishFrame) for x in effects):
        effects.append(Watchdog())  # Watchdog: in LIVE only a step() that draws a frame counts
    effects.append(PublishView(view(s2, now_ns, b)))
    if exit_reason is not None:
        effects.append(Exit(exit_reason))  # last: the shell feeds no more events after it
    return s2, effects


def route_visible(s: NavState, now_ns: int, b: Budgets) -> bool:
    """The only answer to "can the route be shown"."""
    p = s.shown
    return (
        s.capture is Capture.LIVE
        and p is not None
        and isinstance(p.route, Route)
        and gate_open(s.gate, b)
        and now_ns - p.pair.frame.captured_ns <= b.frame_fresh_ns
    )


def view(s: NavState, now_ns: int, b: Budgets) -> ViewState:
    """Status for the browser; every step() emits PublishView with it."""
    d = cast("_DrawnFrame | None", s.drawn)
    if d is None:
        return ViewState(
            session_id=s.session,
            capture=s.capture,
            seq=None,
            route_visible=False,
            route_status=RouteStatus.UNKNOWN,
            reason=HiddenReason.GATE_CLOSED,
            person=PersonState.UNKNOWN,
            obstacle_count=None,
            route_points=(),
            rejects=s.rejects,
        )
    visible = route_visible(s, now_ns, b)
    if visible:
        status, reason = RouteStatus.READY, None
    elif d.hidden is HiddenReason.NO_PATH:
        status, reason = RouteStatus.NO_PATH, HiddenReason.NO_PATH
    elif d.hidden is not None:
        status, reason = RouteStatus.HIDDEN, d.hidden
    elif not gate_open(s.gate, b):
        status, reason = RouteStatus.HIDDEN, HiddenReason.GATE_CLOSED
    else:
        status, reason = RouteStatus.HIDDEN, HiddenReason.STALE  # the drawn route's pair is older than frame_fresh_ms
    return ViewState(
        session_id=s.session,
        capture=s.capture,
        seq=d.key.seq,
        route_visible=visible,
        route_status=status,
        reason=reason,
        person=d.person,
        obstacle_count=d.obstacle_count,
        route_points=d.route_points,
        rejects=s.rejects,
    )


# ---- Rules, one function per event a capture state names.


def _go_live(s: NavState, e: CaptureStarted, now_ns: int, b: Budgets) -> _Step:
    return replace(s, capture=Capture.LIVE), [], None


def _restart(s: NavState, e: CommandReceived, now_ns: int, b: Budgets) -> _Step:
    """Commands: accepted at once in every capture state; Ok, then Exit(RESTART)."""
    return s, [ReplyCommand()], ExitReason.RESTART


def _capture_ended(s: NavState, e: CaptureEnded, now_ns: int, b: Budgets) -> _Step:
    return s, [], ExitReason.CAPTURE_ENDED


def _on_frame(s: NavState, e: FrameCaptured, now_ns: int, b: Budgets) -> _Step:
    """Every frame drawn: a frame becomes inflight only when both boards are free; any other frame is dropped."""
    if s.aig_pending is not None or s.d3_pending is not None:
        return s, [], None
    key = FrameKey(s.session, e.seq)
    frame = decode_strict(e.jpeg, key, e.captured_ns)
    if isinstance(frame, Reject):  # NAV-03: a damaged JPEG reaches neither board and resets the gate
        return replace(s, gate=gate_after(s.gate, Missing(key), b), rejects=s.rejects.bump(frame.reason)), [], None
    s2 = replace(s, inflight=Inflight(frame, None, None), aig_pending=e.seq, d3_pending=e.seq)
    return s2, [SendToBoards(frame)], None


def _on_reply(s: NavState, e: BoardReplied, now_ns: int, b: Budgets) -> _Step:
    """Stale results: a reply counts only for the inflight frame from the board that owes it; a higher seq was never sent."""
    owed = s.aig_pending if e.board == "aig" else s.d3_pending
    if owed == e.seq:
        s = replace(s, aig_pending=None) if e.board == "aig" else replace(s, d3_pending=None)
    inf = s.inflight
    if inf is None or e.seq < inf.frame.key.seq or (e.seq == inf.frame.key.seq and owed != e.seq):
        return s, [], None  # stale, late or a further reply: it only frees its board
    if e.seq == inf.frame.key.seq:
        reply = parse_aig(e.raw, inf.frame) if e.board == "aig" else parse_d3(e.raw, inf.frame)
    else:
        reply = Reject(RejectReason.WRONG_SEQ, f"{e.board} replied seq {e.seq}; inflight is {inf.frame.key.seq}")
    inf = replace(inf, aig=reply) if e.board == "aig" else replace(inf, d3=reply)
    ending = _outcome(inf)
    if ending is None:
        return replace(s, inflight=inf), [], None
    if isinstance(ending, _Hold):
        return _hold(s, inf, ending, b)
    return _planned(s, inf, ending, now_ns, b)


def _on_tick(s: NavState, e: Tick, now_ns: int, b: Budgets) -> _Step:
    """Board timeout: the first Tick past captured_ns + board_reply_ms with a reply still missing holds the frame."""
    inf = s.inflight
    if inf is None or now_ns - inf.frame.captured_ns <= b.board_reply_ns:
        return s, [], None
    return _hold(s, inf, _Hold(HiddenReason.MISSING_REPLY, None, Missing(inf.frame.key)), b)


_RULES: dict[tuple[Capture, type], _Rule] = {
    (Capture.STARTING, CaptureStarted): _go_live,
    (Capture.STARTING, CommandReceived): _restart,
    (Capture.STARTING, CaptureEnded): _capture_ended,
    (Capture.LIVE, FrameCaptured): _on_frame,
    (Capture.LIVE, BoardReplied): _on_reply,
    (Capture.LIVE, Tick): _on_tick,
    (Capture.LIVE, CommandReceived): _restart,
    (Capture.LIVE, CaptureEnded): _capture_ended,
}


# ---- How an inflight frame ends.


def _outcome(inf: Inflight) -> _Hold | Pair | None:
    """What the replies so far decide: None while a reply is still due, a hold, or a pair to plan."""
    key = inf.frame.key
    for r in (inf.aig, inf.d3):
        if isinstance(r, Reject):
            why = HiddenReason.RECALIBRATE if r.reason is RejectReason.NO_REFERENCE else HiddenReason.REJECTED
            return _Hold(why, r.reason, Missing(key))
    if isinstance(inf.aig, AigReply) and has_person(inf.aig):
        return _Hold(HiddenReason.PERSON, None, Missing(key))  # Early person stop: D3-G may not have replied yet
    if inf.aig is None or inf.d3 is None:
        return None
    pair = Pair(inf.frame, inf.aig, inf.d3)
    if not pair.d3.frame_regions:
        return _Hold(HiddenReason.REJECTED, RejectReason.EMPTY, pair)  # Empty list: reference regions never lift it
    return pair


def _hold(s: NavState, inf: Inflight, h: _Hold, b: Budgets) -> _Step:
    """The gate resets and the frame is drawn without the route in this step(); the boards stay as they are."""
    rejects = s.rejects if h.reject is None else s.rejects.bump(h.reject)
    s = replace(s, inflight=None, gate=gate_after(s.gate, h.gate_input, b), rejects=rejects)
    return _publish(s, inf, None, h.why)


def _planned(s: NavState, inf: Inflight, pair: Pair, now_ns: int, b: Budgets) -> _Step:
    """Plan and draw in step(): shown takes the new plan at once and the frame is drawn in the same step()."""
    route = plan(observe(pair))
    s2 = replace(s, inflight=None, gate=gate_after(s.gate, pair, b), shown=Planned(pair, route))
    drawn_route = route if route_visible(s2, now_ns, b) else None
    return _publish(s2, inf, drawn_route, HiddenReason.NO_PATH if isinstance(route, NoRoute) else None)


def _publish(s: NavState, inf: Inflight, route: Route | None, hidden: HiddenReason | None) -> _Step:
    """Every frame drawn: every D3-G region and person this frame has, and the route only when it shows."""
    aig, d3 = inf.aig, inf.d3
    obstacles = d3.frame_regions + d3.reference_regions if isinstance(d3, D3Reply) else ()
    people = aig.people if isinstance(aig, AigReply) else ()
    rendered = draw(inf.frame, obstacles, people, route)
    drawn = _DrawnFrame(
        key=inf.frame.key,
        route_points=() if route is None else to_points(route),
        person=PersonState.UNKNOWN if not isinstance(aig, AigReply) else PersonState.SEEN if has_person(aig) else PersonState.NONE,
        obstacle_count=len(obstacles) if isinstance(d3, D3Reply) else None,
        hidden=hidden,
    )
    return replace(s, drawn=drawn), [PublishFrame(rendered)], None
