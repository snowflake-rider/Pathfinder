# OWNER: P0
"""Contract tests: every shared name P0 fixes, checked against its other copies and its fixtures."""

import dataclasses
import importlib.util
import json
import re
import struct

import cv2
import pytest

from tests.conftest import REPO, SESSION, VIEW, WIRE
from topst_nav.core import protocol as P
from topst_nav.core.budgets import Budgets
from topst_nav.core.grid import GOAL_POINT, START_POINT, GridPoint
from topst_nav.core.ids import FrameKey, parse_session_id
from topst_nav.core.replies import Box, Rect, RejectCounts, RejectReason
from topst_nav.core.state import Capture, ExitReason, HiddenReason, PersonState, RouteStatus, ViewState
from topst_nav.replay.scenarios import Scenario

HEADER = REPO / "protocol" / "topst_protocol.h"
DEFINE = re.compile(r'^#define\s+TOPST_(\w+)\s+(\d+|"[^"]*")', re.M)


def header_defines() -> dict[str, int | str]:
    return {name: json.loads(value) for name, value in DEFINE.findall(HEADER.read_text())}


# ---- protocol/topst_protocol.h vs core/protocol.py


def test_header_matches_protocol():
    defines = header_defines()
    assert set(defines) == set(P.SHARED_WITH_C)
    for name, value in defines.items():
        assert getattr(P, name) == value, name


def test_wire_constants():
    assert P.PERSON_CLASS == 1
    assert P.MAX_JPEG == 1 << 20
    assert P.HEADER_SIZE == struct.calcsize(P.HEADER_FORMAT) == 8
    assert (P.BOARD_PORT, P.HTTP_PORT, P.REPLAY_HTTP_PORT) == (37482, 8765, 8766)
    assert (P.MAX_AIG_BOXES, P.MAX_D3_REGIONS, P.FRAME_WIDTH, P.FRAME_HEIGHT) == (100, 220, 640, 480)
    assert P.DECODE_FLAGS == cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION


def test_d3_reject_codes_are_reject_reasons():
    assert P.D3_REJECT_NO_REFERENCE in P.D3_REJECT_CODES
    assert "EMPTY" not in P.D3_REJECT_CODES  # D3-G never sends EMPTY; step() decides it
    for code in P.D3_REJECT_CODES:
        assert RejectReason(code).value == code
    assert [r.value for r in RejectReason] == [r.name for r in RejectReason]


# ---- Budgets


def test_budgets_defaults_validate():
    b = Budgets()
    b.validate()
    assert b.frame_period_ms + b.board_reply_ms + b.plan_ms == b.frame_fresh_ms == 200


@pytest.mark.parametrize(
    "change",
    [
        {"board_reply_ms": 151},
        {"plan_ms": 18},
        {"frame_fresh_ms": 199},
        {"tick_ms": 0},
        {"tick_ms": 151, "board_reply_ms": 150},
        {"clean_pairs_to_resume": 0},
        {"clean_pairs_to_resume": True},
        {"plan_ms": 17.0},
    ],
)
def test_budgets_refused(change):
    with pytest.raises(ValueError):
        dataclasses.replace(Budgets(), **change).validate()


# ---- ViewState and tests/fixtures/view/


def view_fixtures() -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text()) for p in sorted(VIEW.glob("*.json"))}


ROUTE = tuple(
    GridPoint(x, y)
    for x, y in [(0, 0), (0.5, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 8), (7.5, 9), (8, 10)]
)
CRC1 = RejectCounts().bump(RejectReason.CRC_MISMATCH)
EXPECTED = {
    "starting": ViewState(
        SESSION, Capture.STARTING, None, False, RouteStatus.UNKNOWN, HiddenReason.GATE_CLOSED,
        PersonState.UNKNOWN, None, (), RejectCounts(),
    ),
    "live_ready": ViewState(
        SESSION, Capture.LIVE, 42, True, RouteStatus.READY, None, PersonState.NONE, 2, ROUTE, CRC1
    ),
    "person": ViewState(
        SESSION, Capture.LIVE, 43, False, RouteStatus.HIDDEN, HiddenReason.PERSON, PersonState.SEEN, None, (), CRC1
    ),
    "recalibrate": ViewState(
        SESSION, Capture.LIVE, 44, False, RouteStatus.HIDDEN, HiddenReason.RECALIBRATE, PersonState.NONE, None, (),
        CRC1.bump(RejectReason.NO_REFERENCE),
    ),
}


