"""Exhaustive check of the navigation gate promises.

Explores every order of events up to the bounds in the model's BOUNDS, breadth first, and checks
seven properties after every step. On a violation it prints the shortest event sequence that
reaches it. Exit 0: all hold. Exit 1: a property failed. Exit 2: a mutant was not caught.

    python3 -I check.py                           # check the model of the Core tab
    python3 -I check.py --mutant keep-old-route   # check one deliberately broken variant (must fail)
    python3 -I check.py --mutants                 # every mutant must fail, then the real model must pass
"""

import argparse
import importlib.util
import sys
import time
from collections import deque
from pathlib import Path
from typing import NamedTuple, Optional

HERE = Path(__file__).resolve().parent
MUTANTS = {
    "keep-old-route": ("drawn-is-newest-plan", "a newer plan that finds no route draws the old route again"),
    "no-early-person": ("visible-only-when-trusted", "a person in AI-G with D3-G pending does not hold the frame at once"),
    "gap-no-reset": ("visible-only-when-trusted", "a gap longer than frame_fresh_ms does not reset the gate"),
    "hold-not-drawn": ("every-ended-frame-drawn", "a held frame leaves inflight without being drawn"),
    "send-while-busy": ("boards-free-before-send", "a new frame is sent while a board still owes a late reply"),
    "restart-rejected-in-starting": ("restart-always-ok", "a Restart while capture is STARTING is refused"),
    "frame-in-starting": ("unlisted-event-changes-nothing", "a frame captured in STARTING is sent to the boards"),
    "starting-pings": ("watchdog-only-on-draw", "a Tick in STARTING pings, so a stuck capture is never restarted"),
}


def load_impl(name: str):
    path = HERE / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- The specification: what the promises mean, kept apart from how the model implements them.

class Ghost(NamedTuple):
    clean_streak: int              # complete, clean, fresh pairs in a row, capped at the resume count
    last_pair: Optional[int]       # capture time of the last complete pair in this session
    clean_keys: frozenset          # seqs of this session whose pair was clean
    last_plan: Optional[tuple]     # (seq, route) of the newest plan in this session
    pend: tuple                    # (aig, d3): seq each board still owes a reply for, or None


G0 = Ghost(0, None, frozenset(), None, (None, None))


def ghost_after(m, g: Ghost, before, e, after, effects) -> Ghost:
    if after.session != before.session:
        return G0                                                # Restart or CaptureEnded: a new process
    k = e[0]
    if k == "frame":
        if "SendToBoards" not in effects:
            return g                                             # an ignored or dropped frame sends nothing
        q = after.inflight[0]
        return g._replace(pend=(q, q))
    if k == "timeout":
        return g._replace(clean_streak=0)
    if k not in ("aig", "d3"):
        return g
    i = 0 if k == "aig" else 1
    owed = g.pend[i]
    pend = (None, g.pend[1]) if i == 0 else (g.pend[0], None)
    g = g._replace(pend=pend)
    f = before.inflight
    if f is None or f[0] != owed:
        return g                                                 # a late reply only frees its board
    seq, captured, aig, d3 = f
    if e[1] == "reject" or (k == "aig" and e[1] == "person"):
        return g._replace(clean_streak=0)
    aig, d3 = (e[1], d3) if k == "aig" else (aig, e[1])
    if aig is None or d3 is None:
        return g                                                 # pair not complete yet
    if d3 == "empty" or aig == "person":
        return g._replace(clean_streak=0, last_pair=captured)
    fresh = g.last_pair is None or captured - g.last_pair <= m.FRESH
    g = g._replace(last_pair=captured, last_plan=(seq, e[2]))
    if fresh:
        return g._replace(clean_streak=min(m.CLEAN_PAIRS_TO_RESUME, g.clean_streak + 1), clean_keys=g.clean_keys | {seq})
    return g._replace(clean_streak=0)


def draws(before, after) -> bool:
    return before.inflight is not None and after.inflight is None and after.session == before.session


UNLISTED = {"STARTING": {"frame"}, "LIVE": {"started"}}   # events Core names for no rule in that state


