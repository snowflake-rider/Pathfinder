"""Reducer tables: each past bug and each Core rule as an event sequence with its expected state and effects.

Design doc: Verification › Reducer tables, Software faults on io › Board replies, Liveness, Session identity;
Pi160 › Core › Rules. Bug names are topst-mini's (issues/). Time is the injected now_ns.

The planner, drawing, JPEG decode and reply parsing belong to other packages, so they are faked here: plan()
is a pure function of the obstacles (a WALL region gives NoRoute, a DETOUR region gives R2, else R1) and the
tables assert shown.route == plan(observe(pair)), never geometry.
"""

import json
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import SESSION, VIEW
from topst_nav.core import state
from topst_nav.core.budgets import DEFAULT_BUDGETS, NS_PER_MS
from topst_nav.core.frame import FRAME_SHAPE, Frame
from topst_nav.core.gate import Gate
from topst_nav.core.grid import GridPoint
from topst_nav.core.ids import FrameKey, parse_session_id
from topst_nav.core.plan import NoRoute, Observation, RenderedFrame, Route
from topst_nav.core.replies import AigReply, Box, D3Reply, Pair, Rect, Reject, RejectCounts, RejectReason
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
    Restart,
    RouteStatus,
    SendToBoards,
    Tick,
    Watchdog,
    init,
    route_visible,
    step,
    view,
)

B = DEFAULT_BUDGETS
MS = NS_PER_MS
FRESH = B.frame_fresh_ns
PERIOD = B.frame_period_ms * MS

# ---- Fakes for the boundary other packages own.

ZEROS = np.zeros(FRAME_SHAPE, np.uint8)
ZEROS.setflags(write=False)
PERSON = Box(100, 120, 180, 300)
FLOOR = Rect(153, 192, 206, 237)  # an ordinary frame-detector region (NAV-02's first three frames)
REF = Rect(500, 100, 535, 143)  # a reference-only region
WALL = Rect(0, 249, 639, 293)  # NAV-02's wall: plan() finds no crossing
DETOUR = Rect(364, 192, 417, 237)  # plan() returns R2

# R1 is the route of tests/fixtures/view/live_ready.json; cells are topst-mini's (y down), points Cartesian.
R1_POINTS = ((0, 0), (0.5, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 8), (7.5, 9), (8, 10))
R1 = Route(tuple((x + 0.5, 12.5 - y) for x, y in R1_POINTS))
R2 = Route(((0.5, 12.5), (4.5, 7.5), (8.5, 2.5)))


def fake_plan(obs: Observation):
    return NoRoute() if WALL in obs.obstacles else R2 if DETOUR in obs.obstacles else R1


def fake_to_points(route: Route):
    return tuple(GridPoint(x - 0.5, 12.5 - y) for x, y in route.cells)


def fake_decode(jpeg: bytes, key: FrameKey, captured_ns: int):
    if jpeg.startswith(b"TRUNCATED"):
        return Reject(RejectReason.TRUNCATED, "fake: scan cut short")
    return Frame(key, captured_ns, jpeg, zlib.crc32(jpeg), ZEROS)


def fake_parse_aig(raw: bytes, expect: Frame):
    d = json.loads(raw)
    if "reject" in d:
        return Reject(RejectReason[d["reject"]], "fake")
    return AigReply(expect.key, tuple(Box(*b) for b in d["people"]))


def fake_parse_d3(raw: bytes, expect: Frame):
    d = json.loads(raw)
    if "reject" in d:
        return Reject(RejectReason[d["reject"]], "fake")
    return D3Reply(expect.key, tuple(Rect(*r) for r in d["frame"]), tuple(Rect(*r) for r in d["ref"]))


def aig(*people: Box) -> bytes:
    return json.dumps({"people": [[p.x1, p.y1, p.x2, p.y2] for p in people]}).encode()


def d3(*frame_regions: Rect, ref: tuple[Rect, ...] = ()) -> bytes:
    rects = lambda rs: [[r.x1, r.y1, r.x2, r.y2] for r in rs]  # noqa: E731
    return json.dumps({"frame": rects(frame_regions), "ref": rects(ref)}).encode()


