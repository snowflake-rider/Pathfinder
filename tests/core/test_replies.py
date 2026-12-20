"""Board reply parsing and strict frame decode (design doc: Verification › Software faults › Board replies,
Protocol and schema; Boards › Exchange, Reject codes; topst-mini NAV-03)."""

import json
import zlib

import cv2
import numpy as np
import pytest
import simplejpeg
from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import SESSION, WIRE
from topst_nav.core import protocol as P
from topst_nav.core import frame as frame_module
from topst_nav.core import state
from topst_nav.core.budgets import DEFAULT_BUDGETS
from topst_nav.core.frame import FRAME_SHAPE, Frame, decode_strict
from topst_nav.core.ids import FrameKey
from topst_nav.core.replies import (
    AigReply,
    Box,
    D3Reply,
    Rect,
    Reject,
    RejectReason,
    has_person,
    parse_aig,
    parse_d3,
)

BAD_SCHEMA_CASES = (  # tests/fixtures/wire/make_wire.py, one line each in d3_reply_bad_schema.jsonl
    "code_with_regions",
    "wire_empty",
    "unknown_code",
    "missing_key",
    "short_rect",
    "float_coord",
    "out_of_frame",
    "unordered_rect",
    "too_many_regions",
)
KEY = FrameKey(SESSION, 7)
PERSON = [1, 0.9, 10.0, 10.0, 50.0, 90.0]


def wire(name: str) -> bytes:
    return (WIRE / name).read_bytes()


def reason(r: object) -> RejectReason | None:
    return r.reason if isinstance(r, Reject) else None


def blank_frame() -> Frame:
    pixels = np.zeros(FRAME_SHAPE, np.uint8)
    pixels.setflags(write=False)
    return Frame(KEY, 0, b"x", 1, pixels)


def aig_line(frame: Frame, boxes: list, /, **over) -> bytes:
    reply = {"seq": frame.key.seq, "crc": frame.crc32, "prep": 0.0, "npu": 1.5, "post": 0.0, "work": 2.0}
    reply["boxes"] = boxes
    return (json.dumps({**reply, **over}) + "\n").encode()


def d3_line(frame: Frame, frame_regions: list, reference_regions: list = (), /, **over) -> bytes:
    reply = {
        "seq": frame.key.seq,
        "crc": frame.crc32,
        "reject": None,
        "frame_regions": frame_regions,
        "reference_regions": list(reference_regions),
    }
    return (json.dumps({**reply, **over}) + "\n").encode()


def jpeg_of(image: np.ndarray, *params: int) -> bytes:
    ok, buf = cv2.imencode(".jpg", image, list(params))
    assert ok
    return buf.tobytes()


