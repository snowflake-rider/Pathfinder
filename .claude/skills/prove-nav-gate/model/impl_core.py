"""check.py's adapter for the real reducer: src/topst_nav/core/state.py and gate.py.

It exposes design_core's names (BOUNDS, FRESH, CLEAN_PAIRS_TO_RESUME, MUTANT, init, events, step, obs) and
offers the same events, so check.py runs unchanged. Events are offered as the shell and the boards can deliver
them, never filtered by what step() should do with them:

    uv run python -I .claude/skills/prove-nav-gate/model/check.py --impl impl_core --mutants

What is real and what is not:
- Real: state.py's step() (its _RULES table, the gate, route_visible(), view() and every reducer rule) and
  gate.py's gate_after() and gate_open(), run with the Budgets defaults and an injected now_ns. Each run
  compiles both files afresh into private modules, so the real modules are never patched.
- Faked inside those private modules only: the boundary that other packages own. decode_strict() never
  rejects; parse_aig() and parse_d3() map the model's reply kinds to AigReply, D3Reply or Reject;
  plan() returns the route the model's event names (the planner is abstract, as in design_core);
  observe(), draw() and to_points() are cheap stand-ins.

Mapping (design_core's units on the left):
- Time: one window = frame_fresh_ms. A frame captured in window w has captured_ns = w * frame_fresh_ns, and
  every other event in window w is stepped at w * frame_fresh_ns.
- "tick" moves to the next window and steps a real Tick that a correct core must not turn into a hold: at
  the new window's start when nothing is inflight, else 1 ns before the inflight frame's captured_ns +
  board_reply_ms, as if the Tick that times it out has not come yet. So a pair can still complete one or
  more windows after its capture, as design_core allows ("timeouts at any moment" over-approximates).
- "timeout" steps a real Tick 1 ns before the window ends, past every inflight frame's deadline.
- A process is a SessionId: session i is the 32-hex-digit form of i. Exit(...) maps to a fresh init() with
  the next session, STARTING, at the same window ("the clock keeps running across them").
- seq: a new frame takes the inflight or last drawn frame's seq + 1, from 0 in each process. The real shell
  also numbers the frames step() drops while a board is busy; only the order of seqs matters to step(), so
  the explored state leaves that counter out and a dropped frame is a step back to the same state.
- Effects: ReplyCommand is "Ok"; Watchdog, SendToBoards, PublishFrame and Exit keep their names;
  PublishView is not tracked (design_core's Not covered).

The explored state is NavState plus the window and systemd's quiet count. Two NavStates that differ only
in rejects, or in what view() reports about the drawn frame (person, obstacle count, reason), are explored
once: step() never decides on those fields. A step that changes only them reports the effect
"UnkeyedChange", so an ignored event that changes them still fails unlisted-event-changes-nothing.

MUTANT (set by check.py) breaks one rule in the compiled copy of the real source text, the way a person
would in a scratch copy; a snippet that no longer matches state.py or gate.py stops the run.
"""

import sys
import types
import zlib
from pathlib import Path
from typing import NamedTuple, Optional, Tuple

import numpy as np

from topst_nav.core import gate as _real_gate
from topst_nav.core.budgets import Budgets
from topst_nav.core.frame import FRAME_SHAPE, Frame
from topst_nav.core.grid import GridPoint
from topst_nav.core.plan import NoRoute, Observation, RenderedFrame, Route
from topst_nav.core.replies import AigReply, Box, D3Reply, Rect, Reject, RejectReason

CORE = Path(_real_gate.__file__).resolve().parent   # the core this process imports: the repo's, or a scratch copy's

B = Budgets()                      # the defaults: frame_fresh_ms 200, board_reply_ms 150, clean_pairs_to_resume 3
B.validate()
WINDOW_NS = B.frame_fresh_ns       # one design_core time unit
FRESH = 1
CLEAN_PAIRS_TO_RESUME = B.clean_pairs_to_resume
BOUNDS = {"sessions": 3, "frames_per_session": 8, "time_units": 4}   # design_core's bounds
WATCHDOG_TICKS = 2

