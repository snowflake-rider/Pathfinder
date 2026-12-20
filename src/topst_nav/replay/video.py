# OWNER: P4
"""Null video sink for replay: frames land in the one-frame slot and no encoder takes them."""

from __future__ import annotations

from ..core.ids import FrameKey
from ..core.plan import RenderedFrame
from ..io.video import OneFrameSlot


class NullVideo:
    def __init__(self) -> None:
        self.slot: OneFrameSlot[tuple[RenderedFrame, int]] = OneFrameSlot()
        self.frames = 0
        self.last_key: FrameKey | None = None

    def start(self) -> None:
        pass

    def put(self, frame: RenderedFrame, captured_ns: int) -> None:
        self.slot.put((frame, captured_ns))
        self.frames += 1
        self.last_key = frame.key

    def close(self) -> None:
        pass