def noisy_image(seed: int) -> np.ndarray:
    """A floor-like frame: a gradient with sensor noise, so no block is flat and the JPEG fits MAX_JPEG."""
    ramp = np.add.outer(np.arange(P.FRAME_HEIGHT) // 4, np.arange(P.FRAME_WIDTH) // 8)[..., None]
    noise = np.random.default_rng(seed).integers(-12, 13, FRAME_SHAPE)
    return np.clip(60 + ramp + noise, 0, 255).astype(np.uint8)


# ---- golden fixtures (the C worker's bytes and P0's D3-G lines)


def test_golden_aig_reply_gives_its_two_people(golden_frame):
    r = parse_aig(wire("aig_reply_golden.jsonl"), golden_frame)
    # Rounded half away from zero: 400.5 -> 401, 210.5 -> 211.
    assert r == AigReply(golden_frame.key, (Box(100, 120, 180, 300), Box(401, 60, 452, 211)))
    assert has_person(r)


def test_golden_d3_ok_gives_both_lists(golden_frame):
    r = parse_d3(wire("d3_reply_ok.jsonl"), golden_frame)
    assert r == D3Reply(golden_frame.key, (Rect(0, 300, 639, 345),), (Rect(500, 100, 535, 143),))


def test_golden_d3_no_reference_is_that_reject(golden_frame):
    assert reason(parse_d3(wire("d3_reply_no_reference.jsonl"), golden_frame)) is RejectReason.NO_REFERENCE


def test_bad_schema_fixture_has_one_line_per_case():
    assert len(wire("d3_reply_bad_schema.jsonl").splitlines()) == len(BAD_SCHEMA_CASES)


@pytest.mark.parametrize("i, case", list(enumerate(BAD_SCHEMA_CASES)))
def test_bad_schema_lines_are_schema_rejects(golden_frame, i, case):
    line = wire("d3_reply_bad_schema.jsonl").splitlines(keepends=True)[i]
    assert reason(parse_d3(line, golden_frame)) is RejectReason.SCHEMA, case


def test_mixed_class_detector_output_is_wrong_class(golden_frame):
    mixed = json.loads(wire("aig_boxes_mixed.json"))["boxes"]
    assert reason(parse_aig(aig_line(golden_frame, mixed), golden_frame)) is RejectReason.WRONG_CLASS


# ---- identity: seq and crc come before the payload


@pytest.mark.parametrize("parse, name", [(parse_aig, "aig_reply_golden.jsonl"), (parse_d3, "d3_reply_ok.jsonl")])
def test_crc_mismatch(golden_frame, parse, name):
    other = Frame(golden_frame.key, 0, golden_frame.jpeg, golden_frame.crc32 ^ 1, golden_frame.pixels)
    assert reason(parse(wire(name), other)) is RejectReason.CRC_MISMATCH


@pytest.mark.parametrize("parse, name", [(parse_aig, "aig_reply_golden.jsonl"), (parse_d3, "d3_reply_ok.jsonl")])
def test_reply_for_another_seq_is_wrong_seq(golden_frame, parse, name):
    other = Frame(FrameKey(SESSION, 8), 0, golden_frame.jpeg, golden_frame.crc32, golden_frame.pixels)
    assert reason(parse(wire(name), other)) is RejectReason.WRONG_SEQ


@pytest.mark.parametrize("parse, name", [(parse_aig, "aig_reply_golden.jsonl"), (parse_d3, "d3_reply_ok.jsonl")])
def test_two_lines_in_one_read_is_schema(golden_frame, parse, name):
    assert reason(parse(wire(name) * 2, golden_frame)) is RejectReason.SCHEMA


@pytest.mark.parametrize("parse, name", [(parse_aig, "aig_reply_golden.jsonl"), (parse_d3, "d3_reply_ok.jsonl")])
def test_cut_short_line_is_schema(golden_frame, parse, name):
    raw = wire(name)
    for cut in range(len(raw) - 2):  # every prefix that loses the closing brace
        assert reason(parse(raw[:cut], golden_frame)) is RejectReason.SCHEMA, cut


@pytest.mark.parametrize(
    "over",
    [{"seq": True}, {"seq": -1}, {"seq": P.MAX_SEQ + 1}, {"seq": 7.0}, {"crc": "1"}, {"crc": 1 << 32}, {"extra": 1}],
)
def test_bad_identity_or_extra_key_is_schema(golden_frame, over):
    assert reason(parse_aig(aig_line(golden_frame, [], **over), golden_frame)) is RejectReason.SCHEMA
    assert reason(parse_d3(d3_line(golden_frame, [[0, 0, 1, 1]], **over), golden_frame)) is RejectReason.SCHEMA


def test_duplicate_key_nan_and_non_object_are_schema(golden_frame):
    raw = wire("d3_reply_ok.jsonl")
    for bad in (
        raw.replace(b'"seq": 7', b'"seq": 7, "seq": 7'),
        aig_line(golden_frame, []).replace(b'"npu": 1.5', b'"npu": NaN'),
        b"[1, 2, 3]\n",
        b"\xff\xfe\n",
        b"[" * 100_000,
        b"",
    ):
        assert reason(parse_d3(bad, golden_frame)) is RejectReason.SCHEMA
        assert reason(parse_aig(bad, golden_frame)) is RejectReason.SCHEMA


# ---- AI-G payload


def test_bad_jpeg_error_line_is_schema_not_no_person(golden_frame):
    # The C worker's answer to a JPEG it cannot decode: no boxes key at all.
    line = f'{{"seq":7,"crc":{golden_frame.crc32},"error":"BAD_JPEG"}}\n'.encode()
    assert reason(parse_aig(line, golden_frame)) is RejectReason.SCHEMA


def test_no_boxes_is_a_clean_reply(golden_frame):
    r = parse_aig(aig_line(golden_frame, []), golden_frame)
    assert r == AigReply(golden_frame.key, ())
    assert not has_person(r)


@pytest.mark.parametrize("cls", [0, 2, 3, 62, 80, 999])
def test_any_non_person_box_is_wrong_class(golden_frame, cls):
    other = [cls, 0.9, 100.0, 10.0, 150.0, 90.0]
    for boxes in ([other], [PERSON, other], [other, PERSON], [PERSON] * 3 + [other]):
        assert reason(parse_aig(aig_line(golden_frame, boxes), golden_frame)) is RejectReason.WRONG_CLASS


def test_box_limit(golden_frame):
    full = parse_aig(aig_line(golden_frame, [PERSON] * P.MAX_AIG_BOXES), golden_frame)
    assert isinstance(full, AigReply) and len(full.people) == P.MAX_AIG_BOXES
    over = parse_aig(aig_line(golden_frame, [PERSON] * (P.MAX_AIG_BOXES + 1)), golden_frame)
    assert reason(over) is RejectReason.SCHEMA


@pytest.mark.parametrize(
    "coords, box",
    [
        ((0.5, 2.5, 3.5, 5.4), Box(1, 3, 4, 5)),  # half away from zero, never to even; 5.4 -> 5
        ((10.4, 10.6, 20.5, 30.49), Box(10, 11, 21, 30)),
        ((-3.5, -0.2, 640.0, 480.0), Box(0, 0, 639, 479)),  # clamped to the frame
        ((10.0, -50.0, 60.0, 30.0), Box(10, 0, 60, 30)),  # top in the letterbox band after the 80 px offset
    ],
)
def test_boxes_round_then_clamp(golden_frame, coords, box):
    r = parse_aig(aig_line(golden_frame, [[1, 0.5, *coords]]), golden_frame)
    assert r == AigReply(golden_frame.key, (box,))


@pytest.mark.parametrize(
    "box",
    [
        [1, 0.5, 10.0, 10.0, 20.0],  # short
        [1, 0.5, 10.0, 10.0, 20.0, 20.0, 0],  # long
        [1.0, 0.5, 10.0, 10.0, 20.0, 20.0],  # float class
        [True, 0.5, 10.0, 10.0, 20.0, 20.0],  # bool class
        [1, 1.5, 10.0, 10.0, 20.0, 20.0],  # score above 1
        [1, -0.1, 10.0, 10.0, 20.0, 20.0],  # score below 0
        [1, 0.5, 20.0, 10.0, 10.0, 20.0],  # x1 > x2
        [1, 0.5, 10.0, 20.0, 20.0, 20.0],  # y1 == y2
        [1, 0.5, 10.2, 10.0, 10.4, 20.0],  # rounds to zero width
        [1, 0.5, 700.0, 10.0, 720.0, 20.0],  # wholly right of the frame: clamped to nothing
        [1, 0.5, 10.0, -70.0, 20.0, -10.0],  # wholly in the letterbox band
        [1, 0.5, 10.0, "1", 20.0, 20.0],  # string coordinate
        [1, 0.5, 10.0, None, 20.0, 20.0],  # null coordinate
        "box",
    ],
)
def test_bad_box_is_schema(golden_frame, box):
    assert reason(parse_aig(aig_line(golden_frame, [box]), golden_frame)) is RejectReason.SCHEMA


@pytest.mark.parametrize("over", [{"npu": -1.0}, {"work": "1"}, {"prep": None}, {"boxes": None}, {"boxes": {}}])
def test_bad_timing_or_boxes_field_is_schema(golden_frame, over):
    assert reason(parse_aig(aig_line(golden_frame, [], **over), golden_frame)) is RejectReason.SCHEMA


@given(st.lists(st.integers(min_value=-5, max_value=200), min_size=1, max_size=8), st.data())
def test_any_reply_with_a_non_person_class_is_wrong_class(classes, data):
    frame = blank_frame()
    boxes = [[c, *PERSON[1:]] for c in classes]
    r = parse_aig(aig_line(frame, data.draw(st.permutations(boxes))), frame)
    if all(c == P.PERSON_CLASS for c in classes):
        assert isinstance(r, AigReply) and has_person(r) and len(r.people) == len(classes)
    else:
        assert reason(r) is RejectReason.WRONG_CLASS


HUGE = 10**400  # a JSON int no double holds: float(HUGE) raises OverflowError


@pytest.mark.parametrize(
    "boxes, over",
    [
        ([], {"prep": HUGE}),
        ([], {"work": -HUGE}),
        ([[1, 0.5, HUGE, 10.0, 20.0, 20.0]], {}),
        ([[1, 0.5, 10.0, 10.0, HUGE, 20.0]], {}),
        ([[1, 0.5, 10.0, 10.0, 20.0, -HUGE]], {}),
    ],
)
def test_int_past_a_double_is_schema(golden_frame, boxes, over):
    assert reason(parse_aig(aig_line(golden_frame, boxes, **over), golden_frame)) is RejectReason.SCHEMA


def test_d3_region_int_past_a_double_is_schema(golden_frame):
    assert reason(parse_d3(d3_line(golden_frame, [[0, 0, HUGE, 1]]), golden_frame)) is RejectReason.SCHEMA


def test_aig_reply_with_an_int_past_a_double_is_a_counted_hold_in_step(golden_request):
    seq, jpeg = golden_request
    s, _ = state.step(state.init(SESSION), state.CaptureStarted(), 0, DEFAULT_BUDGETS)
    s, _ = state.step(s, state.FrameCaptured(jpeg, 0, seq), 0, DEFAULT_BUDGETS)
    frame = s.inflight.frame
    for raw in (aig_line(frame, [], prep=HUGE), aig_line(frame, [[1, 0.5, 10.0, 10.0, HUGE, 20.0]])):
        held, _ = state.step(s, state.BoardReplied("aig", seq, raw), 1, DEFAULT_BUDGETS)
        assert held.rejects[RejectReason.SCHEMA] == s.rejects[RejectReason.SCHEMA] + 1
        assert held.gate.clean_pairs == 0


coord = st.floats(min_value=-1000, max_value=1000, allow_nan=False)


@given(coord, coord, coord, coord)
def test_any_person_box_is_inside_the_frame_or_schema(x1, y1, x2, y2):
    frame = blank_frame()
    r = parse_aig(aig_line(frame, [[1, 0.5, x1, y1, x2, y2]]), frame)
    if isinstance(r, AigReply):
        (b,) = r.people
        assert 0 <= b.x1 < b.x2 <= P.FRAME_WIDTH - 1 and 0 <= b.y1 < b.y2 <= P.FRAME_HEIGHT - 1
    else:
        assert reason(r) is RejectReason.SCHEMA


# ---- D3-G payload


def test_empty_frame_list_parses_and_is_left_to_step(golden_frame):
    # The pair's EMPTY block is step()'s call (Core › Empty list); the parser keeps the empty list as sent.
    r = parse_d3(d3_line(golden_frame, [], [[500, 100, 535, 143]]), golden_frame)
    assert r == D3Reply(golden_frame.key, (), (Rect(500, 100, 535, 143),))


def test_region_limits(golden_frame):
    rect = [0, 0, 639, 479]
    for name in ("frame_regions", "reference_regions"):
        at = parse_d3(d3_line(golden_frame, [rect], **{name: [rect] * P.MAX_D3_REGIONS}), golden_frame)
        assert isinstance(at, D3Reply)
        over = parse_d3(d3_line(golden_frame, [rect], **{name: [rect] * (P.MAX_D3_REGIONS + 1)}), golden_frame)
        assert reason(over) is RejectReason.SCHEMA


def test_one_pixel_region_is_valid(golden_frame):
    r = parse_d3(d3_line(golden_frame, [[639, 479, 639, 479]]), golden_frame)
    assert r == D3Reply(golden_frame.key, (Rect(639, 479, 639, 479),), ())


@pytest.mark.parametrize(
    "over",
    [
        {"reject": "NO_REFERENCE", "frame_regions": [], "reference_regions": [[0, 0, 1, 1]]},
        {"reject": "EMPTY", "frame_regions": [[0, 0, 1, 1]]},
        {"reject": 1, "frame_regions": []},
        {"reject": "NO_REFERENCE", "frame_regions": None},
        {"frame_regions": [[0, 0, 1, True]]},
        {"frame_regions": [[-1, 0, 1, 1]]},
        {"frame_regions": [[0, 0, 1, 480]]},
        {"reference_regions": [[0, 5, 1, 4]]},
        {"reference_regions": "[]"},
    ],
)
def test_bad_d3_payload_is_schema(golden_frame, over):
    assert reason(parse_d3(d3_line(golden_frame, [[0, 0, 1, 1]], **over), golden_frame)) is RejectReason.SCHEMA


# ---- parsers never raise


@given(st.binary(max_size=512))
def test_random_bytes_never_raise(raw):
    frame = blank_frame()
    for parse in (parse_aig, parse_d3):
        assert isinstance(parse(raw, frame), (AigReply, D3Reply, Reject))


JSON = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=8),
    lambda inner: st.lists(inner, max_size=6) | st.dictionaries(st.text(max_size=8), inner, max_size=6),
    max_leaves=40,
)
FIELDS = ("prep", "npu", "post", "work", "boxes", "reject", "frame_regions", "reference_regions")


