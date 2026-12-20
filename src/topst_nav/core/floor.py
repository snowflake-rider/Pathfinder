# OWNER: P3 (observe_floor, calibrate, FloorReference.to_bytes/from_bytes). Types and constants are P0's contract.
"""Floor detection on D3-G (design doc: Boards › Floor detection). Pure; every floor constant lives here."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import numpy as np

from .replies import Rect

# ---- Constants (Floor detection › Constants; topst-mini grid-navigation/live/floor.py).
MIN_HEIGHT = 34  # rows; shortest frame region kept (floor.py:8, :150)
ROW_SPAN = MIN_HEIGHT // 2  # 17 rows; step of the row medians in the floor estimate (floor.py:12)
ROW_CONTRAST = 24  # gray levels off the floor estimate that make an obstacle pixel (floor.py:13)
VERTICAL_SPAN = MIN_HEIGHT - 1  # 33 rows; vertical opening kernel, also for the reference mask (floor.py:14)
MIN_WIDTH = 42  # px; narrowest frame region kept (floor.py:150)
MIN_AREA = 1450  # px^2; smallest frame region kept (floor.py:150)
REF_MIN_AREA = 200  # px^2; reference regions' only size floor; new in the rebuild
T = ROW_CONTRAST  # reference difference threshold and the most a pixel may spread across calibration
CALIBRATION_FRAMES = 30  # R is their per-pixel median


@dataclass(frozen=True, eq=False)
class FloorReference:
    """Empty-floor reference R. Identity ==: compare pixels with np.array_equal."""

    pixels: np.ndarray = field(repr=False)  # uint8 gray (FRAME_HEIGHT, FRAME_WIDTH), per-pixel median
    threshold: int = T  # a default you can change

    def to_bytes(self) -> bytes:
        """The bytes of protocol.FLOOR_REFERENCE_PATH."""
        raise NotImplementedError

    @classmethod
    def from_bytes(cls, raw: bytes) -> FloorReference:
        """Inverse of to_bytes; raise ValueError on bytes to_bytes never makes."""
        raise NotImplementedError


@dataclass(frozen=True)
class FloorResult:
    frame_regions: tuple[Rect, ...]  # observe() unchanged; step() judges EMPTY on these alone
    reference_regions: tuple[Rect, ...]  # can only add obstacles


class CalibrationRefusal(Enum):
    SPREAD = "SPREAD"  # some pixel's max - min across the frames exceeds T
    FRAME_REGION = "FRAME_REGION"  # some frame has a frame-detector region
    FRAME_COUNT = "FRAME_COUNT"  # not CALIBRATION_FRAMES frames of FRAME_SHAPE


@dataclass(frozen=True)
class Refused:
    reason: CalibrationRefusal
    detail: str


def observe_floor(image: np.ndarray, ref: FloorReference) -> FloorResult:
    """image: BGR uint8 FRAME_SHAPE decoded with protocol.DECODE_FLAGS. Never returns EMPTY."""
    raise NotImplementedError


def calibrate(images: tuple[np.ndarray, ...], threshold: int = T) -> FloorReference | Refused:
    """images: CALIBRATION_FRAMES BGR frames from io/capture with the grid empty."""
    raise NotImplementedError