def test_view_fixture_set():
    assert set(view_fixtures()) == set(EXPECTED)


def test_view_json_keys_are_the_fields():
    names = tuple(f.name for f in dataclasses.fields(ViewState))
    assert names + ("path", "motion_clearance") == ViewState.JSON_KEYS


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_view_fixture_shape(name):
    fixture = view_fixtures()[name]
    assert tuple(fixture) == ViewState.JSON_KEYS
    assert fixture["path"] == [] and fixture["motion_clearance"] is None
    assert list(fixture["rejects"]) == [r.value for r in RejectReason]
    assert (fixture["reason"] is None) == fixture["route_visible"]
    assert all(isinstance(p, list) and len(p) == 2 for p in fixture["route_points"])  # [x, y] pairs
    parse_session_id(fixture["session_id"])


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_view_to_json_matches_fixture(name):
    body = EXPECTED[name].to_json()
    assert json.loads(body) == view_fixtures()[name]
    assert tuple(json.loads(body)) == ViewState.JSON_KEYS
    assert " " not in body


def test_view_refuses_inconsistent_route():
    base = EXPECTED["live_ready"]
    for change in [
        {"reason": HiddenReason.PERSON},  # visible with a reason
        {"route_visible": False},  # hidden with no reason
        {"route_status": RouteStatus.HIDDEN},
        {"capture": Capture.STARTING},
        {"session_id": "ABC"},
    ]:
        with pytest.raises(ValueError):
            dataclasses.replace(base, **change)


# ---- Core value types


def test_value_types_guard_their_ranges():
    Rect(0, 0, 0, 0)
    Rect(0, 0, P.FRAME_WIDTH - 1, P.FRAME_HEIGHT - 1)
    for bad in [(0, 0, P.FRAME_WIDTH, 1), (5, 0, 4, 1), (0, -1, 1, 1), (0.0, 0, 1, 1), (True, 0, 1, 1)]:
        with pytest.raises(ValueError):
            Rect(*bad)
    Box(0, 0, 1, 1)
    with pytest.raises(ValueError):
        Box(0, 0, 0, 1)  # a person box has area
    FrameKey(SESSION, P.MAX_SEQ)
    with pytest.raises(ValueError):
        FrameKey(SESSION, P.MAX_SEQ + 1)
    with pytest.raises(ValueError):
        parse_session_id("3F2A9C4E8B1D4F6A9E0C7B5D2A1F8E63")


def test_reject_counts():
    c = RejectCounts().bump(RejectReason.EMPTY).bump(RejectReason.EMPTY)
    assert c[RejectReason.EMPTY] == 2 and c[RejectReason.SCHEMA] == 0
    assert c == RejectCounts().bump(RejectReason.EMPTY).bump(RejectReason.EMPTY)
    assert hash(c) == hash(RejectCounts().bump(RejectReason.EMPTY).bump(RejectReason.EMPTY))
    assert list(c.to_json()) == [r.value for r in RejectReason]


def test_fixed_enums():
    assert [s.value for s in Scenario] == [
        "clear", "wall", "person", "crc_bad", "no_reference", "empty", "board_timeout", "capture_end", "stall",
    ]
    assert {e.name: e.value for e in ExitReason} == {"RESTART": 0, "CAPTURE_ENDED": 1}
    assert [r.value for r in HiddenReason] == [
        "person", "stale", "missing_reply", "rejected", "gate_closed", "no_path", "recalibrate",
    ]
    assert (START_POINT, GOAL_POINT) == (GridPoint(0, 0), GridPoint(8, 10))