ROUTES = ("R1", "R2", "NoRoute")
AIG_KINDS = ("clean", "person", "reject")
D3_KINDS = ("regions", "empty", "reject")

MUTANT = None


class Obs(NamedTuple):
    capture: str
    session: int
    now: int
    inflight: Optional[Tuple]     # (seq, captured window, aig kind|None, d3 kind|None)
    pend: Tuple                   # (aig_pending, d3_pending)
    drawn: Optional[Tuple]        # (seq, route name|None)


# ---- The faked boundary.

_PIXELS = np.zeros(FRAME_SHAPE, np.uint8)
_PIXELS.flags.writeable = False
_JPEG = b"\xff\xd8 impl_core frame \xff\xd9"
_CRC = zlib.crc32(_JPEG)
_PERSON = (Box(100, 120, 180, 300),)
_WALL = (Rect(0, 300, 639, 345),)
_REF = (Rect(500, 100, 535, 143),)
_ROUTE = {"R1": Route(((0.5, 12.5), (8.5, 2.5))), "R2": Route(((0.5, 12.5), (4.5, 7.5), (8.5, 2.5))),
          "NoRoute": NoRoute()}
_POINTS = {r: tuple(GridPoint(x - 0.5, 12.5 - y) for x, y in r.cells) for r in (_ROUTE["R1"], _ROUTE["R2"])}
_ROUTE_NAME = {p: name for name in ("R1", "R2") for r, p in _POINTS.items() if r == _ROUTE[name]}
_next_route = [None]               # the route the event being stepped names; plan() returns it


def _decode_strict(jpeg, key, captured_ns):
    return Frame(key, captured_ns, jpeg, _CRC, _PIXELS)


def _parse_aig(raw, expect):
    if raw == b"reject":
        return Reject(RejectReason.SCHEMA, "impl_core: invalid AI-G reply")
    return AigReply(expect.key, _PERSON if raw == b"person" else ())


def _parse_d3(raw, expect):
    if raw == b"reject":
        return Reject(RejectReason.NO_REFERENCE, "impl_core: invalid D3-G reply")
    if raw == b"empty":
        return D3Reply(expect.key, (), _REF)      # Empty list: a reference-only region never lifts the block
    return D3Reply(expect.key, _WALL, _REF)


def _observe(pair):
    return Observation(pair.d3.frame_regions + pair.d3.reference_regions)


def _plan(obs):
    name = _next_route[0]
    if name is None:
        raise AssertionError("impl_core: plan() called by a step whose event completes no pair")
    return _ROUTE[name]


def _draw(frame, obstacles, people, route):
    return RenderedFrame(frame.key, _PIXELS)


def _to_points(route):
    return _POINTS[route]


# ---- Mutants: one rule broken in the source text of the real core.

_MUTANTS = {
    "keep-old-route": {"state": [(
        "    drawn_route = route if route_visible(s2, now_ns, b) else None\n",
        "    drawn_route = route if route_visible(s2, now_ns, b) else (s.shown.route if isinstance(route, NoRoute)"
        " and s.drawn is not None and s.drawn.route_points else None)\n")]},
    "no-early-person": {"state": [(
        "    if isinstance(inf.aig, AigReply) and has_person(inf.aig):\n",
        "    if isinstance(inf.aig, AigReply) and has_person(inf.aig) and inf.d3 is not None:\n")]},
    "gap-no-reset": {"gate": [(
        "    fresh = last is None or captured - last <= budgets.frame_fresh_ns\n",
        "    fresh = True\n")]},
    "hold-not-drawn": {"state": [(
        "    return _publish(s, inf, None, h.why)\n",
        "    return s, [], None\n")]},
    "send-while-busy": {"state": [(
        "    if s.aig_pending is not None or s.d3_pending is not None:\n        return s, [], None\n",
        "    if s.inflight is not None:\n        return s, [], None\n")]},
    "restart-rejected-in-starting": {"state": [(
        "    (Capture.STARTING, CommandReceived): _restart,\n",
        "")]},
    "frame-in-starting": {"state": [(
        "    (Capture.STARTING, CaptureStarted): _go_live,\n",
        "    (Capture.STARTING, CaptureStarted): _go_live,\n    (Capture.STARTING, FrameCaptured): _on_frame,\n")]},
    "starting-pings": {"state": [(
        "        return s, [PublishView(view(s, now_ns, b))]  # Capture transitions",
        "        return s, [Watchdog()] * isinstance(e, Tick) + [PublishView(view(s, now_ns, b))]  # Capture transitions")]},
}


