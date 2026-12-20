# OWNER: P4
"""Fake BEV-CAM for replay: one synthetic 640x480 JPEG at 30 fps through the io/capture Camera interface.

No device is opened. capture_end stops after CAPTURE_END_FRAMES, which io/runtime turns into CaptureEnded.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator

import cv2
import numpy as np

from ..core.protocol import FRAME_HEIGHT, FRAME_WIDTH
from .scenarios import Scenario

FRAME_PERIOD_S = 1 / 30
CAPTURE_END_FRAMES = 90  # three seconds, so a few routes are drawn before the stream ends


def floor_jpeg() -> bytes:
    """A grey floor with light noise and the two white tape bends (topst-mini START (38, 419), GOAL (555, 72))."""
    rng = np.random.default_rng(7)
    img = np.clip(rng.normal(118, 4, (FRAME_HEIGHT, FRAME_WIDTH, 3)), 0, 255).astype(np.uint8)
    cv2.line(img, (38, 419), (38, 380), (235, 235, 235), 4)
    cv2.line(img, (38, 419), (80, 419), (235, 235, 235), 4)
    cv2.line(img, (555, 72), (515, 72), (235, 235, 235), 4)
    cv2.line(img, (555, 72), (555, 110), (235, 235, 235), 4)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    assert ok
    return buf.tobytes()


class FakeCamera:
    def __init__(self, scenario: Scenario, period_s: float = FRAME_PERIOD_S) -> None:
        self.scenario, self.period_s = scenario, period_s
        self.jpeg = floor_jpeg()

    async def jpegs(self) -> AsyncIterator[tuple[bytes, int]]:
        sent = 0
        while self.scenario is not Scenario.CAPTURE_END or sent < CAPTURE_END_FRAMES:
            await asyncio.sleep(self.period_s)
            yield self.jpeg, time.monotonic_ns()
            sent += 1

    async def close(self) -> None:
        pass