# ---- tests/fixtures/wire/


def load_make_wire():
    spec = importlib.util.spec_from_file_location("make_wire", WIRE / "make_wire.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def jsonl(name: str) -> list[dict]:
    raw = (WIRE / name).read_bytes()
    assert raw.endswith(b"\n")
    return [json.loads(line) for line in raw.splitlines()]


def d3_schema_errors(r: dict) -> list[str]:
    """Why a parsed D3-G line breaks the wire schema; [] for a valid one."""
    if tuple(r) != P.D3_REPLY_KEYS:
        return ["keys"]
    errors = []
    if r["reject"] is not None and r["reject"] not in P.D3_REJECT_CODES:
        errors.append("code")
    for name in ("frame_regions", "reference_regions"):
        regions = r[name]
        if not isinstance(regions, list) or len(regions) > P.MAX_D3_REGIONS:
            errors.append(f"{name} list")
            continue
        if r["reject"] is not None and regions:
            errors.append(f"{name} with a code")
        for rect in regions:
            if not isinstance(rect, list) or len(rect) != P.D3_RECT_LEN:
                errors.append(f"{name} rect")
                continue
            try:
                Rect(*rect)
            except ValueError:
                errors.append(f"{name} coords")
    return errors


def test_request_header(golden_request, golden_frame):
    seq, jpeg = golden_request
    assert seq == load_make_wire().SEQ
    assert jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9"
    assert golden_frame.pixels.shape == (P.FRAME_HEIGHT, P.FRAME_WIDTH, 3)


def test_aig_golden_is_the_class_1_filter(golden_frame):
    mixed = json.loads((WIRE / "aig_boxes_mixed.json").read_text())
    (reply,) = jsonl("aig_reply_golden.jsonl")
    assert tuple(reply) == P.AIG_REPLY_KEYS
    assert (reply["seq"], reply["crc"]) == (mixed["seq"], mixed["crc"]) == (golden_frame.key.seq, golden_frame.crc32)
    assert all(reply[k] == 0 for k in ("prep", "npu", "post", "work"))
    assert {b[0] for b in mixed["boxes"]} != {P.PERSON_CLASS}  # the input really is mixed
    assert reply["boxes"] == [b for b in mixed["boxes"] if b[0] == P.PERSON_CLASS]
    assert all(len(b) == P.AIG_BOX_LEN for b in reply["boxes"]) and len(reply["boxes"]) <= P.MAX_AIG_BOXES
    golden = (WIRE / "aig_reply_golden.jsonl").read_bytes()
    assert golden == load_make_wire().aig_line(reply["seq"], reply["crc"], reply["boxes"])  # phase1_worker.c printf


def test_d3_ok(golden_frame):
    (reply,) = jsonl("d3_reply_ok.jsonl")
    assert d3_schema_errors(reply) == []
    assert reply["reject"] is None and reply["frame_regions"] and reply["reference_regions"]
    assert (reply["seq"], reply["crc"]) == (golden_frame.key.seq, golden_frame.crc32)


def test_d3_no_reference(golden_frame):
    (reply,) = jsonl("d3_reply_no_reference.jsonl")
    assert d3_schema_errors(reply) == []
    assert reply["reject"] == P.D3_REJECT_NO_REFERENCE
    assert reply["frame_regions"] == reply["reference_regions"] == []
    assert (reply["seq"], reply["crc"]) == (golden_frame.key.seq, golden_frame.crc32)


def test_d3_bad_schema_lines_each_break_the_schema(golden_frame):
    cases = load_make_wire().BAD_SCHEMA_CASES
    lines = jsonl("d3_reply_bad_schema.jsonl")
    assert len(lines) == len(cases)
    for case, reply in zip(cases, lines):
        assert d3_schema_errors(reply), case
        assert (reply["seq"], reply["crc"]) == (golden_frame.key.seq, golden_frame.crc32), case