def _compile(name: str, edits) -> types.ModuleType:
    path = CORE / f"{name}.py"
    src = path.read_text()
    for old, new in edits:
        if src.count(old) != 1:
            raise SystemExit(f"impl_core: mutant {MUTANT} expects this text once in {path}, update impl_core:\n{old}")
        src = src.replace(old, new)
    mod = types.ModuleType(f"topst_nav.core._impl_core_{name}")
    mod.__file__ = str(path)
    mod.__package__ = "topst_nav.core"
    sys.modules[mod.__name__] = mod         # dataclasses resolve string annotations through sys.modules
    exec(compile(src, str(path), "exec"), mod.__dict__)
    return mod


_core = None


def _the_core():
    """This run's private copy of the real core, built at the first call, once check.py has set MUTANT."""
    global _core
    if _core is None:
        edits = _MUTANTS.get(MUTANT, {})
        gate = _compile("gate", edits.get("gate", ()))
        gate.Gate = _real_gate.Gate                   # build the Gate type the rest of the core uses
        core = _compile("state", edits.get("state", ()))
        core.gate_after, core.gate_open = gate.gate_after, gate.gate_open
        core.decode_strict, core.parse_aig, core.parse_d3 = _decode_strict, _parse_aig, _parse_d3
        core.observe, core.plan, core.draw, core.to_points = _observe, _plan, _draw, _to_points
        core.TICK, core.STARTED, core.ENDED = core.Tick(), core.CaptureStarted(), core.CaptureEnded()
        core.RESTART = core.CommandReceived(core.Restart())
        _core = core
    return _core


# ---- The explored state.

class State:
    __slots__ = ("nav", "now", "quiet", "_hash")

    def __init__(self, nav, now, quiet):
        self.nav, self.now, self.quiet = nav, now, quiet
        self._hash = hash(self._key())

    def _key(self):
        n, d = self.nav, self.nav.drawn
        drawn = None if d is None else (d.key.seq, d.route_points)
        return (n.capture.value, n.session, n.inflight, n.aig_pending, n.d3_pending, n.shown, drawn, n.gate,
                self.now, self.quiet)

    def __eq__(self, other):
        return self._hash == other._hash and self._key() == other._key()

    def __hash__(self):
        return self._hash


def _session(nav) -> int:
    return int(nav.session, 16)


def _fresh(session: int, now: int) -> State:
    return State(_the_core().init(f"{session:032x}"), now, 0)


def init() -> State:
    """Just after the first process's CaptureStarted."""
    core = _the_core()
    nav, _ = core.step(core.init(f"{0:032x}"), core.STARTED, 0, B)
    return State(nav, 0, 0)


def _kind(r):
    if r is None:
        return None
    if isinstance(r, Reject):
        return "reject"
    if isinstance(r, AigReply):
        return "person" if r.people else "clean"
    return "regions" if r.frame_regions else "empty"


def _next_seq(nav) -> int:
    last = nav.inflight.frame if nav.inflight is not None else nav.drawn
    return 0 if last is None else last.key.seq + 1


