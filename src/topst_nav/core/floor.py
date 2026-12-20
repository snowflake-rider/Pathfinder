# OWNER: P3 (observe_floor, calibrate, FloorReference.to_bytes/from_bytes). Types and constants are P0's contract.
"""Floor detection on D3-G (design doc: Boards › Floor detection). Pure; every floor constant lives here."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import struct
import zlib

import cv2
import numpy as np

from .frame import FRAME_SHAPE
from .protocol import FRAME_HEIGHT, FRAME_WIDTH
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
        p = self.pixels
        if p.shape != FRAME_SHAPE[:2] or p.dtype != np.uint8:
            raise ValueError(f"pixels must be uint8 {FRAME_SHAPE[:2]}, got {p.dtype} {p.shape}")
        if type(self.threshold) is not int or not 0 <= self.threshold <= 255:
            raise ValueError(f"threshold must be an int in 0..255, got {self.threshold!r}")
        body = struct.pack(_REF_HEADER, _REF_MAGIC, FRAME_HEIGHT, FRAME_WIDTH, self.threshold) + p.tobytes()
        return body + struct.pack("!I", zlib.crc32(body))

    @classmethod
    def from_bytes(cls, raw: bytes) -> FloorReference:
        """Inverse of to_bytes; raise ValueError on bytes to_bytes never makes."""
        raw = bytes(raw)
        if len(raw) != _REF_SIZE:
            raise ValueError(f"floor reference must be {_REF_SIZE} bytes, got {len(raw)}")
        body, (crc,) = raw[:-4], struct.unpack("!I", raw[-4:])
        if zlib.crc32(body) != crc:
            raise ValueError("floor reference CRC mismatch")
        magic, height, width, threshold = struct.unpack_from(_REF_HEADER, body)
        if magic != _REF_MAGIC or (height, width) != FRAME_SHAPE[:2]:
            raise ValueError(f"not a floor reference: magic {magic!r}, size {width}x{height}")
        pixels = np.frombuffer(body, np.uint8, offset=_REF_HEADER_SIZE).reshape(FRAME_SHAPE[:2])
        return cls(pixels=pixels, threshold=threshold)


# File layout: magic, height, width, threshold (u16 BE, u16 BE, u8), the gray pixels row-major, CRC-32 of all before it.
_REF_MAGIC = b"TOPSTFR1"
_REF_HEADER = "!8sHHB"
_REF_HEADER_SIZE = struct.calcsize(_REF_HEADER)
_REF_SIZE = _REF_HEADER_SIZE + FRAME_HEIGHT * FRAME_WIDTH + 4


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
    _check_image(image)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    flagged = np.abs(gray.astype(np.int16) - ref.pixels.astype(np.int16)) > ref.threshold
    tall = cv2.morphologyEx(
        flagged.astype(np.uint8), cv2.MORPH_OPEN, _VERTICAL_KERNEL, borderType=cv2.BORDER_CONSTANT, borderValue=0
    )
    closed = cv2.morphologyEx(tall, cv2.MORPH_CLOSE, _CLOSE_KERNEL)
    reference = tuple(
        Rect(int(x), int(y), int(x + w - 1), int(y + h - 1))
        for x, y, w, h, area in cv2.connectedComponentsWithStats(closed)[2][1:]
        if area >= REF_MIN_AREA
    )
    return FloorResult(frame_regions=_frame_regions(image), reference_regions=reference)


def calibrate(images: tuple[np.ndarray, ...], threshold: int = T) -> FloorReference | Refused:
    """images: CALIBRATION_FRAMES BGR frames from io/capture with the grid empty."""
    if len(images) != CALIBRATION_FRAMES or any(
        not isinstance(i, np.ndarray) or i.shape != FRAME_SHAPE or i.dtype != np.uint8 for i in images
    ):
        shapes = sorted({f"{getattr(i, 'dtype', type(i))} {getattr(i, 'shape', '')}" for i in images})
        detail = f"need {CALIBRATION_FRAMES} uint8 {FRAME_SHAPE} frames, got {len(images)}: {shapes}"
        return Refused(CalibrationRefusal.FRAME_COUNT, detail)
    gray = np.stack([cv2.cvtColor(i, cv2.COLOR_BGR2GRAY) for i in images])
    spread = gray.max(axis=0).astype(np.int16) - gray.min(axis=0)
    if (worst := int(spread.max())) > threshold:
        y, x = np.unravel_index(int(spread.argmax()), spread.shape)
        return Refused(CalibrationRefusal.SPREAD, f"pixel ({x}, {y}) spreads {worst} > {threshold}")
    for n, image in enumerate(images):
        if regions := _frame_regions(image):
            return Refused(CalibrationRefusal.FRAME_REGION, f"frame {n} has frame regions {regions}")
    ordered = np.sort(gray, axis=0).astype(np.uint16)
    middle = CALIBRATION_FRAMES // 2  # an even count: the median is the mean of the two middle values, rounded down
    pixels = ((ordered[middle - 1] + ordered[middle]) // 2).astype(np.uint8)
    pixels.setflags(write=False)
    return FloorReference(pixels=pixels, threshold=threshold)


def _check_image(image: np.ndarray) -> None:
    if image.shape != FRAME_SHAPE or image.dtype != np.uint8:
        raise ValueError(f"image must be uint8 {FRAME_SHAPE}, got {image.dtype} {image.shape}")


# ---- The frame detector, ported unchanged from topst-mini grid-navigation/live/floor.py:17-152.
# The tape corners are topst-mini planning/crossing.py:24-25, the JPEG pixels of START's and GOAL's tape corners.
_START_TAPE = (38, 419)
_GOAL_TAPE = (555, 72)
_SAMPLE_STRIDE = 4  # floor.py:9
_VERTICAL_KERNEL = np.ones((VERTICAL_SPAN, 1), np.uint8)
_CLOSE_KERNEL = np.ones((9, 9), np.uint8)


def _frame_regions(image: np.ndarray) -> tuple[Rect, ...]:
    """topst-mini observe(): the frame-only detector's regions, inclusive, in connected-component order."""
    _check_image(image)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    saturation = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)[:, :, 1]
    background, foreground = _floor_contrast(gray)
    white = ((gray > background + 33) & (saturation < 60)).astype(np.uint8)
    white = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    foreground |= (gray > background + 65) | ((saturation > 95) & (gray > 55))
    _remove_tape(foreground, white)
    foreground = cv2.morphologyEx(foreground, cv2.MORPH_CLOSE, _CLOSE_KERNEL)
    return tuple(
        Rect(int(x), int(y), int(x + w - 1), int(y + h - 1))
        for x, y, w, h, area in cv2.connectedComponentsWithStats(foreground)[2][1:]
        if w >= MIN_WIDTH and h >= MIN_HEIGHT and area >= MIN_AREA
    )


