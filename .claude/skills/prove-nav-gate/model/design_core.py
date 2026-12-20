"""The navigation reducer as the Claude Doc's Pi160 > Core tab specifies it (Option C, Restart only),
small enough to explore exhaustively.

Each field and event names the Core rule it stands for. One `step` call is one
`step(state, event, now)` call in core/state.py: the design makes every event atomic because a
single asyncio loop owns NavState (Pi160 > Worker > Session).

Option C: step() plans and draws in the call that ends a frame, so there is no `planning` slot and
no PlanReady or RenderReady event. A worker process is one session: Restart, CaptureEnded or a
crash exits it, systemd relaunches it, and the new process starts in STARTING with a new SessionId,
seq from 0, the gate closed and both boards relaunched (Core > Restart, Session).

`step` returns the next state and the effects the model tracks: "Ok" (ReplyCommand for Restart),
"SendToBoards" (a frame sent to both boards) and "Watchdog" (the payload-free ping). In LIVE only a step() that draws a frame pings; in STARTING nothing
pings, so a capture stuck opening lets WatchdogSec expire and systemd restarts the unit (Core › Watchdog).

When src/topst_nav/core/ exists, an adapter with the same names (BOUNDS, FRESH,
CLEAN_PAIRS_TO_RESUME, init, events, step, obs) replaces this module; check.py does not change.
"""

from typing import NamedTuple, Optional, Tuple

# Time counts frame_fresh_ms windows; one Tick event is one window. A gap of more than FRESH windows
# between pairs, or a pair older than FRESH when it completes, is stale.
FRESH = 1
CLEAN_PAIRS_TO_RESUME = 3          # Budgets.clean_pairs_to_resume
BOUNDS = {"sessions": 3, "frames_per_session": 8, "time_units": 4}
WATCHDOG_TICKS = 2                 # WatchdogSec in Tick windows: this many Ticks with no ping and systemd restarts

ROUTES = ("R1", "R2", "NoRoute")   # plan() returns Route | NoRoute; R1 and R2 stand for two different routes
AIG_KINDS = ("clean", "person", "reject")    # AigReply with no people, with a person, Reject
D3_KINDS = ("regions", "empty", "reject")    # D3Reply with frame_regions, an empty frame_regions (EMPTY), Reject

MUTANT = None   # set by check.py --mutant; None is the design as written


class State(NamedTuple):
    capture: str                        # Capture: STARTING, LIVE
    session: int                        # SessionId of this worker process (0, 1, ...)
    seq: int                            # newest seq of this process; starts at 0 in each process
    now: int                            # injected clock
    inflight: Optional[Tuple]           # (seq, captured, aig_kind|None, d3_kind|None)  Inflight
    pend: Tuple                         # (aig_pending, d3_pending): seq sent and not yet answered, or None
    shown: Optional[Tuple]              # (seq, route)  Planned: the newest plan
    drawn: Optional[Tuple]              # (seq, route|None)  Drawn: the newest frame drawn; None = no route
    gate: Tuple                         # (clean_pairs, last_captured|None)  Gate
    quiet: int                          # Ticks since the last Watchdog ping, capped at WATCHDOG_TICKS (systemd's view)


class Obs(NamedTuple):
    """What the checker may see: the parts of NavState and view() the properties talk about."""
    capture: str
    session: int
    now: int
    inflight: Optional[Tuple]
    pend: Tuple
    drawn: Optional[Tuple]


def _fresh_process(session: int, now: int) -> State:
    """init(session): capture STARTING, gate closed, nothing inflight, both boards relaunched."""
    return State("STARTING", session, 0, now, None, (None, None), None, None, (0, None), 0)


def init() -> State:
    """Just after the first process start's CaptureStarted."""
    return _fresh_process(0, 0)._replace(capture="LIVE")


def _draw(s: State, seq: int, route: Optional[str]) -> State:
    """Rules: Every frame drawn. step() draws the frame, emits PublishFrame and clears inflight."""
    return s._replace(inflight=None, drawn=(seq, route))


def _hold(s: State, seq: int) -> State:
    """A timeout, a Reject, EMPTY or a person: the gate resets and the frame is drawn without the route."""
    s = s._replace(gate=(0, s.gate[1]))
    if MUTANT == "hold-not-drawn":
        return s._replace(inflight=None)
    return _draw(s, seq, None)


def _complete_pair(s: State, seq: int, captured: int, aig: str, d3: str, route: Optional[str]) -> State:
    last = s.gate[1]
    fresh = last is None or captured - last <= FRESH or MUTANT == "gap-no-reset"
    if d3 == "empty" or aig == "person":                   # Rules: Empty list; a person waited for D3 (mutant only)
        return _hold(s._replace(gate=(0, captured)), seq)
    gate = (min(CLEAN_PAIRS_TO_RESUME, s.gate[0] + 1), captured) if fresh else (0, captured)
    s = s._replace(gate=gate, shown=(seq, route))           # Rules: Plan and draw in step()
    visible = (s.capture == "LIVE" and route != "NoRoute" and gate[0] >= CLEAN_PAIRS_TO_RESUME
               and s.now - captured <= FRESH)               # route_visible()
    if visible:
        return _draw(s, seq, route)
    if MUTANT == "keep-old-route" and route == "NoRoute" and s.drawn is not None and s.drawn[1] is not None:
        return _draw(s, seq, s.drawn[1])                    # a blocked newer plan leaves the old route drawn
    return _draw(s, seq, None)


