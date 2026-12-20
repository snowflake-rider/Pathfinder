# OWNER: P1 (decode_strict). The Frame type is P0's contract: keep its fields.
"""One decoded BEV-CAM frame (design doc: Pi160 › Core › Types)."""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field

import cv2
import numpy as np

from .ids import FrameKey
from .protocol import DECODE_FLAGS, FRAME_HEIGHT, FRAME_SHAPE, FRAME_WIDTH, MAX_JPEG
from .rejects import Reject, RejectReason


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


def decode_strict(jpeg: bytes, key: FrameKey, captured_ns: int) -> Frame | Reject:
    """Decode a frame that becomes inflight; Reject(TRUNCATED) for a cut-short scan, Reject(JOINED) for a second SOI."""
    import simplejpeg  # Pi160 only: D3-G imports this module through replies.py and has only OpenCV and NumPy

    jpeg = bytes(jpeg)
    if not 0 < len(jpeg) <= MAX_JPEG:
        return Reject(RejectReason.TRUNCATED, f"size {len(jpeg)} outside 1..{MAX_JPEG}")
    walked = _walk_markers(jpeg)
    if isinstance(walked, tuple):
        reason, detail = walked
        return Reject(RejectReason[reason], detail)
    # libjpeg fills a scan cut short before EOI with zeros and returns a full-size image (NAV-03), printing only a
    # warning to fd 2. simplejpeg's strict decode (libjpeg-turbo's TurboJPEG API) turns that warning into an error
    # and prints nothing, so it runs first and a bad frame never reaches cv2.
    try:
        simplejpeg.decode_jpeg(jpeg, colorspace="BGR", strict=True)
    except ValueError as e:
        return Reject(RejectReason.TRUNCATED, f"libjpeg: {e}")
    pixels = _decode(jpeg)
    if pixels is None or pixels.shape != FRAME_SHAPE or pixels.dtype != np.uint8:
        shape = None if pixels is None else pixels.shape
        return Reject(RejectReason.TRUNCATED, f"cv2 decoded {shape}, want {FRAME_SHAPE}")
    pixels.flags.writeable = False
    return Frame(key=key, captured_ns=captured_ns, jpeg=jpeg, crc32=zlib.crc32(jpeg), pixels=pixels)


_SOI, _EOI, _SOS, _DRI = 0xD8, 0xD9, 0xDA, 0xDD
_SOF_SEQUENTIAL = (0xC0, 0xC1)  # baseline and extended sequential Huffman: one scan holds every block
_RST = range(0xD0, 0xD8)


def _decode(jpeg: bytes) -> np.ndarray | None:
    return cv2.imdecode(np.frombuffer(jpeg, np.uint8), DECODE_FLAGS)


def _walk_markers(jpeg: bytes) -> int | tuple[str, str]:
    """The EOI marker's offset, or (RejectReason name, detail) unless this is one whole sequential JPEG.

    The strict decode catches a scan cut inside a restart interval; the RSTn count catches one cut at an interval's end.
    """
    n = len(jpeg)
    if jpeg[:2] != b"\xff\xd8":
        return ("TRUNCATED", "no SOI at the start")
    i, mcus, components, interval, scans, restarts = 2, None, 0, 0, 0, 0
    while True:
        if i >= n or jpeg[i] != 0xFF:
            return ("TRUNCATED", f"no marker at byte {i}")
        start = i
        while i < n and jpeg[i] == 0xFF:  # fill bytes before a marker
            i += 1
        if i >= n:
            return ("TRUNCATED", "ends inside a marker")
        marker = jpeg[i]
        i += 1
        if marker == _SOI:
            return ("JOINED", f"second SOI at byte {start}")
        if marker == _EOI:
            rest = jpeg[i:]
            if b"\xff\xd8" in rest:
                return ("JOINED", f"SOI after EOI at byte {start}")
            if rest:
                return ("TRUNCATED", f"{len(rest)} bytes after EOI")
            if scans != 1:
                return ("TRUNCATED", f"{scans} scans, want 1")
            if interval and restarts != -(-mcus // interval) - 1:
                return ("TRUNCATED", f"{restarts} restart markers for {mcus} MCUs every {interval}")
            return start
        if marker in _RST or marker in (0x00, 0x01):  # RSTn, a stuffed byte or TEM belong inside a scan
            return ("TRUNCATED", f"marker 0x{marker:02X} outside a scan at byte {start}")
        if i + 2 > n:
            return ("TRUNCATED", f"segment 0x{marker:02X} cut short")
        length = int.from_bytes(jpeg[i : i + 2], "big")
        if length < 2 or i + length > n:
            return ("TRUNCATED", f"segment 0x{marker:02X} length {length} runs past the end")
        body = jpeg[i + 2 : i + length]
        i += length
        if marker in _SOF_SEQUENTIAL:
            if mcus is not None:
                return ("TRUNCATED", "second SOF")
            mcus, components = _mcu_count(body), body[5] if len(body) > 5 else 0
            if mcus is None:
                return ("TRUNCATED", "bad SOF")
            # Before any decoder runs: an 8000x8000 JPEG fits MAX_JPEG but decodes to ~192 MB in each of them.
            height, width = int.from_bytes(body[1:3], "big"), int.from_bytes(body[3:5], "big")
            if (height, width) != (FRAME_HEIGHT, FRAME_WIDTH):
                return ("TRUNCATED", f"SOF size {width}x{height}, want {FRAME_WIDTH}x{FRAME_HEIGHT}")
        elif marker == _DRI:
            if len(body) != 2:
                return ("TRUNCATED", "bad DRI")
            interval = int.from_bytes(body, "big")
        elif marker == _SOS:
            if mcus is None or not body or body[0] != components:
                return ("TRUNCATED", "not one sequential Huffman scan of every component")
            scans += 1
            i, restarts = _skip_scan(jpeg, i)
            if i < 0:
                return ("TRUNCATED", "scan has no marker after it")
            if restarts < 0:
                return ("TRUNCATED", "restart markers out of order")


def _mcu_count(sof: bytes) -> int | None:
    """MCUs in one scan of every component (ITU T.81 A.2), from the SOF segment body."""
    if len(sof) < 6:
        return None
    height, width, count = int.from_bytes(sof[1:3], "big"), int.from_bytes(sof[3:5], "big"), sof[5]
    if count == 0 or len(sof) != 6 + 3 * count or height == 0 or width == 0:
        return None
    factors = [(sof[7 + 3 * c] >> 4, sof[7 + 3 * c] & 15) for c in range(count)]
    if any(not (1 <= h <= 4 and 1 <= v <= 4) for h, v in factors):
        return None
    if count == 1:  # a single-component scan is not interleaved: one block per MCU
        return -(-width // 8) * -(-height // 8)
    hmax, vmax = max(h for h, _ in factors), max(v for _, v in factors)
    return -(-width // (8 * hmax)) * -(-height // (8 * vmax))


def _skip_scan(jpeg: bytes, i: int) -> tuple[int, int]:
    """(offset of the first marker after the entropy-coded data at i, RSTn count), -1 for no marker or a bad order."""
    n, restarts = len(jpeg), 0
    while True:
        j = jpeg.find(b"\xff", i)
        if j < 0:
            return -1, restarts
        k = j + 1
        while k < n and jpeg[k] == 0xFF:
            k += 1
        if k >= n:
            return -1, restarts
        if jpeg[k] == 0x00:
            i = k + 1
            continue
        if jpeg[k] in _RST:
            if jpeg[k] != 0xD0 + restarts % 8:
                return j, -1
            restarts += 1
            i = k + 1
            continue
        return j, restarts
