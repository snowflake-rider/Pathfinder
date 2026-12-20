"""Gate properties (design doc: Verification › Property tests, Gate; Pi160 › Core › Rules).

The planner, drawing, JPEG decode and reply parsing are faked on topst_nav.core.state, so only the reducer
and the gate run. Expected outcomes come from the requirement, counted in this file, never from gate code.
"""

import zlib
from dataclasses import dataclass, field

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import SESSION
from topst_nav.core import state
from topst_nav.core.budgets import DEFAULT_BUDGETS, NS_PER_MS, Budgets
from topst_nav.core.frame import FRAME_SHAPE, Frame
from topst_nav.core.gate import Gate, gate_after, gate_open
from topst_nav.core.grid import GridPoint
from topst_nav.core.ids import FrameKey
from topst_nav.core.plan import NoRoute, Observation, RenderedFrame, Route
from topst_nav.core.replies import AigReply, Box, D3Reply, Missing, Pair, Rect, Reject, RejectReason
from topst_nav.core.state import (
    BoardReplied,
    CaptureStarted,
    FrameCaptured,
    HiddenReason,
    PublishFrame,
    PublishView,
    Tick,
    init,
    route_visible,
    step,
)

# ---- Fakes: cheap, pure stand-ins for the parts other packages own.

ZEROS = np.zeros(FRAME_SHAPE, np.uint8)
ZEROS.setflags(write=False)
CLEAN_RECT = Rect(0, 0, 5, 5)
NOROUTE_RECT = Rect(1, 1, 6, 6)  # fake_plan answers NoRoute when it sees this region
PERSON_BOX = Box(0, 0, 10, 10)
AIG_KINDS = ("clean", "person", "SCHEMA", "CRC_MISMATCH", "WRONG_CLASS")
D3_KINDS = ("clean", "noroute", "empty", "SCHEMA", "CRC_MISMATCH", "NO_REFERENCE")
PLANNED_KINDS = frozenset({"clean", "noroute"})  # every other kind holds the frame


def fake_decode(jpeg, key, now_ns):
    if jpeg.startswith(b"BAD"):
        return Reject(RejectReason.TRUNCATED, "fake damaged jpeg")
    return Frame(key, now_ns, jpeg, zlib.crc32(jpeg), ZEROS)


def fake_parse_aig(raw, expect):
    kind = raw.decode()
    if kind == "clean":
        return AigReply(expect.key, ())
    if kind == "person":
        return AigReply(expect.key, (PERSON_BOX,))
    return Reject(RejectReason(kind), "fake")


def fake_parse_d3(raw, expect):
    kind = raw.decode()
    if kind == "clean":
        return D3Reply(expect.key, (CLEAN_RECT,), ())
    if kind == "noroute":
        return D3Reply(expect.key, (NOROUTE_RECT,), ())
    if kind == "empty":
        return D3Reply(expect.key, (), (CLEAN_RECT,))  # a reference region never lifts the EMPTY block
    return Reject(RejectReason(kind), "fake")


FAKES = {
    "decode_strict": fake_decode,
    "parse_aig": fake_parse_aig,
    "parse_d3": fake_parse_d3,
    "observe": lambda pair: Observation(pair.d3.frame_regions + pair.d3.reference_regions),
    "plan": lambda obs: NoRoute() if NOROUTE_RECT in obs.obstacles else Route(((0.5, 12.5), (8.5, 2.5))),
    "draw": lambda frame, obstacles, people, route: RenderedFrame(frame.key, ZEROS),
    "to_points": lambda route: (GridPoint(0.0, 0.0), GridPoint(8.0, 10.0)),
}


@pytest.fixture(autouse=True, scope="module")
def fakes():
    with pytest.MonkeyPatch.context() as mp:
        for name, fn in FAKES.items():
            mp.setattr(state, name, fn)
        yield


