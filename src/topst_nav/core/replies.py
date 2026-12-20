# OWNER: P1 (parse_aig, parse_d3, has_person). The types and RejectCounts are P0's contract: keep their fields.
"""Board replies, rejects and pairs (design doc: Pi160 › Core › Types, Boards › Exchange)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .frame import Frame
from .ids import FrameKey
from .protocol import FRAME_HEIGHT, FRAME_WIDTH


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
    raise NotImplementedError


def parse_d3(raw: bytes, expect: Frame) -> D3Reply | Reject:
    """One D3-G JSON line; a wire code becomes that Reject; a wire EMPTY or a code with regions is Reject(SCHEMA)."""
    raise NotImplementedError


def has_person(r: AigReply) -> bool:
    raise NotImplementedError