def rejected(reason: RejectReason) -> bytes:
    return json.dumps({"reject": reason.name}).encode()


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    """Every draw() call, as (seq, obstacles, people, route)."""
    draws = []

    def fake_draw(frame, obstacles, people, route):
        draws.append((frame.key.seq, obstacles, people, route))
        return RenderedFrame(frame.key, ZEROS)

    for name, fn in {
        "decode_strict": fake_decode,
        "parse_aig": fake_parse_aig,
        "parse_d3": fake_parse_d3,
        "observe": lambda pair: Observation(pair.d3.frame_regions + pair.d3.reference_regions),
        "plan": fake_plan,
        "draw": fake_draw,
        "to_points": fake_to_points,
    }.items():
        monkeypatch.setattr(state, name, fn)
    return draws


# ---- A rig that feeds events at an injected clock and keeps every step's effects.


@dataclass
class Rig:
    s: state.NavState = field(default_factory=lambda: init(SESSION))
    now: int = 1_000 * MS
    effects: list = field(default_factory=list)

    def feed(self, e, at=None):
        self.now = self.now if at is None else at
        self.s, self.effects = step(self.s, e, self.now, B)
        return self.effects

    def start(self):
        return self.feed(CaptureStarted())

    def frame(self, seq, at=None, jpeg=b"JPEG"):
        return self.feed(FrameCaptured(jpeg + seq.to_bytes(4, "big"), self.now if at is None else at, seq), at)

    def aig(self, seq, raw=None, at=None):
        return self.feed(BoardReplied("aig", seq, aig() if raw is None else raw), at)

    def d3(self, seq, raw=None, at=None):
        return self.feed(BoardReplied("d3", seq, d3(FLOOR) if raw is None else raw), at)

    def pair(self, seq, at=None, aig_raw=None, d3_raw=None):
        """A frame and both replies in the same instant; returns the effects of the reply that ends it."""
        self.frame(seq, at)
        self.aig(seq, aig_raw)
        return self.d3(seq, d3_raw)

    def pairs(self, seqs, gap=PERIOD):
        for q in seqs:
            self.pair(q, self.now + gap)

    def view(self):
        return view(self.s, self.now, B)

    def published(self):
        return [x.view for x in self.effects if isinstance(x, PublishView)]


def kinds(effects):
    return [type(x).__name__ for x in effects]


def live(n_clean=0):
    r = Rig()
    r.start()
    r.pairs(range(n_clean))
    return r


# ---- init and Capture transitions.


def test_init_is_starting_with_the_gate_closed_and_nothing_inflight():
    """Core › Capture transitions: init(session) gives STARTING, a closed gate and no inflight."""
    s = init(SESSION)
    assert s.capture is Capture.STARTING and s.session == SESSION
    assert s.inflight is None and s.aig_pending is None and s.d3_pending is None
    assert s.shown is None and s.drawn is None
    assert s.gate == Gate(0, None) and s.rejects == RejectCounts()
    assert not route_visible(s, 0, B)


def test_capture_started_moves_starting_to_live():
    r = Rig()
    assert kinds(r.start()) == ["PublishView"]
    assert r.s.capture is Capture.LIVE
    assert r.view().capture is Capture.LIVE and r.view().reason is HiddenReason.GATE_CLOSED


def test_starting_view_is_the_starting_fixture():
    """Viewer › ViewState: before any frame, /view says STARTING, gate_closed, everything unknown."""
    expected = json.loads((VIEW / "starting.json").read_text())
    assert json.loads(view(init(SESSION), 0, B).to_json()) == expected


@pytest.mark.parametrize("event", [FrameCaptured(b"JPEG", 0, 0), BoardReplied("aig", 0, aig()), Tick()])
def test_events_starting_does_not_name_change_nothing(event):
    """Core › Capture transitions: frames, replies and Ticks are named only for LIVE; ignored, only PublishView."""
    s = init(SESSION)
    s2, effects = step(s, event, 5 * MS, B)
    assert s2 is s and kinds(effects) == ["PublishView"]


def test_second_capture_started_in_live_changes_nothing():
    r = live(n_clean=2)
    r.frame(2)
    before = r.s
    assert kinds(r.start()) == ["PublishView"] and r.s is before


# ---- STREAM-01 / STREAM-03, Commands and CaptureEnded.


