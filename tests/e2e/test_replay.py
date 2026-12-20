# OWNER: P7
"""End to end: `python -m topst_nav replay --scenario NAME`, observed only through GET /view and POST /command.

Design doc: Verification (View poll, Commands), Viewer › ViewState, Pi160 › Core (gate, Restart, Session).
Every view is checked by harness.check_view (path [] and motion_clearance null on every one), and every
trace of one session by harness.check_trace (no route before three fresh, person-free pairs).
"""

import json
import time

from tests.e2e.harness import check_trace, live
from topst_nav.replay.scenarios import Scenario

COVERED = {
    "clear", "wall", "person", "crc_bad", "no_reference", "empty", "board_timeout", "capture_end", "stall",
}  # fmt: skip
SHOW_S = 10.0  # a clean scenario shows the route well inside this
WATCH_S = 2.0  # how long a scenario is watched after its first telling view


def by_session(views, session):
    return [v for v in views if v["session_id"] == session]


def test_every_scenario_has_an_e2e_test():
    assert {s.value for s in Scenario} == COVERED


def test_clear_shows_the_route_only_after_three_pairs_and_keeps_it(replay):
    r = replay("clear")
    first = r.wait_ready()
    if first["capture"] == "STARTING":
        assert first["seq"] is None and first["route_status"] == "UNKNOWN", first
        assert first["reason"] == "gate_closed" and first["person"] == "UNKNOWN", first
    views = r.trace_until(lambda v: v["route_visible"], SHOW_S, "visible route")
    shown = views[-1]
    assert shown["seq"] >= 2 and shown["obstacle_count"] is not None and shown["obstacle_count"] >= 1, shown
    assert any(not v["route_visible"] for v in [first, *views]), "the route was visible before any frame was drawn"
    after = r.trace_for(WATCH_S)
    check_trace([first, *views, *after])
    hidden = [v for v in after if not v["route_visible"]]
    assert not hidden, f"the route flickered off in a clean scenario: {hidden[0]}"
    assert after[-1]["seq"] > shown["seq"], "seq stopped rising while LIVE"


def test_restart_answers_ok_and_the_relaunch_is_a_new_session_from_seq_0(replay):
    r = replay("clear")
    r.wait_ready()
    old = r.trace_until(lambda v: v["route_visible"], SHOW_S, "visible route")
    old_session, old_seq = old[-1]["session_id"], old[-1]["seq"]

    assert r.post_command(json.dumps({"kind": "restart"}).encode()) == (200, {"result": "ok"})

    # The worker replies Ok, then exits 0 (Core › Restart). Replay has no systemd, so this test relaunches it,
    # as Restart=always would. A replay that relaunches itself on the same port is also accepted.
    deadline = time.monotonic() + 10
    new = None
    while time.monotonic() < deadline:
        if (code := r.exited()) is not None:
            assert code == 0, f"exit status after Restart was {code}, not 0:\n{r.log_tail()}"
            r.relaunch()
            new = r.wait_ready()
            break
        v = r.get_view(timeout=0.3)
        if v is not None and v["session_id"] != old_session:
            new = v
            break
        time.sleep(0.01)
    assert new is not None, f"no exit and no new session within 10s of Restart:\n{r.log_tail()}"
    assert new["session_id"] != old_session
    assert new["seq"] is None or new["seq"] < 10, f"the new session did not start seq at 0 (old reached {old_seq}): {new}"

    views = r.trace_until(lambda v: v["route_visible"], SHOW_S, "visible route after the relaunch")
    assert {v["session_id"] for v in views} == {new["session_id"]}, "a view from the old session after the relaunch"
    check_trace([new, *views])

    # Each Restart begins yet another session (Core › Commands).
    assert r.post_command(b'{"kind":"restart"}') == (200, {"result": "ok"})


def test_a_bad_command_is_rejected_and_never_reaches_step(replay):
    r = replay("clear")
    r.wait_ready()
    before = r.trace_until(live, SHOW_S, "LIVE view")[-1]
    for body in (b'{"kind":"stop"}', b'{"kind":"Restart"}', b"not json", b'{"kind":"restart","name":"x"}', b""):
        assert r.post_command(body) == (400, {"result": "rejected", "reason": "BAD_COMMAND"}), body
    time.sleep(0.3)
    assert r.exited() is None, f"a rejected command ended the worker:\n{r.log_tail()}"
    after = r.trace_until(lambda v: v["seq"] is not None and v["seq"] > before["seq"], 5, "seq past the commands")
    assert {v["session_id"] for v in after} == {before["session_id"]}