@given(st.fixed_dictionaries({"seq": st.just(7), "crc": st.just(1)}, optional={k: JSON for k in FIELDS}))
def test_random_json_with_the_right_identity_never_raises(reply):
    frame = blank_frame()
    raw = json.dumps(reply).encode()
    for parse in (parse_aig, parse_d3):
        assert isinstance(parse(raw, frame), (AigReply, D3Reply, Reject))


# ---- decode_strict (NAV-03)


def test_golden_jpeg_decodes(golden_request, golden_frame):
    _, jpeg = golden_request
    f = decode_strict(jpeg, KEY, 123)
    assert isinstance(f, Frame)
    assert f.key == KEY and f.captured_ns == 123 and f.jpeg == jpeg and f.crc32 == zlib.crc32(jpeg)
    assert not f.pixels.flags.writeable and np.array_equal(f.pixels, golden_frame.pixels)


@pytest.mark.parametrize(
    "params",
    [
        (cv2.IMWRITE_JPEG_QUALITY, 90),
        (cv2.IMWRITE_JPEG_QUALITY, 30),
        (cv2.IMWRITE_JPEG_QUALITY, 100, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444),
        (cv2.IMWRITE_JPEG_RST_INTERVAL, 4),
        (cv2.IMWRITE_JPEG_OPTIMIZE, 1),
    ],
)
@pytest.mark.parametrize("seed", [0, 1])
def test_whole_jpegs_decode(params, seed):
    assert isinstance(decode_strict(jpeg_of(noisy_image(seed), *params), KEY, 0), Frame)