@st.composite
def budgets(draw):
    board = draw(st.integers(1, 300))
    period = draw(st.integers(1, 100))
    plan_ms = draw(st.integers(1, 50))
    b = Budgets(
        frame_fresh_ms=period + board + plan_ms + draw(st.integers(0, 200)),
        board_reply_ms=board,
        plan_ms=plan_ms,
        frame_period_ms=period,
        clean_pairs_to_resume=draw(st.integers(1, 5)),
        tick_ms=draw(st.integers(1, board)),
    )
    b.validate()
    return b


any_budgets = st.one_of(st.just(DEFAULT_BUDGETS), budgets())

# ---- Random event sequences, as actions resolved against the state at the time they run.


@st.composite
def action(draw):
    tag = draw(st.sampled_from(["frame", "cycle", "cycle", "streak", "reply", "reply", "tick", "wait"]))
    if tag == "streak":  # clean cycles one frame period apart, so random runs reach a shown route
        return ("streak", draw(st.integers(1, 5)))
    if tag == "frame":
        return ("frame", draw(st.integers(0, 60)), draw(st.sampled_from([False] * 5 + [True])))
    if tag == "cycle":  # a frame and a reply from each board to the seq it owes
        aig = draw(st.sampled_from(("clean",) * 4 + AIG_KINDS))
        d3 = draw(st.sampled_from(("clean",) * 4 + D3_KINDS))
        return ("cycle", draw(st.integers(0, 60)), aig, d3)
    if tag == "reply":
        board = draw(st.sampled_from(["aig", "d3"]))
        kind = draw(st.sampled_from(AIG_KINDS if board == "aig" else D3_KINDS))
        target = draw(st.sampled_from(["owed", "owed", "lower", "higher"]))
        return ("reply", draw(st.integers(0, 40)), board, target, kind)
    if tag == "tick":
        return ("tick", draw(st.booleans()))  # True: past the inflight frame's board deadline
    return ("wait", draw(st.sampled_from([5, 50, 101, 200])))  # percent of frame_fresh


@dataclass
class Run:
    b: Budgets
    s: object = None
    now: int = 10**12
    next_seq: int = 0

    def reply_seq(self, board, target):
        owed = self.s.aig_pending if board == "aig" else self.s.d3_pending
        base = owed if owed is not None else self.s.inflight.frame.key.seq if self.s.inflight else max(0, self.next_seq - 1)
        return {"owed": base, "lower": max(0, base - 1), "higher": base + 1}[target]

    def frame(self, dt_ms, damaged):
        self.now += dt_ms * NS_PER_MS
        seq, self.next_seq = self.next_seq, self.next_seq + 1
        return FrameCaptured((b"BAD" if damaged else b"JPG") + seq.to_bytes(4, "big"), self.now, seq)

    def events(self, a):
        """Yield the action's events one at a time; each reads the state the previous one left."""
        if a[0] == "frame":
            yield self.frame(a[1], a[2])
        elif a[0] == "cycle":
            yield self.frame(a[1], False)
            yield BoardReplied("aig", self.reply_seq("aig", "owed"), a[2].encode())
            yield BoardReplied("d3", self.reply_seq("d3", "owed"), a[3].encode())
        elif a[0] == "streak":
            for _ in range(a[1]):
                yield from self.events(("cycle", self.b.frame_period_ms, "clean", "clean"))
        elif a[0] == "reply":
            self.now += a[1] * NS_PER_MS
            yield BoardReplied(a[2], self.reply_seq(a[2], a[3]), a[4].encode())
        elif a[0] == "tick":
            inf = self.s.inflight
            if a[1] and inf is not None:
                self.now = max(self.now, inf.frame.captured_ns + self.b.board_reply_ns + 1)
            yield Tick()
        else:
            self.now += a[1] * self.b.frame_fresh_ns // 100 + 1


# ---- 1. The gate opens on exactly the clean_pairs_to_resume-th fresh, person-free pair in a row.


gate_inputs = st.lists(
    st.one_of(
        st.just(("missing",)),
        st.tuples(
            st.just("pair"),
            st.booleans(),  # person
            st.booleans(),  # empty frame_regions
            st.one_of(st.sampled_from(["exact", "over"]), st.integers(0, 60)),  # gap: see gap_ns
        ),
    ),
    max_size=40,
)


