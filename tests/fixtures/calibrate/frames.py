"""Fake BEV-CAM frames for the `topst calibrate` tests: deterministic JPEGs of the empty grid and its faults.

Generated on the fly, so no binary fixture is committed. `python -m tests.fixtures.calibrate.frames DIR`
writes one JPEG of each scene to DIR for a look by eye.
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

from topst_nav.core.protocol import FRAME_HEIGHT, FRAME_WIDTH, MAX_JPEG

# Boxes as (x1, y1, x2, y2, gray), inclusive, in frame pixels.
PERSON = (250, 150, 390, 330, 40)  # big enough for the frame detector
SMALL = (300, 200, 335, 243, 40)  # 36x44 on the crossing: under the frame detector's limits, the reference finds it
CORNER = (560, 400, 639, 479, 30)  # outside the crossing; the frame detector finds it, so frame_regions is not empty
WALL = (0, 230, 639, 275, 40)  # across the whole crossing: no route

FLOOR = 118
_TEXTURE = np.clip(np.random.default_rng(0).normal(FLOOR, 4, (FRAME_HEIGHT, FRAME_WIDTH, 3)), 0, 255)


def floor_jpeg(seed: int, boxes=(), *, level: int = FLOOR, size: tuple[int, int] = (FRAME_WIDTH, FRAME_HEIGHT)) -> bytes:
    """One frame: a fixed floor texture, light per-frame sensor noise (seed), the two tape bends, then the boxes."""
    noise = np.random.default_rng(seed).normal(0, 0.8, (FRAME_HEIGHT, FRAME_WIDTH, 1))
    img = np.clip(_TEXTURE + (level - FLOOR) + noise, 0, 255).astype(np.uint8)
    for a, b in (((38, 419), (38, 380)), ((38, 419), (80, 419)), ((555, 72), (515, 72)), ((555, 72), (555, 110))):
        cv2.line(img, a, b, (235, 235, 235), 4)
    for x1, y1, x2, y2, gray in boxes:
        img[y1 : y2 + 1, x1 : x2 + 1] = gray
    if size != (FRAME_WIDTH, FRAME_HEIGHT):
        img = cv2.resize(img, size)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    assert ok
    return buf.tobytes()


def run(n: int, boxes=(), first_seed: int = 0) -> list[bytes]:
    return [floor_jpeg(first_seed + i, boxes) for i in range(n)]


def damaged_jpeg() -> bytes:
    """SOI, junk, EOI: io/capture splits it out as a JPEG, and cv2.imdecode returns None."""
    return b"\xff\xd8" + bytes(range(256)) * 8 + b"\xff\xd9"


def truncated_jpeg(seed: int) -> bytes:
    """The first half of a real frame and an EOI: it still decodes, with the lost half filled in grey."""
    jpeg = floor_jpeg(seed)
    return jpeg[: len(jpeg) // 2] + b"\xff\xd9"


def oversized_jpeg() -> bytes:
    """SOI, MAX_JPEG zero bytes, EOI: io/capture raises CaptureError on it."""
    return b"\xff\xd8" + b"\x00" * MAX_JPEG + b"\xff\xd9"


def joined_jpeg(seed: int) -> bytes:
    """The first half of one frame run into a whole second frame: io/capture splits it out as one JPEG."""
    jpeg = floor_jpeg(seed)
    return jpeg[: len(jpeg) // 2] + floor_jpeg(seed + 1)


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    scenes = {
        "empty": floor_jpeg(0),
        "person": floor_jpeg(0, [PERSON]),
        "small_corner": floor_jpeg(0, [SMALL, CORNER]),
        "wall_corner": floor_jpeg(0, [WALL, CORNER]),
        "bright": floor_jpeg(0, level=150),
        "qvga": floor_jpeg(0, size=(320, 240)),
        "truncated": truncated_jpeg(0),
        "joined": joined_jpeg(0),
    }
    for name, jpeg in scenes.items():
        (out / f"{name}.jpg").write_bytes(jpeg)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
