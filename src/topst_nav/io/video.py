# OWNER: P4
"""PublishFrame to the MoQ video track (design doc: Pi160 › Worker › The I/O shell, Encoder).

The encoder is a thread with its own asyncio loop behind a one-frame slot: each new frame overwrites
the slot and the encoder writes the newest, one write() at a time. `moq` is imported only inside the
encoder thread, so nothing imports it unless the worker runs with --video URL.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Generic, Protocol, TypeVar

import cv2

from ..core.plan import RenderedFrame
from ..core.protocol import FRAME_HEIGHT, FRAME_WIDTH

BROADCAST = "bev-01"  # default --broadcast, the NATS node id; every process publishes under it, so <moq-watch> follows a Restart
FRAME_RATE = 30
BITRATE = 1_500_000
CLOSE_WAIT_S = 1.0  # the encoder thread's join at close; part of DRAIN_BOUND_S

T = TypeVar("T")
log = logging.getLogger(__name__)


class OneFrameSlot(Generic[T]):
    """One variable under a lock: put() overwrites, take() returns the newest and empties the slot."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._item: T | None = None

    def put(self, item: T) -> None:
        with self._lock:
            self._item = item

    def take(self) -> T | None:
        with self._lock:
            item, self._item = self._item, None
            return item


class VideoSink(Protocol):
    def start(self) -> None: ...

    def put(self, frame: RenderedFrame, captured_ns: int) -> None:
        """Called on the loop for each PublishFrame; never blocks it."""

    def close(self) -> None: ...


class MoqVideo:
    """moq.video.Producer over QUIC only, OpenH264 at about 1.5 Mbit/s, timestamps captured_ns // 1000 in µs."""

    def __init__(self, url: str, broadcast: str = BROADCAST) -> None:
        self.url, self.broadcast = url, broadcast
        self.slot: OneFrameSlot[tuple[RenderedFrame, int]] = OneFrameSlot()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._main, name="encoder", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def put(self, frame: RenderedFrame, captured_ns: int) -> None:
        self.slot.put((frame, captured_ns))
        self._poke()

    def close(self) -> None:
        self._stop.set()
        self._poke()
        self._thread.join(CLOSE_WAIT_S)

    def _poke(self) -> None:
        loop, wake = self._loop, self._wake
        if loop is not None and wake is not None:
            loop.call_soon_threadsafe(wake.set)

    def _main(self) -> None:
        try:
            asyncio.run(self._encode())
        except Exception:
            log.exception("encoder thread ended")

    async def _encode(self) -> None:
        import moq  # only here: replay and a worker without --video never import it

        self._wake = asyncio.Event()
        self._loop = asyncio.get_running_loop()
        origin = moq.OriginProducer()
        route = origin.route(self.broadcast)
        catalog = moq.media.CatalogProducer(route.broadcast)
        producer = await moq.video.Producer.open(
            catalog,
            moq.video.EncoderInput(
                format=moq.video.PixelFormat.rgba(),
                width=FRAME_WIDTH,
                height=FRAME_HEIGHT,
                framerate=moq.video.FrameRate(numerator=FRAME_RATE, denominator=1),
            ),
            moq.video.EncoderOutput(
                codec=moq.video.Codec.h264(), bitrate=BITRATE, backend=moq.video.Backend.SOFTWARE()
            ),
        )
        route.announce()
        async with moq.connect(self.url, websocket=moq.WebSocketConfig(enabled=False), publish=origin):
            while not self._stop.is_set():
                await self._wake.wait()
                self._wake.clear()
                item = self.slot.take()
                if item is None:
                    continue
                frame, captured_ns = item
                rgba = cv2.cvtColor(frame.pixels, cv2.COLOR_BGR2RGBA).tobytes()
                stamp = moq.Timestamp(captured_ns // 1000, 1_000_000)
                await producer.write(moq.video.Frame(timestamp=stamp, data=rgba))
            await producer.finish()