def gap_ns(gap, fresh):
    """"exact" is frame_fresh to the ns, "over" one ns more, an int k is k/30 of frame_fresh (0 to 2x)."""
    return {"exact": fresh, "over": fresh + 1}.get(gap) if isinstance(gap, str) else gap * fresh // 30


@given(any_budgets, gate_inputs)
def test_gate_opens_on_exactly_the_last_clean_pair(b, inputs):
    n, fresh = b.clean_pairs_to_resume, b.frame_fresh_ns
    g = Gate(0, None)
    ref_count, ref_last, t = 0, None, 0
    for i, item in enumerate(inputs):
        key = FrameKey(SESSION, i)
        if item[0] == "missing":
            g = gate_after(g, Missing(key), b)
            ref_count = 0
        else:
            _, person, empty, gap = item
            t += gap_ns(gap, fresh)
            frame = Frame(key, t, b"JPG", zlib.crc32(b"JPG"), ZEROS)
            pair = Pair(frame, AigReply(key, (PERSON_BOX,) if person else ()), D3Reply(key, () if empty else (CLEAN_RECT,), ()))
            g = gate_after(g, pair, b)
            counts = not person and not empty and (ref_last is None or t - ref_last <= fresh)
            ref_count = ref_count + 1 if counts else 0
            ref_last = t
        assert gate_open(g, b) == (ref_count >= n), (i, item, ref_count, g)
        assert g.last_captured_ns == ref_last
        assert 0 <= g.clean_pairs <= n


def test_gate_boundary_gap_is_fresh():
    """A gap of exactly frame_fresh still counts; one ns more resets."""
    b = DEFAULT_BUDGETS
    g = Gate(0, None)
    for i in range(b.clean_pairs_to_resume):
        key = FrameKey(SESSION, i)
        frame = Frame(key, i * b.frame_fresh_ns, b"JPG", 0, ZEROS)
        g = gate_after(g, Pair(frame, AigReply(key, ()), D3Reply(key, (CLEAN_RECT,), ())), b)
    assert gate_open(g, b)
    key = FrameKey(SESSION, 99)
    late = Frame(key, g.last_captured_ns + b.frame_fresh_ns + 1, b"JPG", 0, ZEROS)
    assert not gate_open(gate_after(g, Pair(late, AigReply(key, ()), D3Reply(key, (CLEAN_RECT,), ())), b), b)


# ---- 2. route_visible is false on a stale input, a missing or invalid reply, or a person.

HELD_REASONS = frozenset({HiddenReason.PERSON, HiddenReason.MISSING_REPLY, HiddenReason.REJECTED, HiddenReason.RECALIBRATE})


@dataclass
class Watch:
    """What the test knows from the events it fed: each inflight frame's replies and every frame drawn."""

    got: dict = field(default_factory=dict)  # seq -> {board: kind} for the inflight frame
    log: list = field(default_factory=list)  # (planned, has_route, captured_ns) per frame drawn or rejected at decode
    last_drawn_ns: int | None = None


