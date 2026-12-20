# OWNER: P1 (decode_strict). The Frame type is P0's contract: keep its fields.
"""One decoded BEV-CAM frame (design doc: Pi160 › Core › Types)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from .ids import FrameKey
from .protocol import FRAME_HEIGHT, FRAME_WIDTH

if TYPE_CHECKING:
    from .replies import Reject

FRAME_SHAPE = (FRAME_HEIGHT, FRAME_WIDTH, 3)  # BGR uint8, as cv2.imdecode with protocol.DECODE_FLAGS gives it


@dataclass(frozen=True)
class Frame:
    key: FrameKey
    captured_ns: int  # monotonic on Pi160 only; io/capture's timestamp, carried in FrameCaptured; never an identity
    jpeg: bytes
    crc32: int  # zlib.crc32(jpeg)
    # Read-only, decoded once with protocol.DECODE_FLAGS. Left out of ==/hash: the jpeg fixes the pixels.
    pixels: np.ndarray = field(compare=False, repr=False)

    def __post_init__(self) -> None:
        p = self.pixels
        if p.shape != FRAME_SHAPE or p.dtype != np.uint8 or p.flags.writeable:
            raise ValueError(f"pixels must be read-only uint8 {FRAME_SHAPE}, got {p.dtype} {p.shape}")


def decode_strict(jpeg: bytes, key: FrameKey, now_ns: int) -> Frame | Reject:
    """Decode a frame that becomes inflight; Reject(TRUNCATED) for a cut-short scan, Reject(JOINED) for a second SOI."""
    raise NotImplementedError