def _remove_tape(foreground: np.ndarray, white: np.ndarray) -> None:
    """Drop only isolated white components confined to the measured tape arms (floor.py:17-35). Writes foreground."""
    for corner, offsets, thickness in (
        (_START_TAPE, ((16, -41), (0, 0), (46, 0)), 22),
        (_GOAL_TAPE, ((-25, 0), (0, 0), (7, 13)), 9),
    ):
        points = np.int32(offsets) + np.int32(corner)
        x, y, w, h = cv2.boundingRect(points)
        x, y = max(0, x - thickness), max(0, y - thickness)
        roi = np.s_[y : y + h + 2 * thickness, x : x + w + 2 * thickness]
        region = foreground[roi]
        tape = np.zeros_like(region)
        cv2.polylines(tape, [points - np.int32([x, y])], False, 1, thickness)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(region)
        for i, (_, _, width, height, area) in enumerate(stats[1:], 1):
            if width < w * 0.75 or height < h * 0.75:
                continue
            component = labels == i
            if tape[component].all() and white[roi][component].sum() >= 0.85 * area:
                region[component] = 0


def _floor_brightness(samples: np.ndarray) -> tuple[np.ndarray, slice]:
    """Row lighting and the band where a wide obstacle obscures it (floor.py:38-77)."""
    background = np.median(samples, axis=1, keepdims=True)
    upper = _GOAL_TAPE[1] + ROW_SPAN // 2
    lower = _START_TAPE[1] - ROW_SPAN // 2
    top_edges = np.abs(background[:upper] - background[upper]) > ROW_CONTRAST // 2
    bottom_edges = np.abs(background[lower + 1 :] - background[lower]) > ROW_CONTRAST // 2
    top = 1 + np.flatnonzero(top_edges).max(initial=-1)
    bottom = lower + 1 + np.flatnonzero(bottom_edges).min(initial=len(bottom_edges))
    rows = cv2.morphologyEx(
        background[top:bottom], cv2.MORPH_CLOSE, _VERTICAL_KERNEL, borderType=cv2.BORDER_CONSTANT, borderValue=255
    )[:, 0]
    background[top:bottom, 0] = rows
    change = rows[ROW_SPAN:] - rows[:-ROW_SPAN]
    steps = np.flatnonzero(np.abs(change) > ROW_CONTRAST)
    if not steps.size:
        return background, slice(0, 0)
    first = max(0, steps[0] - ROW_SPAN)
    last = min(len(rows) - 1, steps[-1] + 2 * ROW_SPAN)
    target = background[top:bottom, 0]
    if np.all(change[steps] > 0) or np.all(change[steps] < 0):
        support = (np.abs(samples[top:bottom] - rows[:, None]) < ROW_CONTRAST).sum(axis=1)
        above, below = support[: first + 1].max(), support[last:].max()
        if above > below or (above == below and rows[first] < rows[last]):
            last = len(rows) - 1
            target[first:] = rows[first]
        else:
            first = 0
            target[: last + 1] = rows[last]
    else:
        target[first : last + 1] = np.linspace(rows[first], rows[last], last - first + 1)
    return background, slice(top + first, top + last + 1)