def violations(m, s, before, e, s2, after, effects, g_before, g_after):
    route = None if after.drawn is None else after.drawn[1]
    if route is not None and after.inflight is not None and after.inflight[2] == "person":
        yield "visible-only-when-trusted"                        # a person is known, yet the route is on screen
    if draws(before, after):
        if after.drawn is None or after.drawn[0] != before.inflight[0]:
            yield "every-ended-frame-drawn"
        elif route is not None:
            captured = before.inflight[1]
            if not (after.capture == "LIVE" and route != "NoRoute" and after.drawn[0] in g_after.clean_keys
                    and g_after.clean_streak >= m.CLEAN_PAIRS_TO_RESUME and after.now - captured <= m.FRESH):
                yield "visible-only-when-trusted"
            if (after.drawn[0], route) != g_after.last_plan:
                yield "drawn-is-newest-plan"
    if "SendToBoards" in effects and g_before.pend != (None, None):
        yield "boards-free-before-send"                          # step() sent a frame while a board still owes a reply
    if e[0] in ("cmd", "watchdog_expired"):
        fresh = (after.session == before.session + 1 and after.capture == "STARTING" and after.drawn is None
                 and after.inflight is None and after.pend == (None, None))
        if (e[0] == "cmd" and "Ok" not in effects) or not fresh:
            yield "restart-always-ok"
    if e[0] in UNLISTED.get(before.capture, ()) and (s2 != s or effects):
        yield "unlisted-event-changes-nothing"
    if e[0] not in ("cmd", "watchdog_expired"):
        should_ping = before.capture == "LIVE" and draws(before, after)
        if ("Watchdog" in effects) != should_ping:
            yield "watchdog-only-on-draw"


# Things a correct run must be able to reach. If one is never reached the bounds are too small and
# a PASS would be vacuous, so it counts as a failure.
def _r(o):
    return None if o.drawn is None else o.drawn[1]


WITNESSES = {
    "route-drawn": lambda before, e, after: draws(before, after) and _r(after) is not None,
    "newer-plan-changes-route": lambda before, e, after: draws(before, after) and _r(before) is not None
        and _r(after) is not None and _r(before) != _r(after),
    "newer-plan-hides-route": lambda before, e, after: draws(before, after) and _r(before) is not None
        and len(e) > 2 and e[2] == "NoRoute",
    "person-hides-route-at-once": lambda before, e, after: e[:2] == ("aig", "person") and _r(before) is not None
        and draws(before, after),
    "timeout-draws-held-frame": lambda before, e, after: e[0] == "timeout" and draws(before, after),
    "late-reply-frees-board": lambda before, e, after: e[0] in ("aig", "d3") and before.inflight is None,
    "frame-waits-for-busy-board": lambda before, e, after: e[0] == "frame" and before.capture == "LIVE"
        and before.inflight is None and before.pend != (None, None),   # a frame reaches step() while a late reply is owed
    "restart-while-starting": lambda before, e, after: e[0] == "cmd" and before.capture == "STARTING",
    "unlisted-frame-ignored-in-starting": lambda before, e, after: e[0] == "frame" and before.capture == "STARTING",
    "watchdog-restarts-stuck-starting": lambda before, e, after: e[0] == "watchdog_expired"
        and before.capture == "STARTING",
    "route-drawn-in-second-session": lambda before, e, after: draws(before, after) and _r(after) is not None
        and after.session == 1,
}


# ---- Exploration.

def words(e) -> str:
    k = e[0]
    if k == "tick":
        return "one frame_fresh_ms window passes (Tick)"
    if k == "frame":
        return "BEV-CAM frame captured (FrameCaptured)"
    if k == "aig":
        w = {"clean": "AI-G replies: no person", "person": "AI-G replies: a person",
             "reject": "AI-G reply is invalid (Reject)"}[e[1]]
    elif k == "d3":
        w = {"regions": "D3-G replies with floor regions", "empty": "D3-G replies with an empty list",
             "reject": "D3-G reply is invalid (Reject)"}[e[1]]
    if k in ("aig", "d3"):
        return w + " (BoardReplied)" + (f"; step() plans {e[2]} and draws" if e[2] else "")
    if k == "timeout":
        return "a board reply is missing (board timeout on Tick)"
    if k == "ended":
        return "capture closes (CaptureEnded): Exit, systemd starts a new process"
    if k == "started":
        return "capture opens (CaptureStarted)"
    if k == "watchdog_expired":
        return "WatchdogSec passes with no ping: systemd restarts the unit"
    return "a tab presses Restart (CommandReceived)"