@pytest.mark.parametrize("where", ["starting", "live idle", "live, a frame inflight and no board answering"])
def test_restart_replies_ok_then_exits_in_every_capture_state(where):
    """STREAM-01 (Restart while running) and a stalled producer (STREAM-03): Ok at once, then Exit(RESTART)."""
    r = Rig()
    if where != "starting":
        r.start()
        r.pairs(range(3))
    if where.startswith("live, a frame"):
        r.frame(3, r.now + PERIOD)
        r.feed(Tick(), r.now + 10 * FRESH)  # the timeout holds frame 3; the boards still owe their replies
        r.frame(4, r.now + PERIOD)  # dropped: both boards busy
    before = r.s
    effects = r.feed(CommandReceived(Restart()))
    assert r.s is before
    assert kinds(effects) == ["ReplyCommand", "PublishView", "Exit"]
    assert effects[0] == ReplyCommand("Ok") and effects[-1] == Exit(ExitReason.RESTART)


@pytest.mark.parametrize("live_state", [False, True])
def test_capture_ended_exits_and_changes_nothing_else(live_state):
    """Core › Capture transitions: CaptureEnded emits Exit(CAPTURE_ENDED), no ReplyCommand."""
    r = Rig()
    if live_state:
        r.start()
        r.pairs(range(3))
        r.frame(3)
    before = r.s
    effects = r.feed(CaptureEnded())
    assert r.s is before
    assert kinds(effects) == ["PublishView", "Exit"] and effects[-1] == Exit(ExitReason.CAPTURE_ENDED)


# ---- Early person stop, the gate, Plan and draw in step().


def test_three_fresh_clean_pairs_show_the_route_planned_and_drawn_in_the_completing_step(fakes):
    """Core › Plan and draw in step(): planned, drawn, published, shown and drawn set, inflight cleared."""
    r = live()
    for q in range(3):
        r.frame(q, r.now + PERIOD)
        assert kinds(r.aig(q)) == ["PublishView"]  # half a pair: nothing drawn yet
        effects = r.d3(q, d3(FLOOR, ref=(REF,)))
        assert kinds(effects) == ["PublishFrame", "Watchdog", "PublishView"]
        frame = r.s.shown.pair.frame
        assert r.s.inflight is None and frame.key == FrameKey(SESSION, q)
        assert r.s.shown.pair == Pair(frame, AigReply(frame.key, ()), D3Reply(frame.key, (FLOOR,), (REF,)))
        assert r.s.shown.route == fake_plan(Observation((FLOOR, REF))) == R1
        assert effects[0].frame.key == frame.key and r.s.drawn.key == frame.key
        shows = q == 2
        assert fakes[-1] == (q, (FLOOR, REF), (), R1 if shows else None)
        assert r.view().route_visible is shows
        assert r.s.drawn.route_points == (fake_to_points(R1) if shows else ())
    v = r.view()
    assert v.route_status is RouteStatus.READY and v.reason is None and v.person is PersonState.NONE
    assert v.obstacle_count == 2 and v.seq == 2


def test_person_in_aig_while_d3_pending_hides_the_route_at_once(fakes):
    """Core › Early person stop: held in that step with the people drawn; d3_pending stays set."""
    r = live(n_clean=3)
    assert r.view().route_visible
    r.frame(3, r.now + PERIOD)
    effects = r.aig(3, aig(PERSON))
    assert kinds(effects) == ["PublishFrame", "Watchdog", "PublishView"]
    assert fakes[-1] == (3, (), (PERSON,), None)
    assert r.s.inflight is None and r.s.aig_pending is None and r.s.d3_pending == 3
    assert r.s.gate.clean_pairs == 0 and not route_visible(r.s, r.now, B)
    v = r.view()
    assert (v.seq, v.route_visible, v.reason, v.person, v.obstacle_count) == (3, False, HiddenReason.PERSON, PersonState.SEEN, None)
    assert v.route_points == () and v.rejects == RejectCounts()  # a person is not a Reject


def test_person_after_d3_replied_is_drawn_with_its_regions(fakes):
    r = live(n_clean=3)
    r.frame(3, r.now + PERIOD)
    r.d3(3, d3(FLOOR, ref=(REF,)))
    r.aig(3, aig(PERSON))
    assert fakes[-1] == (3, (FLOOR, REF), (PERSON,), None)
    assert r.view().reason is HiddenReason.PERSON and r.view().obstacle_count == 2