def _side_lighting(gray: np.ndarray) -> np.ndarray:
    """Horizontal lighting from smooth floor rows inside the tape (floor.py:80-105)."""
    rows = slice(_GOAL_TAPE[1], _START_TAPE[1] + 1, _SAMPLE_STRIDE)
    sample = gray[rows, ::_SAMPLE_STRIDE].astype(np.int16)
    span = ROW_SPAN // _SAMPLE_STRIDE
    smooth = np.all(np.abs(sample[:, span:] - sample[:, :-span]) <= ROW_CONTRAST // 2, axis=1)
    if smooth.any():
        sample = sample[smooth]
    center = np.median(sample, axis=1, keepdims=True)
    offset = np.median(sample - center, axis=0)
    change = offset[span:] - offset[:-span]
    steps = np.flatnonzero(np.abs(change) > ROW_CONTRAST // 2)
    columns = np.arange(len(offset))
    if steps.size:
        keep = np.ones(len(offset), bool)
        for step in steps:
            keep[step + 1 : step + span] = False
        columns = np.flatnonzero(keep)
        runs = np.cumsum(np.diff(columns, prepend=-1) > 1) % 2
        columns = columns[runs == np.bincount(runs).argmax()]
    x = np.arange(gray.shape[1])
    return np.interp(x, columns * _SAMPLE_STRIDE, offset[columns]).astype(np.int16)


def _floor_contrast(gray: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Barriers even when a diagonal crosses less than half of each row (floor.py:108-130)."""
    offset = _side_lighting(gray)
    sample = gray[:, ::_SAMPLE_STRIDE]
    corrected = sample - offset[::_SAMPLE_STRIDE]
    background, band = _floor_brightness(corrected)
    y = np.arange(len(gray))
    outside = (y < _GOAL_TAPE[1]) | (y > _START_TAPE[1])
    outside[band] = False
    raw = np.median(sample[outside], axis=1, keepdims=True).astype(np.int16)
    lit = np.abs(corrected[outside] - background[outside]).sum(axis=1)
    uniform = np.abs(sample[outside] - raw).sum(axis=1)
    background = background.astype(np.int16) + offset
    background[outside] = np.where((lit < uniform)[:, None], background[outside], raw)
    mask = (np.abs(gray - background) > ROW_CONTRAST).astype(np.uint8)
    tall = cv2.morphologyEx(mask, cv2.MORPH_OPEN, _VERTICAL_KERNEL, borderType=cv2.BORDER_CONSTANT, borderValue=0)
    tall[band] = mask[band]
    return background, tall
