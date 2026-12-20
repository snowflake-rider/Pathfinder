"""Commands, capture transitions, session and ViewState properties (design doc: Verification › Property tests,
Commands; Pi160 › Core › Commands, Capture transitions, Session, Route points).

The planner, drawing, JPEG decode and reply parsing are faked on topst_nav.core.state, so only the reducer runs.
"""

import json
import zlib
from dataclasses import dataclass

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import SESSION
from topst_nav.core import state
from topst_nav.core.budgets import DEFAULT_BUDGETS, NS_PER_MS, Budgets
from topst_nav.core.frame import FRAME_SHAPE, Frame
from topst_nav.core.grid import GridPoint
from topst_nav.core.ids import parse_session_id
from topst_nav.core.plan import NoRoute, Observation, RenderedFrame, Route
from topst_nav.core.replies import AigReply, Box, D3Reply, Rect, Reject, RejectReason
from topst_nav.core.state import (
    BoardReplied,
    Capture,
    CaptureEnded,
    CaptureStarted,
    CommandReceived,
    Exit,
    ExitReason,
    FrameCaptured,
    PublishFrame,
    PublishView,
    ReplyCommand,
    Restart,
    SendToBoards,
    Tick,
    ViewState,
    init,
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
        return D3Reply(expect.key, (), (CLEAN_RECT,))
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
sessions = st.text("0123456789abcdef", min_size=32, max_size=32).map(parse_session_id)

# ---- Random event sequences, as actions resolved against the state at the time they run.
# "start" feeds CaptureStarted, which LIVE does not list; Restart and CaptureEnded end a run, so they come last.


@st.composite
def action(draw):
    tag = draw(st.sampled_from(["frame", "cycle", "cycle", "streak", "reply", "reply", "tick", "wait", "start"]))
    if tag == "streak":
        return ("streak", draw(st.integers(1, 5)))
    if tag == "frame":
        return ("frame", draw(st.integers(0, 60)), draw(st.sampled_from([False] * 5 + [True])))
    if tag == "cycle":
        aig = draw(st.sampled_from(("clean",) * 4 + AIG_KINDS))
        d3 = draw(st.sampled_from(("clean",) * 4 + D3_KINDS))
        return ("cycle", draw(st.integers(0, 60)), aig, d3)
    if tag == "reply":
        board = draw(st.sampled_from(["aig", "d3"]))
        kind = draw(st.sampled_from(AIG_KINDS if board == "aig" else D3_KINDS))
        target = draw(st.sampled_from(["owed", "owed", "lower", "higher"]))
        return ("reply", draw(st.integers(0, 40)), board, target, kind)
    if tag == "tick":
        return ("tick", draw(st.booleans()))
    if tag == "start":
        return ("start",)
    return ("wait", draw(st.sampled_from([5, 50, 101, 200])))  # percent of frame_fresh


terminal = st.sampled_from([None, CommandReceived(Restart()), CaptureEnded()])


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
        elif a[0] == "start":
            yield CaptureStarted()
        else:
            self.now += a[1] * self.b.frame_fresh_ns // 100 + 1


def run(session, b, acts, last=None, live=True):
    """Every (state before, event, state after, effects) from init(session), through CaptureStarted when live."""
    r = Run(b, init(session))
    steps = []

    def feed(e):
        pre = r.s
        r.s, effects = step(pre, e, r.now, b)
        steps.append((pre, e, r.s, effects))

    if live:
        feed(CaptureStarted())
    for a in acts:
        for e in r.events(a):
            feed(e)
    if last is not None:
        feed(last)
    return r, steps


def views(effects):
    return [x.view for x in effects if isinstance(x, PublishView)]


# ---- 1. Restart: unchanged state, one ReplyCommand("Ok"), then Exit(RESTART) last. CaptureEnded: Exit, no reply.


@given(sessions, any_budgets, st.lists(action(), max_size=25), st.booleans())
def test_restart_and_capture_ended_in_any_state(session, b, acts, live):
    r, _ = run(session, b, acts if live else [], live=live)
    s = r.s
    assert s.capture is (Capture.LIVE if live else Capture.STARTING)

    s2, effects = step(s, CommandReceived(Restart()), r.now, b)
    assert s2 == s
    replies = [i for i, x in enumerate(effects) if isinstance(x, ReplyCommand)]
    assert len(replies) == 1 and effects[replies[0]].result == "Ok"
    assert effects[-1] == Exit(ExitReason.RESTART)
    assert replies[0] < len(effects) - 1
    assert sum(isinstance(x, Exit) for x in effects) == 1

    s3, effects = step(s, CaptureEnded(), r.now, b)
    assert s3 == s
    assert effects[-1] == Exit(ExitReason.CAPTURE_ENDED)
    assert not any(isinstance(x, ReplyCommand) for x in effects)
    assert sum(isinstance(x, Exit) for x in effects) == 1


# ---- 2. An event the capture state does not list changes nothing and publishes only the view.

starting_unlisted = st.one_of(
    st.builds(FrameCaptured, st.binary(min_size=1, max_size=8), st.integers(0, 10**15), st.integers(0, 2**32 - 1)),
    st.builds(
        BoardReplied,
        st.sampled_from(["aig", "d3"]),
        st.integers(0, 2**32 - 1),
        st.sampled_from(AIG_KINDS + D3_KINDS).map(str.encode),
    ),
    st.just(Tick()),
)


@given(sessions, any_budgets, st.lists(starting_unlisted, min_size=1, max_size=10), st.integers(0, 10**15))
def test_unlisted_events_in_starting_change_nothing(session, b, events, now):
    s0 = init(session)
    s = s0
    for e in events:
        s2, effects = step(s, e, now, b)
        assert s2 is s or s2 == s
        assert len(effects) == 1 and isinstance(effects[0], PublishView)
        s = s2
    assert s == s0


@given(sessions, any_budgets, st.lists(action(), max_size=25))
def test_capture_started_in_live_changes_nothing(session, b, acts):
    r, _ = run(session, b, acts)
    s2, effects = step(r.s, CaptureStarted(), r.now, b)
    assert s2 is r.s or s2 == r.s
    assert len(effects) == 1 and isinstance(effects[0], PublishView)


@given(sessions, any_budgets, st.lists(action(), max_size=25))
def test_start_actions_inside_live_runs_change_nothing(session, b, acts):
    """The same rule along whole runs: every CaptureStarted fed in LIVE leaves the state as it was."""
    _, steps = run(session, b, acts)
    for pre, e, post, effects in steps[1:]:
        if isinstance(e, CaptureStarted):
            assert post == pre and len(effects) == 1 and isinstance(effects[0], PublishView)


# ---- 3. Every ViewState step() emits has path [] and motion_clearance null, and exactly the JSON keys.


@given(sessions, any_budgets, st.lists(action(), max_size=30), terminal, st.booleans())
def test_every_view_has_no_motion_fields(session, b, acts, last, live):
    _, steps = run(session, b, acts, last, live)
    for _, _, _, effects in steps:
        vs = views(effects)
        assert len(vs) == 1
        d = vs[0].to_dict()
        assert d["path"] == [] and d["motion_clearance"] is None
        assert tuple(json.loads(vs[0].to_json())) == ViewState.JSON_KEYS


# ---- 4. The session set by init() never changes, and every frame sent to the boards carries it.


@given(sessions, any_budgets, st.lists(action(), max_size=30), terminal, st.booleans())
def test_session_never_changes(session, b, acts, last, live):
    _, steps = run(session, b, acts, last, live)
    sent = 0
    for _, _, post, effects in steps:
        assert post.session == session
        for x in effects:
            if isinstance(x, SendToBoards):
                sent += 1
                assert x.frame.key.session == session
            elif isinstance(x, PublishFrame):
                assert x.frame.key.session == session
            elif isinstance(x, PublishView):
                assert x.view.session_id == session
    assert sent <= sum(isinstance(e, FrameCaptured) for _, e, _, _ in steps)


def test_session_reaches_the_boards():
    """The non-vacuous side: a LIVE frame is sent, keyed by the session init() was given."""
    session = parse_session_id("0123456789abcdef0123456789abcdef")
    _, steps = run(session, DEFAULT_BUDGETS, [("cycle", 33, "clean", "clean")])
    sent = [x for _, _, _, effects in steps for x in effects if isinstance(x, SendToBoards)]
    assert len(sent) == 1 and sent[0].frame.key.session == session != SESSION