def test_route_returns_only_after_three_more_clean_pairs():
    """Core › Early person stop: each hold resets the count, so three fresh person-free pairs in a row."""
    r = live(n_clean=3)
    r.pair(3, r.now + PERIOD, aig_raw=aig(PERSON))
    r.d3(3)  # D3-G's late reply only frees its board
    shown = []
    for q in (4, 5, 6):
        r.pair(q, r.now + PERIOD)
        shown.append(r.view().route_visible)
    assert shown == [False, False, True]


def test_gap_longer_than_frame_fresh_resets_the_gate():
    """Core › Types (sketch), Gate: pairs more than frame_fresh_ms apart restart the count."""
    r = live()
    r.pair(0, r.now)
    r.pair(1, r.now + FRESH)  # exactly frame_fresh_ms apart: still in a row
    assert r.s.gate.clean_pairs == 2
    r.pair(2, r.now + FRESH + 1)  # 1 ns too late: the count restarts
    assert r.s.gate.clean_pairs == 0 and not r.view().route_visible
    r.pairs((3, 4))
    assert not r.view().route_visible
    r.pair(5, r.now + PERIOD)
    assert r.view().route_visible


def test_drawn_route_goes_stale_after_frame_fresh():
    """Core › Early person stop: a stale input hides the route, even with no new event drawn."""
    r = live(n_clean=3)
    captured = r.s.shown.pair.frame.captured_ns
    assert route_visible(r.s, captured + FRESH, B)
    assert not route_visible(r.s, captured + FRESH + 1, B)
    r.feed(Tick(), captured + FRESH + 1)
    v = r.view()
    assert (v.route_visible, v.route_status, v.reason) == (False, RouteStatus.HIDDEN, HiddenReason.STALE)


def test_pair_completed_after_frame_fresh_is_drawn_without_the_route(fakes):
    r = live(n_clean=3)
    captured = r.now + PERIOD
    r.frame(3, captured)
    r.aig(3)
    r.d3(3, at=captured + FRESH + 1)  # no Tick came in between, so the pair completes, but stale
    assert fakes[-1][3] is None and r.s.drawn.route_points == ()
    assert r.view().reason is HiddenReason.STALE


# ---- NAV-02: a newer plan always wins.


def test_nav02_newer_wall_hides_the_route_in_the_step_that_plans_it(fakes):
    """NAV-02 with a wall: the newer blocked plan draws no route; the old route never comes back."""
    r = live(n_clean=3)
    effects = r.pair(3, r.now + PERIOD, d3_raw=d3(FLOOR, WALL))
    assert r.s.shown.route == NoRoute() and fakes[-1] == (3, (FLOOR, WALL), (), None)
    v = r.view()
    assert (v.seq, v.route_visible, v.route_status, v.reason) == (3, False, RouteStatus.NO_PATH, HiddenReason.NO_PATH)
    assert v.route_points == () and kinds(effects) == ["PublishFrame", "Watchdog", "PublishView"]
    r.pair(4, r.now + PERIOD)
    assert r.view().route_visible and r.view().seq == 4  # a clean pair after NoRoute shows the new plan


def test_nav02_newer_detour_draws_the_new_route():
    r = live(n_clean=3)
    r.pair(3, r.now + PERIOD, d3_raw=d3(FLOOR, DETOUR))
    assert r.s.shown.route == R2 and r.s.drawn.route_points == fake_to_points(R2)


def test_nav02_empty_map_is_held_as_empty_whatever_the_reference_regions(fakes):
    """Core › Empty list: an empty frame_regions holds the frame as Reject(EMPTY); no plan, no route."""
    r = live(n_clean=3)
    shown_before = r.s.shown
    r.pair(3, r.now + PERIOD, d3_raw=d3(ref=(REF,)))
    assert r.s.shown is shown_before  # nothing planned
    assert fakes[-1] == (3, (REF,), (), None)
    assert r.s.rejects[RejectReason.EMPTY] == 1 and r.s.gate.clean_pairs == 0
    v = r.view()
    assert (v.seq, v.reason, v.obstacle_count, v.route_points) == (3, HiddenReason.REJECTED, 1, ())