def without_dht(jpeg: bytes) -> bytes:
    """The JPEG as a UVC camera sends MJPEG: no DHT segment, the decoder's default Huffman tables."""
    out, i = bytearray(jpeg[:2]), 2
    while jpeg[i + 1] != 0xDA:
        length = int.from_bytes(jpeg[i + 2 : i + 4], "big")
        if jpeg[i + 1] != 0xC4:
            out += jpeg[i : i + 2 + length]
        i += 2 + length
    return bytes(out + jpeg[i:])


def test_mjpeg_with_default_huffman_tables(golden_request, golden_frame):
    mjpeg = without_dht(golden_request[1])
    assert b"\xff\xc4" not in mjpeg[: mjpeg.find(b"\xff\xda")]
    f = decode_strict(mjpeg, KEY, 0)
    assert isinstance(f, Frame) and np.array_equal(f.pixels, golden_frame.pixels)
    assert reason(decode_strict(mjpeg[:3000] + mjpeg[-2:], KEY, 0)) is RejectReason.TRUNCATED


def test_progressive_is_not_checked_whole():
    # Only a sequential scan can be proven whole; BEV-CAM sends baseline MJPEG.
    jpeg = jpeg_of(noisy_image(0), cv2.IMWRITE_JPEG_PROGRESSIVE, 1)
    assert reason(decode_strict(jpeg, KEY, 0)) is RejectReason.TRUNCATED