def hold_then_resume(r, telling, what):
    """Replay's fault scenarios repeat a cycle (replay/boards.py): watch one hold, then the route coming back."""
    r.wait_ready()
    views = r.trace_until(telling, SHOW_S, what)
    views += r.trace_until(lambda v: v["route_visible"], SHOW_S, f"the route back after {what}")
    check_trace(views)  # it came back three clean pairs after the last held frame at the earliest
    return views


def test_person_hides_the_route_until_three_clean_pairs(replay):
    views = hold_then_resume(replay("person"), lambda v: v["reason"] == "person", "reason person")
    for v in views:
        if v["reason"] == "person":
            assert v["person"] == "SEEN", v


def test_crc_bad_is_rejected_and_counted(replay):
    views = hold_then_resume(
        replay("crc_bad"), lambda v: v["reason"] == "rejected" and v["rejects"]["CRC_MISMATCH"] > 0, "a CRC_MISMATCH hold"
    )
    counts = [v["rejects"]["CRC_MISMATCH"] for v in views]
    assert counts == sorted(counts), "a reject counter went down"


def test_empty_d3_list_holds_the_frame(replay):
    views = hold_then_resume(replay("empty"), lambda v: v["reason"] == "rejected" and v["rejects"]["EMPTY"] > 0, "an EMPTY hold")
    counts = [v["rejects"]["EMPTY"] for v in views]
    assert counts == sorted(counts), "a reject counter went down"


def test_board_timeout_holds_with_missing_reply(replay):
    hold_then_resume(replay("board_timeout"), lambda v: v["reason"] == "missing_reply", "a missing_reply hold")


def test_no_reference_never_shows_the_route(replay):
    r = replay("no_reference")
    r.wait_ready()
    views = r.trace_until(lambda v: v["reason"] == "recalibrate", SHOW_S, "reason recalibrate")
    views += r.trace_for(WATCH_S)
    check_trace(views)
    assert not any(v["route_visible"] for v in views), "a route was shown with no empty-floor reference"
    for v in views:
        if v["reason"] == "recalibrate":
            assert v["obstacle_count"] is None and v["route_points"] == [], v
    counts = [v["rejects"]["NO_REFERENCE"] for v in views]
    assert counts[-1] > counts[0], f"NO_REFERENCE did not keep counting: {counts[0]} -> {counts[-1]}"
    assert counts == sorted(counts), "a reject counter went down"


def test_wall_across_the_crossing_is_no_path(replay):
    r = replay("wall")
    r.wait_ready()
    views = r.trace_until(lambda v: v["reason"] == "no_path", SHOW_S, "reason no_path")
    views += r.trace_for(WATCH_S)
    check_trace(views)
    assert not any(v["route_visible"] for v in views), "a route was shown across the wall"
    for v in views:
        if v["reason"] == "no_path":
            assert v["route_status"] == "NO_PATH" and v["obstacle_count"], v


def test_stall_draws_nothing_more_and_keeps_the_route_hidden(replay):
    r = replay("stall")
    r.wait_ready()
    views = r.trace_until(lambda v: live(v) and v["reason"] == "missing_reply", SHOW_S, "the stalled frame's hold")
    views += r.trace_for(0.5)  # past the hold's own step
    a = r.get_view()
    time.sleep(1.0)
    b = r.get_view()
    assert a is not None and b is not None, f"the stalled worker stopped answering /view:\n{r.log_tail()}"
    check_trace([*views, a, b])
    assert a["seq"] == b["seq"], f"a frame was drawn while no board was free: seq {a['seq']} -> {b['seq']}"
    assert not b["route_visible"] and b["reason"] in ("missing_reply", "stale"), b
    assert r.exited() is None, "replay exited on a stall; only the watchdog (systemd) ends a stalled worker"


def test_capture_end_exits_1(replay):
    r = replay("capture_end")
    code = r.wait_exit(timeout=20)
    assert code == 1, f"exit status after CaptureEnded was {code}, not 1:\n{r.log_tail()}"
