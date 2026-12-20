# OWNER: P4
"""BEV-CAM capture: FFmpeg MJPEG output split into JPEGs (design doc: Pi160 › Worker › The I/O shell, Capture).

The only module that opens a camera, and the only camera it opens is BEV-CAM (Verification › BEV-CAM only).
It never decodes: decode_strict in core judges each JPEG that becomes inflight.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from typing import Protocol

from ..core.protocol import FRAME_HEIGHT, FRAME_WIDTH, MAX_JPEG
from ..core.state import FrameCaptured

# BEV-CAM, the overhead camera on Pi160 (topst-mini camera/mjpeg.py). No flag or variable can point capture
# at another device, so the rover's front camera is never opened.
BEV_CAM_DEVICE = "/dev/video0"
FRAME_RATE = 30
SOI = b"\xff\xd8"
EOI = b"\xff\xd9"
READ_CHUNK = 65536


def capture_command() -> list[str]:
    """FFmpeg copies BEV-CAM's own MJPEG to stdout unchanged."""
    return [
        "ffmpeg", "-nostdin", "-loglevel", "error",
        "-f", "v4l2", "-input_format", "mjpeg",
        "-video_size", f"{FRAME_WIDTH}x{FRAME_HEIGHT}", "-framerate", str(FRAME_RATE),
        "-i", BEV_CAM_DEVICE,
        "-an", "-c:v", "copy", "-flush_packets", "1", "-f", "mjpeg", "-",
    ]


class CaptureError(Exception):
    """The stream cannot go on (a frame over MAX_JPEG); capture ends."""


class MjpegSplitter:
    """Bytes in, whole JPEGs out: each runs from the first SOI before an EOI through that EOI.

    The bytes pass through unchanged, a second SOI inside included, so decode_strict can Reject(JOINED) them.
    Bytes before an SOI and an EOI with no SOI before it are skipped.
    """

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> list[bytes]:
        self._buf.extend(chunk)
        out: list[bytes] = []
        while (end := self._buf.find(EOI)) >= 0:
            start = self._buf.find(SOI, 0, end)
            if start >= 0:
                if end + 2 - start > MAX_JPEG:
                    raise CaptureError(f"JPEG of {end + 2 - start} bytes is over MAX_JPEG")
                out.append(bytes(self._buf[start : end + 2]))
            del self._buf[: end + 2]
        if len(self._buf) > MAX_JPEG:
            raise CaptureError(f"{len(self._buf)} bytes with no JPEG end, over MAX_JPEG")
        return out


class Camera(Protocol):
    """A source of whole JPEGs; the iterator ends when capture closes. replay/camera.py fakes it."""

    def jpegs(self) -> AsyncIterator[tuple[bytes, int]]:  # (jpeg, captured_ns on the monotonic clock)
        ...

    async def close(self) -> None: ...


class FfmpegCamera:
    """FFmpeg as a child, only while capture is open (Pi160 › Service › Children)."""

    def __init__(self) -> None:
        self._proc: asyncio.subprocess.Process | None = None

    async def jpegs(self) -> AsyncIterator[tuple[bytes, int]]:
        self._proc = await asyncio.create_subprocess_exec(
            *capture_command(), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE
        )
        assert self._proc.stdout is not None
        splitter = MjpegSplitter()
        while chunk := await self._proc.stdout.read(READ_CHUNK):
            stamp = time.monotonic_ns()  # every JPEG this read completes shares its arrival time
            for jpeg in splitter.feed(chunk):
                yield jpeg, stamp

    async def close(self) -> None:
        if self._proc is not None and self._proc.returncode is None:
            self._proc.terminate()
            await self._proc.wait()


async def capture_events(camera: Camera) -> AsyncIterator[FrameCaptured]:
    """Number every JPEG from 0 in this process, as FrameCaptured."""
    seq = 0
    async for jpeg, captured_ns in camera.jpegs():
        yield FrameCaptured(jpeg=jpeg, captured_ns=captured_ns, seq=seq)
        seq += 1
