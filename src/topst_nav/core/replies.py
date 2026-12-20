# OWNER: P1 (parse_aig, parse_d3, has_person). The types and RejectCounts are P0's contract: keep their fields.
"""Board replies, rejects and pairs (design doc: Pi160 › Core › Types, Boards › Exchange)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from enum import Enum

from .frame import Frame
from .ids import FrameKey
from .protocol import (
    AIG_BOX_LEN,
    AIG_REPLY_KEYS,
    D3_RECT_LEN,
    D3_REJECT_CODES,
    D3_REPLY_KEYS,
    FRAME_HEIGHT,
    FRAME_WIDTH,
    MAX_AIG_BOXES,
    MAX_D3_REGIONS,
    MAX_SEQ,
    PERSON_CLASS,
)


class RejectReason(Enum):
    TRUNCATED = "TRUNCATED"  # decode_strict: the JPEG's scan is cut short (NAV-03)
    JOINED = "JOINED"  # decode_strict: the JPEG holds a second start marker (NAV-03)
    CRC_MISMATCH = "CRC_MISMATCH"  # parse_aig, parse_d3: the reply's crc differs from the frame's
    WRONG_SEQ = "WRONG_SEQ"  # step(): a reply seq higher than inflight's, never sent
    SCHEMA = "SCHEMA"  # reply parsing: the reply breaks its schema (incl. a wire EMPTY, a code with regions)
    EMPTY = "EMPTY"  # step(): d3.frame_regions is empty when the pair completes
    NO_REFERENCE = "NO_REFERENCE"  # D3-G has no reference loaded, passed on by parse_d3
    WRONG_CLASS = "WRONG_CLASS"  # parse_aig: a box whose class is not PERSON_CLASS


@dataclass(frozen=True)
class Reject:
    reason: RejectReason
    detail: str


@dataclass(frozen=True)
class RejectCounts:
    """Immutable, hashable Counter[RejectReason]: one count per reason, in RejectReason order."""

    counts: tuple[int, ...] = (0,) * len(RejectReason)

    def __post_init__(self) -> None:
        if len(self.counts) != len(RejectReason) or any(type(n) is not int or n < 0 for n in self.counts):
            raise ValueError(f"one non-negative int per RejectReason, got {self.counts!r}")

    def __getitem__(self, reason: RejectReason) -> int:
        return self.counts[_REASON_INDEX[reason]]

    def bump(self, reason: RejectReason) -> RejectCounts:
        i = _REASON_INDEX[reason]
        return RejectCounts(self.counts[:i] + (self.counts[i] + 1,) + self.counts[i + 1 :])

    def to_json(self) -> dict[str, int]:
        """Every reason with its count, zeros included, in RejectReason order: ViewState's "rejects"."""
        return {r.value: n for r, n in zip(RejectReason, self.counts)}


_REASON_INDEX = {r: i for i, r in enumerate(RejectReason)}


def _check_coords(name: str, x1: int, y1: int, x2: int, y2: int, strict: bool) -> None:
    ints = all(type(v) is int for v in (x1, y1, x2, y2))
    inside = ints and 0 <= x1 and 0 <= y1 and x2 < FRAME_WIDTH and y2 < FRAME_HEIGHT
    ordered = inside and ((x1 < x2 and y1 < y2) if strict else (x1 <= x2 and y1 <= y2))
    if not ordered:
        raise ValueError(f"{name} out of the {FRAME_WIDTH}x{FRAME_HEIGHT} frame or unordered: {(x1, y1, x2, y2)!r}")


@dataclass(frozen=True)
class Box:
    """One person AI-G found, in the frame's pixels (x1 < x2, y1 < y2)."""

    x1: int
    y1: int
    x2: int
    y2: int

    def __post_init__(self) -> None:
        _check_coords("Box", self.x1, self.y1, self.x2, self.y2, strict=True)


@dataclass(frozen=True)
class Rect:
    """One D3-G region, in the frame's pixels, inclusive (x1 <= x2, y1 <= y2)."""

    x1: int
    y1: int
    x2: int
    y2: int

    def __post_init__(self) -> None:
        _check_coords("Rect", self.x1, self.y1, self.x2, self.y2, strict=False)


@dataclass(frozen=True)
class AigReply:
    key: FrameKey
    people: tuple[Box, ...]


@dataclass(frozen=True)
class D3Reply:
    key: FrameKey
    frame_regions: tuple[Rect, ...]  # the frame detector's own list; step() judges EMPTY on it alone
    reference_regions: tuple[Rect, ...]  # found only by the reference difference; never lift the EMPTY block


@dataclass(frozen=True)
class Pair:
    """Both parsed replies to one inflight frame."""

    frame: Frame
    aig: AigReply
    d3: D3Reply


@dataclass(frozen=True)
class Missing:
    """A held frame (timeout, Reject, EMPTY or a person); gate_after() sets clean_pairs to 0."""

    key: FrameKey