def _would_complete(s: State, board: str, kind: str) -> bool:
    if s.inflight is None or kind == "reject":
        return False
    seq, _, aig, d3 = s.inflight
    if s.pend[0 if board == "aig" else 1] != seq:
        return False                                        # a late reply never completes a pair
    aig, d3 = (kind, d3) if board == "aig" else (aig, kind)
    return aig is not None and d3 is not None and d3 != "empty" and aig != "person"


def events(s: State):
    b = BOUNDS
    if s.now < b["time_units"]:
        yield ("tick",)
    if s.capture == "STARTING":
        yield ("started",)                  # CaptureStarted
        yield ("frame",)                    # a frame event that no rule names for STARTING: ignored
    if s.capture == "LIVE":
        yield ("started",)                  # a second CaptureStarted, not named for LIVE: ignored
    if s.quiet >= WATCHDOG_TICKS and s.session + 1 < b["sessions"]:
        yield ("watchdog_expired",)         # systemd: WatchdogSec passed with no ping
    # The capture task feeds every BEV-CAM frame, busy boards or not; step() decides whether it is sent.
    # The bound caps frames sent; a frame that arrives while a board is busy sends nothing.
    busy = s.pend != (None, None)
    if s.capture == "LIVE" and (busy or s.seq < b["frames_per_session"]):
        yield ("frame",)
    for board, kinds, i in (("aig", AIG_KINDS, 0), ("d3", D3_KINDS, 1)):
        if s.pend[i] is None:
            continue
        for k in kinds:
            if _would_complete(s, board, k):
                for r in ROUTES:
                    yield (board, k, r)     # the reply completes a pair; step() plans it at once
            else:
                yield (board, k, None)
    if s.inflight is not None:
        _, _, aig, d3 = s.inflight
        if aig is None or d3 is None:
            yield ("timeout",)              # Rules: Board timeout, decided on a Tick; here at any moment
    if s.session + 1 < b["sessions"]:
        yield ("cmd", "Restart")            # any tab, in any capture state
        yield ("ended",)                    # CaptureEnded: a software fault, the same path as Restart


def step(s: State, e) -> Tuple[State, Tuple[str, ...]]:
    if e[0] == "cmd":
        if MUTANT == "restart-rejected-in-starting" and s.capture == "STARTING":
            return s, ("Rejected",)
        # Rules: Commands. ReplyCommand(Ok), then Exit(RESTART): systemd relaunches a new process.
        return _fresh_process(s.session + 1, s.now), ("Ok",)
    if e[0] == "watchdog_expired":
        return _fresh_process(s.session + 1, s.now), ()
    s2 = _next(s, e)
    if s2 == s:
        return s, ()                                        # ignored or dropped: changes nothing, emits nothing
    sent = ("SendToBoards",) if e[0] == "frame" else ()
    drew = s.capture == "LIVE" and s.inflight is not None and s2.inflight is None and s2.session == s.session
    ping = drew or (MUTANT == "starting-pings" and e[0] == "tick" and s.capture == "STARTING")
    return (s2._replace(quiet=0), sent + ("Watchdog",)) if ping else (s2, sent)


def _next(s: State, e) -> State:
    kind = e[0]
    if kind == "tick":
        return s._replace(now=s.now + 1, quiet=min(WATCHDOG_TICKS, s.quiet + 1))
    if kind == "started":
        if s.capture != "STARTING":
            return s                                        # Capture transitions: not named for LIVE
        return s._replace(capture="LIVE")
    if kind == "ended":
        return _fresh_process(s.session + 1, s.now)         # Exit(CAPTURE_ENDED)
    if kind == "frame":
        if s.capture != "LIVE" and not (MUTANT == "frame-in-starting" and s.seq < BOUNDS["frames_per_session"]):
            return s                                        # Capture transitions: frames are named only for LIVE
        busy = s.inflight is not None if MUTANT == "send-while-busy" else s.pend != (None, None)
        if busy:
            return s                                        # Rules: Every frame drawn. Sent only when both boards are free
        q = s.seq + 1
        return s._replace(seq=q, inflight=(q, s.now, None, None), pend=(q, q))   # SendToBoards
    if kind in ("aig", "d3"):
        i = 0 if kind == "aig" else 1
        rseq = s.pend[i]
        pend = (None, s.pend[1]) if i == 0 else (s.pend[0], None)
        s = s._replace(pend=pend)                           # the board is free again, on time or late
        # Rules: Stale results. A reply whose seq is not the inflight frame's only frees its board.
        if s.inflight is None or s.inflight[0] != rseq:
            return s
        seq, captured, aig, d3 = s.inflight
        if e[1] == "reject":
            return _hold(s, seq)
        if kind == "aig" and e[1] == "person" and MUTANT != "no-early-person":
            return _hold(s, seq)                            # Rules: Early person stop, held at once
        aig, d3 = (e[1], d3) if kind == "aig" else (aig, e[1])
        if aig is None or d3 is None:
            return s._replace(inflight=(seq, captured, aig, d3))
        return _complete_pair(s, seq, captured, aig, d3, e[2])
    if kind == "timeout":
        return _hold(s, s.inflight[0])                      # the missing board stays pending
    raise ValueError(e)


def obs(s: State) -> Obs:
    return Obs(s.capture, s.session, s.now, s.inflight, s.pend, s.drawn)
