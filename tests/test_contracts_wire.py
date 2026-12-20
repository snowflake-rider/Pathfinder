"""Wire contracts P0 fixes for the NATS path: event_id, topst_nats.h framing, crosswalk.proto and its gencode."""

import re
import shutil
import struct
import subprocess
from pathlib import Path

import pytest
from google.protobuf.descriptor import FieldDescriptor as F

from proto.event_id import event_id
from topst_nav.proto import crosswalk_pb2 as pb

ROOT = Path(__file__).resolve().parent.parent
HEADER = ROOT / "nats/include/topst_nats.h"
SESSION = "0123456789abcdef0123456789abcdef"


# ---- event_id ----

def test_event_id_golden():
    # Checked once against a hand SHA-1 of NAMESPACE_URL + b"bev-01:<session>:0".
    assert event_id("bev-01", SESSION, 0) == "dd46f267-98cc-5b60-ae47-512743b208cb"
    assert event_id("bev-01", SESSION, 42) == "84c00dd1-2151-5093-bac3-52717c9f79f8"
    assert event_id("bev-01", "f" * 32, 2**64 - 1) == "0f4e7a2c-8885-5b4d-b344-47e8e35ab15b"


@pytest.mark.parametrize(
    "args",
    [("", SESSION, 0), ("a:b", SESSION, 0), ("bev-01", "", 0), ("bev-01", "a:b", 0),
     ("bev-01", SESSION, -1), ("bev-01", SESSION, True), ("bev-01", SESSION, 1.0)],
)
def test_event_id_refuses_ambiguous_input(args):
    with pytest.raises(ValueError):
        event_id(*args)


# ---- topst_nats.h ----

def header_defines() -> dict[str, int | str]:
    out: dict[str, int | str] = {}
    for line in HEADER.read_text().splitlines():
        m = re.match(r'#define (TOPST_\w+) +("[^"]*"|-?\d+)', line)
        if m:
            name, raw = m.groups()
            out[name] = raw[1:-1] if raw.startswith('"') else int(raw)
    return out


def test_header_constants():
    d = header_defines()
    assert d["TOPST_NATS_LEN_BYTES"] == 4
    assert d["TOPST_NATS_MAX_FRAME"] == 65536
    assert d["TOPST_NATS_QUEUE_SIZE"] == 3600
    assert d["TOPST_NATS_STREAM"] == "CROSSWALK"
    assert d["TOPST_NATS_STREAM_SUBJECTS"] == "crosswalk.*.*.state"
    assert d["TOPST_NATS_MSG_ID_HEADER"] == "Nats-Msg-Id"
    assert d["TOPST_NATS_RECORDER_USER"] == "recorder"
    assert d["TOPST_NATS_HEARTBEAT_SUBJECTS"] == "hb.>"


def subject_matches(pattern: str, subject: str) -> bool:
    p, s = pattern.split("."), subject.split(".")
    return len(p) == len(s) and all(a in ("*", b) for a, b in zip(p, s))


def test_header_subjects_fall_in_the_stream():
    d = header_defines()
    stream = d["TOPST_NATS_STREAM_SUBJECTS"]
    assert subject_matches(stream, d["TOPST_NATS_GRID_SUBJECT_FMT"] % d["TOPST_NATS_BEV_NODE_ID"])
    assert subject_matches(stream, d["TOPST_NATS_SIGNAL_SUBJECT_FMT"] % "hh-01")
    assert not subject_matches(stream, "hb.hh-01")


@pytest.mark.parametrize("prog", ["PUB", "CON"])
def test_header_exit_statuses_are_distinct(prog):
    codes = {k: v for k, v in header_defines().items() if k.startswith(f"TOPST_{prog}_EXIT_")}
    assert codes[f"TOPST_{prog}_EXIT_OK"] == 0
    assert len(set(codes.values())) == len(codes) >= 3
    assert all(0 <= v <= 255 for v in codes.values())


def frame(msg: bytes) -> bytes:
    d = header_defines()
    assert d["TOPST_NATS_LEN_BYTES"] == struct.calcsize("!I")
    assert 0 < len(msg) <= d["TOPST_NATS_MAX_FRAME"]
    return struct.pack("!I", len(msg)) + msg


def test_stdin_framing_round_trip_at_the_largest_grid_state():
    # Every cell of the 9 x 11 grid at half-cell steps is far more points than any route.
    g = full_grid_state()
    g.route_points.extend(pb.GridPoint(x=x / 2, y=float(y)) for x in range(17) for y in range(11))
    data = frame(g.SerializeToString())
    (length,) = struct.unpack("!I", data[:4])
    assert length == len(data) - 4
    assert pb.GridState.FromString(data[4:]) == g