@pytest.mark.parametrize("interval", [1, 3])
def test_cut_at_a_restart_boundary_is_truncated(interval):
    jpeg = jpeg_of(noisy_image(0), cv2.IMWRITE_JPEG_QUALITY, 50, cv2.IMWRITE_JPEG_RST_INTERVAL, interval)
    starts = [k for k in range(len(jpeg) - 1) if jpeg[k] == 0xFF and 0xD0 <= jpeg[k + 1] <= 0xD7]
    assert len(starts) > 100
    for k in starts[:: len(starts) // 25] + starts[-2:]:
        for cut in (k, k + 2):  # just before RSTn, and just after it
            assert reason(decode_strict(jpeg[:cut] + b"\xff\xd9", KEY, 0)) is RejectReason.TRUNCATED, cut
    swapped = bytearray(jpeg)
    swapped[starts[0] + 1], swapped[starts[1] + 1] = swapped[starts[1] + 1], swapped[starts[0] + 1]
    assert reason(decode_strict(bytes(swapped), KEY, 0)) is RejectReason.TRUNCATED


def test_nav03_cut_scan_with_both_markers_is_truncated(golden_request):
    _, jpeg = golden_request
    damaged = jpeg[:3000] + jpeg[-2:]  # topst-mini issues/nav-03-jpeg.md: OpenCV still returns 640x480
    assert cv2.imdecode(np.frombuffer(damaged, np.uint8), P.DECODE_FLAGS).shape == FRAME_SHAPE
    assert reason(decode_strict(damaged, KEY, 0)) is RejectReason.TRUNCATED


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_any_cut_of_a_noisy_scan_is_truncated(seed):
    jpeg = jpeg_of(noisy_image(seed), cv2.IMWRITE_JPEG_QUALITY, 90)
    rng = np.random.default_rng(seed)
    for cut in [*sorted(rng.integers(700, len(jpeg) - 2, 40).tolist()), len(jpeg) - 4, len(jpeg) - 3]:
        assert reason(decode_strict(jpeg[:cut] + b"\xff\xd9", KEY, 0)) is RejectReason.TRUNCATED, cut
        assert reason(decode_strict(jpeg[:cut], KEY, 0)) is RejectReason.TRUNCATED, cut


def test_second_soi_is_joined(golden_request):
    _, jpeg = golden_request
    assert reason(decode_strict(jpeg + jpeg, KEY, 0)) is RejectReason.JOINED
    assert reason(decode_strict(jpeg[:3000] + jpeg, KEY, 0)) is RejectReason.JOINED
    assert reason(decode_strict(jpeg[:3000] + b"\xff\xff" + jpeg, KEY, 0)) is RejectReason.JOINED


def test_wrong_size_or_undecodable_is_truncated():
    small = jpeg_of(np.full((240, 320, 3), 99, np.uint8))
    assert reason(decode_strict(small, KEY, 0)) is RejectReason.TRUNCATED
    for bad in (b"", b"\xff\xd8", b"\xff\xd8\xff\xd9", b"not a jpeg", b"\x00" * (P.MAX_JPEG + 1)):
        assert reason(decode_strict(bad, KEY, 0)) is RejectReason.TRUNCATED, bad[:12]


def with_sof_size(jpeg: bytes, height: int, width: int) -> bytes:
    """The JPEG with its SOF0 segment claiming another size; the scan stays the 640x480 one."""
    i = jpeg.index(b"\xff\xc0") + 5  # marker, length (2), precision (1), then height and width
    return jpeg[:i] + height.to_bytes(2, "big") + width.to_bytes(2, "big") + jpeg[i + 4 :]


@pytest.mark.parametrize("size", [(8000, 8000), (480, 641), (479, 640), (640, 480)])
def test_wrong_frame_size_is_truncated_before_any_decoder_runs(golden_request, monkeypatch, size):
    # An 8000x8000 JPEG fits MAX_JPEG but would decode to ~192 MB in each decoder: the SOF size decides first.
    def no_decode(*args, **kwargs):
        raise AssertionError("a decoder ran on a JPEG whose SOF is not the frame size")

    monkeypatch.setattr(simplejpeg, "decode_jpeg", no_decode)
    monkeypatch.setattr(frame_module.cv2, "imdecode", no_decode)
    _, jpeg = golden_request
    assert len(with_sof_size(jpeg, *size)) <= P.MAX_JPEG
    assert reason(decode_strict(with_sof_size(jpeg, *size), KEY, 0)) is RejectReason.TRUNCATED
    assert reason(decode_strict(jpeg_of(np.full((240, 320, 3), 99, np.uint8)), KEY, 0)) is RejectReason.TRUNCATED


def test_decode_strict_writes_nothing_to_stderr(golden_request, capfd):
    # libjpeg prints its warnings straight to fd 2; the worker would log ~60 such lines a second to journald.
    _, jpeg = golden_request
    rst = jpeg_of(noisy_image(0), cv2.IMWRITE_JPEG_RST_INTERVAL, 4)
    capfd.readouterr()
    assert isinstance(decode_strict(jpeg, KEY, 0), Frame)
    assert isinstance(decode_strict(without_dht(jpeg), KEY, 0), Frame)
    assert isinstance(decode_strict(rst, KEY, 0), Frame)
    assert reason(decode_strict(jpeg[:3000] + jpeg[-2:], KEY, 0)) is RejectReason.TRUNCATED
    assert reason(decode_strict(rst[: len(rst) // 2] + b"\xff\xd9", KEY, 0)) is RejectReason.TRUNCATED
    assert capfd.readouterr().err == ""


def test_bytes_after_eoi_are_truncated(golden_request):
    _, jpeg = golden_request
    assert reason(decode_strict(jpeg + b"\x00\x00", KEY, 0)) is RejectReason.TRUNCATED


@given(st.binary(max_size=4096))
def test_decode_strict_never_raises_on_random_bytes(raw):
    assert isinstance(decode_strict(raw, KEY, 0), (Frame, Reject))


@given(st.data())
def test_decode_strict_never_raises_on_damaged_jpegs(data):
    jpeg = wire("aig_request.bin")[P.HEADER_SIZE :]
    i = data.draw(st.integers(0, len(jpeg)))
    j = data.draw(st.integers(i, len(jpeg)))
    r = decode_strict(jpeg[:i] + data.draw(st.binary(max_size=64)) + jpeg[j:], KEY, 0)
    assert isinstance(r, (Frame, Reject))
    if isinstance(r, Frame):
        assert r.pixels.shape == FRAME_SHAPE and not r.pixels.flags.writeable