# ---- Every frame drawn: holds.


@pytest.mark.parametrize(
    "replies, obstacles, people, reason, person",
    [
        pytest.param((("d3", d3(FLOOR, ref=(REF,))), ("tick", None)), (FLOOR, REF), (), HiddenReason.MISSING_REPLY,
                     PersonState.UNKNOWN, id="timeout, AI-G missing"),
        pytest.param((("aig", aig()), ("tick", None)), None, (), HiddenReason.MISSING_REPLY, PersonState.NONE,
                     id="timeout, D3-G missing"),
        pytest.param((("d3", d3(FLOOR)), ("aig", rejected(RejectReason.SCHEMA))), (FLOOR,), (), HiddenReason.REJECTED,
                     PersonState.UNKNOWN, id="AI-G Reject"),
        pytest.param((("aig", aig()), ("d3", rejected(RejectReason.CRC_MISMATCH))), None, (), HiddenReason.REJECTED,
                     PersonState.NONE, id="D3-G Reject"),
        pytest.param((("aig", aig()), ("d3", rejected(RejectReason.NO_REFERENCE))), None, (), HiddenReason.RECALIBRATE,
                     PersonState.NONE, id="D3-G NO_REFERENCE"),
        pytest.param((("aig", aig(PERSON)),), None, (PERSON,), HiddenReason.PERSON, PersonState.SEEN, id="person"),
    ],
)
def test_held_frame_is_drawn_without_the_route_in_the_step_that_holds_it(fakes, replies, obstacles, people, reason, person):
    """Core › Every frame drawn: every D3-G region it has (() if none), the AI-G people, published, cleared.

    obstacles None means D3-G gave no regions: draw() gets () and obstacle_count is None.
    """
    r = live(n_clean=3)
    captured = r.now + PERIOD
    r.frame(3, captured)
    for board, raw in replies:
        effects = r.feed(Tick(), captured + B.board_reply_ns + 1) if board == "tick" else getattr(r, board)(3, raw)
    assert kinds(effects) == ["PublishFrame", "Watchdog", "PublishView"]
    assert effects[0].frame.key == FrameKey(SESSION, 3)
    assert fakes[-1] == (3, obstacles or (), people, None)
    assert r.s.inflight is None and r.s.drawn.key.seq == 3 and r.s.drawn.route_points == ()
    assert r.s.gate.clean_pairs == 0
    v = r.view()
    assert (v.seq, v.route_visible, v.route_points, v.reason, v.person) == (3, False, (), reason, person)
    assert v.obstacle_count == (None if obstacles is None else len(obstacles))


def test_view_after_a_hold_reports_the_held_frame_never_shown():
    """Core › Route points: view() reports drawn, so the held seq and no points, not shown's."""
    r = live(n_clean=3)
    r.pair(3, r.now + PERIOD, aig_raw=aig(PERSON))
    assert r.s.shown.pair.frame.key.seq == 2  # shown keeps the newest plan
    v = r.view()
    assert v.seq == 3 and v.route_points == ()


# ---- Board timeout.


def test_board_timeout_fires_on_the_first_tick_past_the_deadline_and_no_earlier():
    """Core › Board timeout: from captured_ns + board_reply_ms; an earlier Tick holds nothing."""
    r = live(n_clean=3)
    captured = r.now + PERIOD
    r.frame(3, captured)
    r.aig(3)
    for t in (captured + B.tick_ms * MS, captured + B.board_reply_ns):
        assert kinds(r.feed(Tick(), t)) == ["PublishView"] and r.s.inflight is not None
    effects = r.feed(Tick(), captured + B.board_reply_ns + 1)
    assert kinds(effects) == ["PublishFrame", "Watchdog", "PublishView"]
    assert r.view().reason is HiddenReason.MISSING_REPLY and r.s.rejects == RejectCounts()  # a timeout is no Reject
    assert r.s.d3_pending == 3  # D3-G still owes its reply