# ---- crosswalk.proto ----

def full_grid_state() -> pb.GridState:
    return pb.GridState(
        event_id=event_id("bev-01", SESSION, 7),
        session_id=SESSION,
        frame_seq=7,
        captured_at_ms=1_797_000_000_123,
        person=pb.PERSON_NONE,
        obstacle_count=0,
        route=pb.ROUTE_READY,
        route_points=[pb.GridPoint(x=0, y=0), pb.GridPoint(x=0.5, y=5), pb.GridPoint(x=8, y=10)],
    )


def test_grid_state_round_trips():
    g = full_grid_state()
    back = pb.GridState.FromString(g.SerializeToString())
    assert back == g
    assert back.HasField("obstacle_count") and back.obstacle_count == 0
    assert [(p.x, p.y) for p in back.route_points] == [(0, 0), (0.5, 5), (8, 10)]


def test_unknown_is_the_zero_value_and_absent_count_stays_absent():
    back = pb.GridState.FromString(pb.GridState(event_id="e").SerializeToString())
    assert back.person == pb.PERSON_UNKNOWN == 0
    assert back.route == pb.ROUTE_UNKNOWN == 0
    assert not back.HasField("obstacle_count")


def test_grid_state_field_8_is_reserved():
    assert 8 not in pb.GridState.DESCRIPTOR.fields_by_number
    assert set(pb.GridState.DESCRIPTOR.fields_by_number) == {1, 2, 3, 4, 5, 6, 7, 9}


# signal-node/proto/crosswalk.proto at f6eebca: (name, number, protobuf type).
SIGNAL_NODE = {
    "SignalState": [
        ("node_id", 1, F.TYPE_STRING), ("ts_ms", 2, F.TYPE_INT64), ("signal", 3, F.TYPE_ENUM),
        ("remaining_s", 4, F.TYPE_INT32), ("changed_at_ms", 5, F.TYPE_INT64),
        ("signal_conf", 6, F.TYPE_FLOAT), ("frame_seq", 7, F.TYPE_UINT32),
        ("infer_rtt_ms", 8, F.TYPE_INT32), ("latency_ms", 9, F.TYPE_INT32),
    ],
    "Heartbeat": [
        ("node_id", 1, F.TYPE_STRING), ("ts_ms", 2, F.TYPE_INT64),
        ("online", 3, F.TYPE_BOOL), ("fps", 4, F.TYPE_FLOAT),
    ],
}


@pytest.mark.parametrize("name", sorted(SIGNAL_NODE))
def test_signal_node_messages_are_copied_unchanged(name):
    desc = pb.DESCRIPTOR.message_types_by_name[name]
    assert desc.full_name == f"crosswalk.{name}"
    assert [(f.name, f.number, f.type) for f in desc.fields] == SIGNAL_NODE[name]
    assert all(not f.has_presence for f in desc.fields)  # no field made optional
    assert {v.name: v.number for v in pb.Signal.DESCRIPTOR.values} == {
        "SIGNAL_UNKNOWN": 0, "SIGNAL_RED": 1, "SIGNAL_GREEN": 2}


def test_signal_state_known_bytes():
    s = pb.SignalState(node_id="hh-01", ts_ms=1, signal=pb.SIGNAL_RED, remaining_s=-1, frame_seq=3)
    assert s.SerializeToString() == (
        b"\n\x05hh-01" b"\x10\x01" b"\x18\x01" b" \xff\xff\xff\xff\xff\xff\xff\xff\xff\x01" b"8\x03")


# ---- generated code matches a fresh protoc run ----

PROTOC = {
    "python": (["protoc", "--proto_path=proto", "--python_out={out}", "proto/crosswalk.proto"],
               {"crosswalk_pb2.py": ROOT / "src/topst_nav/proto/crosswalk_pb2.py"}),
    "c": (["protoc-c", "--proto_path=proto", "--c_out={out}", "proto/crosswalk.proto"],
          {"crosswalk.pb-c.c": ROOT / "nats/gen/crosswalk.pb-c.c",
           "crosswalk.pb-c.h": ROOT / "nats/gen/crosswalk.pb-c.h"}),
}


@pytest.mark.parametrize("lang", sorted(PROTOC))
def test_generated_code_is_fresh(lang, tmp_path):
    cmd, files = PROTOC[lang]
    assert shutil.which(cmd[0]), f"{cmd[0]} is not on PATH"
    subprocess.run([a.format(out=tmp_path) for a in cmd], cwd=ROOT, check=True, capture_output=True)
    for name, checked_in in files.items():
        assert (tmp_path / name).read_bytes() == checked_in.read_bytes(), f"{checked_in}: run make proto"