def _would_complete(nav, board: str, kind: str) -> bool:
    inf = nav.inflight
    if inf is None or kind == "reject":
        return False
    if (nav.aig_pending if board == "aig" else nav.d3_pending) != inf.frame.key.seq:
        return False                                  # a late reply never completes a pair
    aig = kind if board == "aig" else _kind(inf.aig)
    d3 = kind if board == "d3" else _kind(inf.d3)
    return aig is not None and d3 is not None and d3 != "empty" and aig != "person"


def events(s: State):
    b, nav = BOUNDS, s.nav
    live = nav.capture.value == "LIVE"
    more_sessions = _session(nav) + 1 < b["sessions"]
    if s.now < b["time_units"]:
        yield ("tick",)
    yield ("started",)                                # named for STARTING; ignored in LIVE
    # The shell's capture task feeds every BEV-CAM frame, busy boards or not (io/capture.py), so step()'s busy
    # guard sees frames. The bound caps frames sent; a frame that arrives while a board is busy sends nothing.
    busy = nav.aig_pending is not None or nav.d3_pending is not None
    if not live or busy or _next_seq(nav) < b["frames_per_session"]:
        yield ("frame",)                              # not named for STARTING: ignored
    if s.quiet >= WATCHDOG_TICKS and more_sessions:
        yield ("watchdog_expired",)
    for board, kinds, owed in (("aig", AIG_KINDS, nav.aig_pending), ("d3", D3_KINDS, nav.d3_pending)):
        if owed is None:
            continue
        for k in kinds:
            if _would_complete(nav, board, k):
                for r in ROUTES:
                    yield (board, k, r)
            else:
                yield (board, k, None)
    if nav.inflight is not None:
        yield ("timeout",)                            # inflight always waits on at least one reply
    if more_sessions:
        yield ("cmd", "Restart")
        yield ("ended",)


_NAMES = {"ReplyCommand": "Ok", "Watchdog": "Watchdog", "SendToBoards": "SendToBoards",
          "PublishFrame": "PublishFrame", "Exit": "Exit"}


def step(s: State, e):
    core, nav, k = _the_core(), s.nav, e[0]
    if k == "watchdog_expired":
        return _fresh(_session(nav) + 1, s.now), ()   # systemd, not step(): a new process
    now, t = s.now, s.now * WINDOW_NS
    if k == "tick":
        now, inf = s.now + 1, nav.inflight
        event = core.TICK
        t = now * WINDOW_NS if inf is None else inf.frame.captured_ns + B.board_reply_ns - 1
    elif k == "timeout":
        event, t = core.TICK, s.now * WINDOW_NS + WINDOW_NS - 1
    elif k == "frame":
        event = core.FrameCaptured(_JPEG, t, _next_seq(nav))
    elif k in ("aig", "d3"):
        event = core.BoardReplied(k, nav.aig_pending if k == "aig" else nav.d3_pending, e[1].encode())
        _next_route[0] = e[2]
    elif k == "started":
        event = core.STARTED
    elif k == "ended":
        event = core.ENDED
    else:
        event = core.RESTART
    try:
        nav2, effects = core.step(nav, event, t, B)
    finally:
        _next_route[0] = None
    names = tuple(_NAMES[type(x).__name__] for x in effects if type(x).__name__ in _NAMES)
    if "Exit" in names:
        return _fresh(_session(nav) + 1, now), names
    quiet = 0 if "Watchdog" in names else min(WATCHDOG_TICKS, s.quiet + 1) if k == "tick" else s.quiet
    s2 = State(nav2, now, quiet)
    if s2 == s and nav2 != nav:
        names += ("UnkeyedChange",)
    return s2, names


def obs(s: State) -> Obs:
    nav = s.nav
    inf, d = nav.inflight, nav.drawn
    inflight = None if inf is None else (inf.frame.key.seq, inf.frame.captured_ns // WINDOW_NS,
                                         _kind(inf.aig), _kind(inf.d3))
    drawn = None if d is None else (d.key.seq, _ROUTE_NAME[d.route_points] if d.route_points else None)
    return Obs(nav.capture.value, _session(nav), s.now, inflight, (nav.aig_pending, nav.d3_pending), drawn)