def test_reply_after_the_deadline_but_before_that_tick_still_completes_the_pair():
    r = live(n_clean=3)
    captured = r.now + PERIOD
    r.frame(3, captured)
    r.aig(3)
    r.d3(3, at=captured + B.board_reply_ns + 10 * MS)
    assert r.s.shown.pair.frame.key.seq == 3 and r.view().route_visible


# ---- Every frame drawn: one frame at a time.


def test_frame_while_a_board_is_busy_starts_nothing_and_sends_nothing():
    """Core › Every frame drawn: inflight only when aig_pending and d3_pending are both None."""
    r = live(n_clean=3)
    r.frame(3, r.now + PERIOD)
    effects = r.frame(4, r.now + PERIOD)
    assert kinds(effects) == ["PublishView"] and r.s.inflight.frame.key.seq == 3


def test_frame_after_a_hold_waits_for_the_late_reply():
    r = live(n_clean=3)
    r.frame(3, r.now + PERIOD)
    r.aig(3, aig(PERSON))  # held; D3-G still owes seq 3
    before = r.s
    assert kinds(r.frame(4, r.now + PERIOD)) == ["PublishView"] and r.s is before
    r.d3(3)
    assert r.s.d3_pending is None
    effects = r.frame(5, r.now + PERIOD)
    assert isinstance(effects[0], SendToBoards) and effects[0].frame.key == FrameKey(SESSION, 5)
    assert (r.s.aig_pending, r.s.d3_pending) == (5, 5)


# ---- Stale results and Software faults › Board replies.


def test_late_reply_to_a_held_frame_frees_only_its_board():
    """Core › Stale results: gate, shown, drawn and rejects do not change."""
    r = live(n_clean=3)
    r.frame(3, r.now + PERIOD)
    r.aig(3, aig(PERSON))
    before = r.s
    effects = r.d3(3, rejected(RejectReason.SCHEMA))  # late and invalid: still not parsed, not counted
    assert kinds(effects) == ["PublishView"]
    assert r.s.d3_pending is None
    assert (r.s.gate, r.s.shown, r.s.drawn, r.s.rejects, r.s.inflight) == (
        before.gate, before.shown, before.drawn, before.rejects, before.inflight
    )


def test_lower_seq_reply_only_frees_its_board_and_keeps_the_gate():
    """Software faults › Board replies: a lower seq is not a Reject and the gate keeps its count."""
    r = live(n_clean=2)
    r.frame(2, r.now + PERIOD)
    r.feed(Tick(), r.now + B.board_reply_ns + 1)  # frame 2 held by a timeout: both boards still owe it
    r.aig(2)
    r.d3(2)  # both late replies only free their boards
    r.pairs((3, 4))
    count = r.s.gate.clean_pairs
    r.frame(5, r.now + PERIOD)
    effects = r.aig(4)  # a lower seq while 5 is inflight
    assert kinds(effects) == ["PublishView"] and r.s.inflight.aig is None and r.s.aig_pending == 5
    assert r.s.gate.clean_pairs == count and r.s.rejects == RejectCounts()


def test_reply_while_nothing_is_inflight_is_dropped():
    r = live(n_clean=3)
    before = r.s
    assert kinds(r.aig(7)) == ["PublishView"] and r.s is before


@pytest.mark.parametrize(
    "board, raw, reason",
    [
        ("aig", None, RejectReason.WRONG_SEQ),
        ("aig", rejected(RejectReason.SCHEMA), RejectReason.SCHEMA),
        ("d3", rejected(RejectReason.SCHEMA), RejectReason.SCHEMA),
        ("aig", rejected(RejectReason.CRC_MISMATCH), RejectReason.CRC_MISMATCH),
        ("d3", rejected(RejectReason.CRC_MISMATCH), RejectReason.CRC_MISMATCH),
        ("aig", rejected(RejectReason.WRONG_CLASS), RejectReason.WRONG_CLASS),
    ],
)
def test_invalid_reply_is_a_reject_that_hides_the_route_resets_the_gate_and_is_counted(board, raw, reason):
    """Software faults › Board replies: higher seq is WRONG_SEQ; bad schema and CRC mismatch are Rejects."""
    r = live(n_clean=3)
    assert r.view().route_visible
    r.frame(3, r.now + PERIOD)
    seq = 4 if reason is RejectReason.WRONG_SEQ else 3
    effects = getattr(r, board)(seq, raw)
    assert kinds(effects) == ["PublishFrame", "Watchdog", "PublishView"]
    assert r.s.rejects[reason] == 1 and sum(r.s.rejects.counts) == 1
    assert r.s.gate.clean_pairs == 0 and not r.view().route_visible
    assert r.view().reason is HiddenReason.REJECTED and r.view().rejects.to_json()[reason.value] == 1