def check_step(w, pre, e, now, s2, effects, b):
    n, fresh = b.clean_pairs_to_resume, b.frame_fresh_ns
    inf = pre.inflight
    if isinstance(e, BoardReplied) and inf is not None:
        seq = inf.frame.key.seq
        owed = pre.aig_pending if e.board == "aig" else pre.d3_pending
        replies = w.got.setdefault(seq, {})
        if e.seq == seq and owed == e.seq and e.board not in replies:
            replies[e.board] = e.raw.decode()
        elif e.seq > seq:
            replies[e.board] = "WRONG_SEQ"  # never sent: invalid
    if isinstance(e, FrameCaptured) and e.jpeg.startswith(b"BAD") and pre.aig_pending is None and pre.d3_pending is None:
        w.log.append((False, False, e.captured_ns))  # damaged JPEG: a missing input, nothing drawn

    views = [x.view for x in effects if isinstance(x, PublishView)]
    assert len(views) == 1
    v = views[0]
    visible = route_visible(s2, now, b)
    assert v.route_visible == visible

    drew = any(isinstance(x, PublishFrame) for x in effects)
    if drew:
        assert inf is not None, "a frame was drawn with nothing inflight"
        kinds = w.got.get(inf.frame.key.seq, {})
        held = isinstance(e, Tick) or any(k not in PLANNED_KINDS for k in kinds.values())
        w.log.append((not held, not held and kinds.get("d3") == "clean", inf.frame.captured_ns))
        w.last_drawn_ns = inf.frame.captured_ns
        if held:
            assert not visible, (e, kinds)
            assert v.to_dict()["route_points"] == []
            assert v.reason in HELD_REASONS, (v.reason, kinds)

    if w.last_drawn_ns is not None and now - w.last_drawn_ns > fresh:
        assert not visible, "route shown for a drawn frame older than frame_fresh"
    if visible:
        last = w.log[-n:]
        assert len(last) == n and all(planned for planned, _, _ in last), w.log
        assert last[-1][1], "route shown while the newest drawn frame has no route"
        assert all(b2[2] - a2[2] <= fresh for a2, b2 in zip(last, last[1:])), "route shown after a gap between pairs"
        assert v.route_points != ()
    return visible


def run_live(b, acts):
    r = Run(b)
    r.s, _ = step(init(SESSION), CaptureStarted(), r.now, b)
    w = Watch()
    shown = []
    for a in acts:
        for e in r.events(a):
            pre = r.s
            r.s, effects = step(pre, e, r.now, b)
            shown.append(check_step(w, pre, e, r.now, r.s, effects, b))
    return r, shown


@given(any_budgets, st.lists(action(), max_size=30))
def test_route_hidden_on_stale_missing_invalid_or_person(b, acts):
    run_live(b, acts)


@given(st.lists(action(), max_size=10))
def test_route_never_visible_while_starting(acts):
    b = DEFAULT_BUDGETS
    r = Run(b, init(SESSION))
    for a in acts:
        for e in r.events(a):
            r.s, _ = step(r.s, e, r.now, b)
            assert not route_visible(r.s, r.now, b)


def test_three_fresh_clean_pairs_show_the_route():
    """The non-vacuous side: clean_pairs_to_resume fresh clean pairs show the route on the last one, not before."""
    b = DEFAULT_BUDGETS
    acts = [("cycle", b.frame_period_ms, "clean", "clean")] * b.clean_pairs_to_resume
    r, shown = run_live(b, acts)
    per_pair = shown[2::3]  # each cycle is frame, aig, d3; the d3 reply completes the pair
    assert per_pair == [False] * (b.clean_pairs_to_resume - 1) + [True]
    assert route_visible(r.s, r.now, b)


def test_person_after_route_hides_it_until_three_more_pairs():
    b = DEFAULT_BUDGETS
    n = b.clean_pairs_to_resume
    acts = [("cycle", b.frame_period_ms, "clean", "clean")] * n
    acts += [("cycle", b.frame_period_ms, "person", "clean")]
    acts += [("cycle", b.frame_period_ms, "clean", "clean")] * n
    _, shown = run_live(b, acts)
    # events: n clean cycles, then the person cycle (AI-G's reply holds it at once), then n clean cycles
    assert shown[3 * n - 1]
    assert not any(shown[3 * n + 1 : -1])
    assert shown[-1]


def test_stale_route_hides_on_the_next_step():
    b = DEFAULT_BUDGETS
    r, shown = run_live(b, [("streak", b.clean_pairs_to_resume), ("wait", 101), ("tick", False)])
    assert shown[-2] and not shown[-1]
    assert state.view(r.s, r.now, b).reason is HiddenReason.STALE


def test_stale_route_hides_without_new_events():
    b = DEFAULT_BUDGETS
    r, shown = run_live(b, [("cycle", b.frame_period_ms, "clean", "clean")] * b.clean_pairs_to_resume)
    assert shown[-1]
    pair_ns = r.s.shown.pair.frame.captured_ns
    assert route_visible(r.s, pair_ns + b.frame_fresh_ns, b)
    assert not route_visible(r.s, pair_ns + b.frame_fresh_ns + 1, b)