def parse_aig(raw: bytes, expect: Frame) -> AigReply | Reject:
    """One AI-G JSON line; any non-person box is Reject(WRONG_CLASS)."""
    data = _matched(raw, expect, AIG_REPLY_KEYS)
    if isinstance(data, Reject):
        return data
    for name in ("prep", "npu", "post", "work"):
        if not _number(data[name]) or data[name] < 0:
            return _schema(f"{name} is not a non-negative number: {data[name]!r}")
    boxes = data["boxes"]
    if type(boxes) is not list:
        return _schema("boxes is not a list")
    # A box of any other class means the C worker is wrong, whatever else the reply holds.
    for b in boxes:
        if type(b) is list and b and type(b[0]) is int and b[0] != PERSON_CLASS:
            return Reject(RejectReason.WRONG_CLASS, f"class {b[0]} box {b!r}")
    if len(boxes) > MAX_AIG_BOXES:
        return _schema(f"{len(boxes)} boxes, limit {MAX_AIG_BOXES}")
    people = []
    for b in boxes:
        box = _person_box(b)
        if box is None:
            return _schema(f"bad box {b!r}")
        people.append(box)
    return AigReply(key=expect.key, people=tuple(people))


def parse_d3(raw: bytes, expect: Frame) -> D3Reply | Reject:
    """One D3-G JSON line; a wire code becomes that Reject; a wire EMPTY or a code with regions is Reject(SCHEMA)."""
    data = _matched(raw, expect, D3_REPLY_KEYS)
    if isinstance(data, Reject):
        return data
    code, lists = data["reject"], (data["frame_regions"], data["reference_regions"])
    if any(type(x) is not list for x in lists):
        return _schema("a region list is not a list")
    if code is not None:
        if type(code) is not str or code not in D3_REJECT_CODES:
            return _schema(f"unknown reject code {code!r}")
        if any(lists):
            return _schema(f"reject {code} comes with regions")
        return Reject(RejectReason(code), "D3-G reject")
    parsed = []
    for name, rects in zip(("frame_regions", "reference_regions"), lists):
        if len(rects) > MAX_D3_REGIONS:
            return _schema(f"{len(rects)} {name}, limit {MAX_D3_REGIONS}")
        out = []
        for r in rects:
            rect = _rect(r)
            if rect is None:
                return _schema(f"bad region in {name}: {r!r}")
            out.append(rect)
        parsed.append(tuple(out))
    return D3Reply(key=expect.key, frame_regions=parsed[0], reference_regions=parsed[1])


def has_person(r: AigReply) -> bool:
    return bool(r.people)


_U32 = 0xFFFFFFFF


def _schema(detail: str) -> Reject:
    return Reject(RejectReason.SCHEMA, detail)


def _number(v: object) -> bool:
    return type(v) in (int, float) and math.isfinite(v)


def _no_constant(name: str) -> object:
    raise ValueError(f"{name} is not JSON")


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("duplicate key")
    return d


def _matched(raw: bytes, expect: Frame, keys: tuple[str, ...]) -> dict[str, object] | Reject:
    """One JSON object line whose seq and crc match the frame, with exactly these keys (seq and crc checked first)."""
    try:
        raw = bytes(raw)
        line = raw[:-1] if raw.endswith(b"\n") else raw
        if b"\n" in line:
            return _schema("more than one line in one reply")
        data = json.loads(line.decode("utf-8"), parse_constant=_no_constant, object_pairs_hook=_no_duplicates)
    except (ValueError, TypeError, RecursionError) as e:  # UnicodeDecodeError and JSONDecodeError are ValueErrors
        return _schema(f"not one JSON object: {type(e).__name__}")
    if type(data) is not dict:
        return _schema("not a JSON object")
    seq, crc = data.get("seq"), data.get("crc")
    if type(seq) is not int or not 0 <= seq <= MAX_SEQ or type(crc) is not int or not 0 <= crc <= _U32:
        return _schema(f"seq {seq!r} or crc {crc!r} is not a u32")
    if seq != expect.key.seq:
        return Reject(RejectReason.WRONG_SEQ, f"reply seq {seq}, frame seq {expect.key.seq}")
    if crc != expect.crc32:
        return Reject(RejectReason.CRC_MISMATCH, f"reply crc {crc}, frame crc {expect.crc32}")
    if set(data) != set(keys):
        return _schema(f"keys {sorted(data)}, want {sorted(keys)}")
    return data


def _person_box(b: object) -> Box | None:
    """Round each coordinate half away from zero, clamp to the frame; None if the box is then empty."""
    if type(b) is not list or len(b) != AIG_BOX_LEN or type(b[0]) is not int or not all(map(_number, b[1:])):
        return None
    if not 0 <= b[1] <= 1:
        return None
    x1, x2 = (min(max(_round(v), 0), FRAME_WIDTH - 1) for v in (b[2], b[4]))
    y1, y2 = (min(max(_round(v), 0), FRAME_HEIGHT - 1) for v in (b[3], b[5]))
    if x1 >= x2 or y1 >= y2:
        return None
    return Box(x1, y1, x2, y2)


def _round(v: float) -> int:
    return math.floor(v + 0.5) if v >= 0 else -math.floor(0.5 - v)


def _rect(r: object) -> Rect | None:
    if type(r) is not list or len(r) != D3_RECT_LEN:
        return None
    try:
        return Rect(*r)
    except ValueError:  # Rect checks int coordinates, inside the frame, x1 <= x2 and y1 <= y2
        return None