def describe(o) -> str:
    inf = "none" if o.inflight is None else f"seq{o.inflight[0]}"
    dr = "none" if o.drawn is None else f"seq{o.drawn[0]} {o.drawn[1] or 'no route'}"
    return f"capture={o.capture} session={o.session} now={o.now} inflight={inf} pending={o.pend} drawn={dr}"


def explore(m, max_states: int):
    start = m.init()
    root = (start, G0)
    parent = {root: None}
    queue = deque([root])
    t0 = time.monotonic()
    reached_witness = set()
    while queue:
        node = queue.popleft()
        s, g = node
        o = m.obs(s)
        for e in m.events(s):
            s2, effects = m.step(s, e)
            o2 = m.obs(s2)
            g2 = ghost_after(m, g, o, e, o2, effects)
            nxt = (s2, g2)
            for w, pred in WITNESSES.items():        # every edge, not only edges to new states
                if w not in reached_witness and pred(o, e, o2):
                    reached_witness.add(w)
            bad = list(violations(m, s, o, e, s2, o2, effects, g, g2))
            if bad:
                return bad[0], trace(parent, node) + [(e, nxt)], len(parent), time.monotonic() - t0, reached_witness
            if nxt in parent:
                continue
            parent[nxt] = (node, e)
            if len(parent) > max_states:
                raise SystemExit(f"state limit {max_states} reached; lower BOUNDS or raise --max-states")
            queue.append(nxt)
    return None, None, len(parent), time.monotonic() - t0, reached_witness


def trace(parent, node):
    steps = []
    while parent[node] is not None:
        prev, e = parent[node]
        steps.append((e, node))
        node = prev
    return list(reversed(steps))


def run_once(mutant: Optional[str], max_states: int, impl: str, quiet: bool = False):
    m = load_impl(impl)
    m.MUTANT = mutant
    bad, tr, n, secs, reached = explore(m, max_states)
    label = f"mutant {mutant}" if mutant else impl
    unreached = sorted(set(WITNESSES) - reached)
    if bad is None and unreached:
        print(f"VACUOUS {label}: never reached {', '.join(unreached)} in {n} states; widen BOUNDS")
        return "vacuous"
    if bad is None:
        if not quiet:
            print(f"PASS {label}: 7 properties hold in all {n} reachable states ({secs:.1f}s); "
                  f"reached {len(reached)}/{len(WITNESSES)} witnesses; bounds {m.BOUNDS}")
        return None
    print(f"FAIL {label}: {bad} after {len(tr)} steps ({n} states, {secs:.1f}s)")
    s = m.init()
    for i, (e, node) in enumerate(tr, 1):
        effects = m.step(s, e)[1]
        print(f"  {i:2}. {words(e)}" + (f": {', '.join(effects)}" if effects else ""))
        print(f"      -> {describe(m.obs(node[0]))}")
        s = node[0]
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", default="design_core", help="module beside this file that implements the reducer")
    ap.add_argument("--mutant", choices=sorted(MUTANTS))
    ap.add_argument("--mutants", action="store_true", help="every mutant must fail, then the impl must pass")
    ap.add_argument("--max-states", type=int, default=4_000_000)
    a = ap.parse_args()
    if a.mutants:
        missed = []
        for name, (prop, what) in MUTANTS.items():
            print(f"--- mutant {name}: {what}; expect {prop} to fail")
            bad = run_once(name, a.max_states, a.impl)
            if bad != prop:
                missed.append(f"{name} (expected {prop}, got {bad})")
        if missed:
            print("MUTANTS NOT CAUGHT: " + ", ".join(missed))
            sys.exit(2)
        print("--- all mutants caught; now the model itself")
    bad = run_once(a.mutant, a.max_states, a.impl)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
