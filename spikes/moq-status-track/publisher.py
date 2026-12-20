"""Spike publisher: synthetic H.264 video plus a JSON status Window keyed by the same timestamp.

Every frame is drawn in memory (no camera). Frame `key` is a counter; its media timestamp is
`key * FRAME_US` microseconds, and the status entry for that frame is appended at the very same
timestamp, and the record also carries `ts_us` itself. The page matches the record to the frame.

Run: .venv/bin/python publisher.py [relay_url]
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from typing import cast

import moq

WIDTH, HEIGHT = 320, 240
FPS = 30
FRAME_US = 1_000_000 // FPS  # 33_333 us per frame
BROADCAST = "spike/rover"
STATUS_TRACK = "status.json"
WINDOW_FRAMES = 5 * FPS  # records the status window retains: the last 5 s of frames

# 3x5 bitmap digits, one string per row.
FONT = {
    "0": ["111", "101", "101", "101", "111"],
    "1": ["010", "110", "010", "010", "111"],
    "2": ["111", "001", "111", "100", "111"],
    "3": ["111", "001", "111", "001", "111"],
    "4": ["101", "101", "111", "001", "001"],
    "5": ["111", "100", "111", "001", "111"],
    "6": ["111", "100", "111", "101", "111"],
    "7": ["111", "001", "010", "010", "010"],
    "8": ["111", "101", "111", "101", "111"],
    "9": ["111", "101", "111", "001", "111"],
}
CELL = 12  # pixels per font dot


def draw(key: int) -> bytes:
    """An RGBA picture: background hue cycles with the key, the key printed in white digits."""
    bg = bytes(((key * 7) % 256, (key * 3) % 256, 96, 255))
    row = bytearray(bg * WIDTH)
    pixels = bytearray(row * HEIGHT)
    text = str(key)
    x0 = (WIDTH - len(text) * 4 * CELL) // 2
    y0 = (HEIGHT - 5 * CELL) // 2
    white = b"\xff\xff\xff\xff"
    for i, ch in enumerate(text):
        for r, bits in enumerate(FONT[ch]):
            for c, bit in enumerate(bits):
                if bit != "1":
                    continue
                x = x0 + (i * 4 + c) * CELL
                for y in range(y0 + r * CELL, y0 + (r + 1) * CELL):
                    start = (y * WIDTH + x) * 4
                    pixels[start : start + CELL * 4] = white * CELL
    return bytes(pixels)


async def main(url: str) -> None:
    async with moq.Client(url, tls=moq.ClientTls(insecure=True)) as client:
        route = client.route(BROADCAST, hidden=True)
        broadcast = route.broadcast
        catalog = moq.media.CatalogProducer(broadcast)

        video = await moq.video.Producer.open(
            catalog,
            moq.video.EncoderInput(
                format=moq.video.PixelFormat.rgba(),
                width=WIDTH,
                height=HEIGHT,
                framerate=moq.video.FrameRate(numerator=FPS, denominator=1),
            ),
            moq.video.EncoderOutput(
                codec=moq.video.Codec.h264(),
                backend=cast(moq.video.Backend, moq.video.Backend.SOFTWARE()),
            ),
        )

        # The status track: a sliding Window of JSON records, one per frame, pushed at that frame's
        # timestamp (microsecond scale) and popped once older than WINDOW_FRAMES. No refresh by
        # default: a late joiner reads the open group from its header, and the window rolls a group
        # on its own at its frame cap. In this spike any refresh ratio (0 or 8) stalled every reader
        # for ~17 s after a join-triggered roll (see RESULT.md). STATUS_REFRESH_RATIO=0|8 reproduces it.
        ratio_env = os.environ.get("STATUS_REFRESH_RATIO", "none")
        ratio = None if ratio_env == "none" else int(ratio_env)
        track = broadcast.publish_track(
            STATUS_TRACK,
            moq.TrackInfo(timescale=1_000_000, max_age=None, refresh=moq.TrackRefresh(ratio=ratio)),
        )
        print(f"status window refresh ratio={ratio}", flush=True)
        status = moq.json.WindowProducer(track)
        held = 0

        route.announce()
        print(f"publishing {BROADCAST} to {url}", flush=True)

        start = time.monotonic()
        key = 0
        while True:
            ts = moq.Timestamp(key * FRAME_US, 1_000_000)
            # Status first, so the entry is on the wire no later than the picture it describes.
            # The record carries its own key and timestamp: a record a reader first learns of from a
            # restating group header arrives stamped with the header's time, not its push time.
            route_state = "shown" if (key // 90) % 2 == 0 else "hidden"
            status.push({"key": key, "ts_us": key * FRAME_US, "route": route_state}, ts)
            held += 1
            if held > WINDOW_FRAMES:
                status.pop(held - WINDOW_FRAMES, ts)
                held = WINDOW_FRAMES
            await video.write(moq.video.Frame(timestamp=ts, data=draw(key)))
            if key % FPS == 0:
                print(f"key={key} ts_us={key * FRAME_US}", flush=True)
            key += 1
            delay = start + key / FPS - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4443"))
