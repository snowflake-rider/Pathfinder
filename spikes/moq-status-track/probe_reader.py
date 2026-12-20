"""Headless Window reader (not throttled like a background browser tab) for the late-join test.

Subscribes to the status Window through the relay and reports: time to the first record, how many
records came restated (event time != record ts_us), skips, and every stall (no push for > 0.5 s).

Run: .venv/bin/python -I probe_reader.py NAME SECONDS [relay_url]
"""

from __future__ import annotations

import asyncio
import json
import sys
import time

import moq

BROADCAST = "spike/rover"
STATUS_TRACK = "status.json"


async def main(name: str, seconds: float, url: str) -> None:
    t0 = time.monotonic()
    report: dict = {"reader": name, "pushes": 0, "restated": 0, "skipped": 0, "stalls": [], "skips": []}
    async with moq.Client(url, tls=moq.ClientTls(insecure=True)) as client:
        broadcast = await client.request(BROADCAST)
        track = await broadcast.subscribe_track(STATUS_TRACK)
        last_push = None
        async with moq.json.WindowConsumer(track) as window:
            while time.monotonic() - t0 < seconds:
                try:
                    timed = await asyncio.wait_for(window.__anext__(), timeout=max(0.1, seconds - (time.monotonic() - t0)))
                except (asyncio.TimeoutError, StopAsyncIteration):
                    break
                now = time.monotonic() - t0
                event = timed.value
                if isinstance(event, moq.json.WindowEventPush):
                    record = event.value
                    report["pushes"] += 1
                    if timed.timestamp.value != record["ts_us"]:
                        report["restated"] += 1
                    report.setdefault("first", {"s": round(now, 3), "key": record["key"]})
                    if last_push is not None and now - last_push > 0.5:
                        report["stalls"].append({"at_s": round(last_push, 2), "gap_s": round(now - last_push, 2), "resumed_key": record["key"]})
                    last_push = now
                    report["last_key"] = record["key"]
                elif isinstance(event, moq.json.WindowEventSkip):
                    report["skipped"] += len(event.range)
                    report["skips"].append({"at_s": round(now, 2), "range": [event.range.start, event.range.stop]})
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], float(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "http://localhost:4443"))