# ---- NAV-03: a damaged JPEG.


def test_nav03_damaged_jpeg_reaches_no_board_and_resets_the_gate():
    """NAV-03: decode_strict's Reject is counted, nothing is sent, and three clean pairs are needed again."""
    r = live(n_clean=3)
    effects = r.frame(3, r.now + PERIOD, jpeg=b"TRUNCATED")
    assert kinds(effects) == ["PublishView"]
    assert r.s.inflight is None and (r.s.aig_pending, r.s.d3_pending) == (None, None)
    assert r.s.rejects[RejectReason.TRUNCATED] == 1 and r.s.gate.clean_pairs == 0
    assert not r.view().route_visible
    shown = []
    for q in (4, 5, 6):
        r.pair(q, r.now + PERIOD)
        shown.append(r.view().route_visible)
    assert shown == [False, False, True]


# ---- Liveness (Core › Watchdog).


def test_tick_that_draws_nothing_never_pings():
    r = live(n_clean=3)
    r.frame(3, r.now + PERIOD)
    assert not any(isinstance(x, Watchdog) for x in r.feed(Tick(), r.now + MS))
    r.aig(3)
    r.d3(3)
    assert not any(isinstance(x, Watchdog) for x in r.feed(Tick(), r.now + MS))  # nothing inflight


def test_a_run_of_held_frames_keeps_the_watchdog_fed():
    r = live()
    for q in range(5):
        r.frame(q, r.now + PERIOD)
        effects = r.aig(q, aig(PERSON)) if q % 2 else r.d3(q, rejected(RejectReason.SCHEMA))
        assert effects.count(Watchdog()) == 1
        r.feed(BoardReplied("d3" if q % 2 else "aig", q, b"{}"))  # the late reply frees its board
    assert r.s.gate.clean_pairs == 0


def test_nothing_pings_in_starting():
    s = init(SESSION)
    for e in (Tick(), FrameCaptured(b"JPEG", 0, 0), BoardReplied("d3", 0, d3(FLOOR)), CommandReceived(Restart())):
        assert not any(isinstance(x, Watchdog) for x in step(s, e, 0, B)[1])


# ---- Session identity.


def test_each_process_keys_its_frames_with_its_own_session_from_seq_0():
    """Core › Session: (session, seq) stays unique across a Restart because the new process has a new SessionId."""
    other = parse_session_id("0123456789abcdef0123456789abcdef")
    keys = []
    for sid in (SESSION, other):
        r = Rig(init(sid))
        r.start()
        keys.append(r.frame(0)[0].frame.key)
    assert keys == [FrameKey(SESSION, 0), FrameKey(other, 0)] and keys[0] != keys[1]


# ---- Viewer › ViewState: the P0 examples are one run.


def test_live_person_and_recalibrate_fixtures_come_from_one_run():
    """CRC reject at 38, clean 39 to 42 (route), a person at 43 with D3-G pending, NO_REFERENCE at 44."""
    fixture = lambda name: json.loads((VIEW / f"{name}.json").read_text())  # noqa: E731
    r = live()
    r.pair(38, r.now + PERIOD, d3_raw=rejected(RejectReason.CRC_MISMATCH))
    r.d3(38)  # nothing pending: dropped, not counted
    r.pairs(range(39, 42))
    r.pair(42, r.now + PERIOD, d3_raw=d3(FLOOR, ref=(REF,)))
    assert json.loads(r.view().to_json()) == fixture("live_ready")
    r.frame(43, r.now + PERIOD)
    r.aig(43, aig(PERSON))
    assert json.loads(r.view().to_json()) == fixture("person")
    r.d3(43)
    r.frame(44, r.now + PERIOD)
    r.aig(44)
    r.d3(44, rejected(RejectReason.NO_REFERENCE))
    assert json.loads(r.view().to_json()) == fixture("recalibrate")
