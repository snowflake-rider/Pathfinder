# OWNER: P0
"""Why a frame or a reply is held (design doc: Pi160 › Core › Types). Imports nothing from frame.py or replies.py."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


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
