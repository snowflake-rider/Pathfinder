# OWNER: P4
"""Fake AI-G and D3-G for replay: scripted JSON reply lines through the io/boards Boards interface, no TCP.

Each line goes through io.boards.reply_event, as a line read off a socket does. A scenario is a pure
function of the request number n (0, 1, ... in send order) to the two lines and their delays.
Fault scenarios repeat a cycle so the route shows, hides and comes back:

- requests n % CYCLE in FAULT_WINDOW carry the fault; the others are clean.
- clear: AI-G no people; D3-G one region outside the grid, so the route shows after 3 pairs.
- wall: D3-G adds a wall across the whole crossing on every frame: NO_PATH.
- person: AI-G reports one person in the fault window.
- crc_bad: AI-G's crc is off by one bit in the fault window: Reject(CRC_MISMATCH).
- no_reference: D3-G rejects every frame with NO_REFERENCE (no reference loaded): reason recalibrate.
- empty: D3-G's frame_regions is empty in the fault window: Reject(EMPTY).
- board_timeout: D3-G answers LATE_S after the request in the fault window, past board_reply_ms.
- capture_end: clean boards; the fake camera ends (replay/camera.py).
- stall: clean for the first STALL_AFTER requests, then D3-G never answers again.
"""

from __future__ import annotations

import asyncio
import json
import zlib
from dataclasses import dataclass

from ..core.protocol import D3_REJECT_NO_REFERENCE, PERSON_CLASS
from ..core.state import Board
from ..io.boards import OnLost, OnReply, reply_event
from .scenarios import Scenario

AIG_DELAY_S = 0.015
D3_DELAY_S = 0.025
LATE_S = 0.25  # past board_reply_ms = 150 from captured_ns
CYCLE = 45
FAULT_WINDOW = range(15, 30)
STALL_AFTER = 15

CLEAR_REGION = (0, 0, 31, 31)  # inside the frame, above and left of the crossing grid
WALL_REGION = (0, 230, 639, 275)  # the full width across the crossing
PERSON_BOX = (1, 0.9, 300.0, 150.0, 360.0, 330.0)


@dataclass(frozen=True)
class Reply:
    board: Board
    line: bytes
    delay_s: float


def _aig(seq: int, crc: int, boxes: list) -> bytes:
    body = {"seq": seq, "crc": crc, "prep": 0.0, "npu": 0.0, "post": 0.0, "work": 0.0, "boxes": boxes}
    return json.dumps(body, separators=(",", ":")).encode() + b"\n"


def _d3(seq: int, crc: int, frame_regions: list, reject: str | None = None) -> bytes:
    body = {"seq": seq, "crc": crc, "reject": reject, "frame_regions": frame_regions, "reference_regions": []}
    return json.dumps(body).encode() + b"\n"


def script(scenario: Scenario, n: int, seq: int, crc: int) -> list[Reply]:
    """The replies to request n (frame seq, JPEG crc). A board missing from the list never answers."""
    fault = n % CYCLE in FAULT_WINDOW
    boxes: list = []
    aig_crc = crc
    regions = [list(CLEAR_REGION)]
    reject = None
    d3_delay = D3_DELAY_S
    if scenario is Scenario.WALL:
        regions.append(list(WALL_REGION))
    elif scenario is Scenario.PERSON and fault:
        boxes = [list(PERSON_BOX)]
    elif scenario is Scenario.CRC_BAD and fault:
        aig_crc = crc ^ 1
    elif scenario is Scenario.NO_REFERENCE:
        regions, reject = [], D3_REJECT_NO_REFERENCE
    elif scenario is Scenario.EMPTY and fault:
        regions = []
    elif scenario is Scenario.BOARD_TIMEOUT and fault:
        d3_delay = LATE_S
    assert all(box[0] == PERSON_CLASS for box in boxes)
    replies = [Reply("aig", _aig(seq, aig_crc, boxes), AIG_DELAY_S)]
    if not (scenario is Scenario.STALL and n >= STALL_AFTER):
        replies.append(Reply("d3", _d3(seq, crc, regions, reject), d3_delay))
    return replies


class FakeBoards:
    def __init__(self, scenario: Scenario) -> None:
        self.scenario = scenario
        self.requests = 0
        self._handles: list[asyncio.TimerHandle] = []

    async def open(self, on_reply: OnReply, on_lost: OnLost) -> None:
        self._on_reply = on_reply

    async def connected(self) -> None:
        pass

    def send(self, seq: int, jpeg: bytes) -> None:
        loop = asyncio.get_running_loop()
        for reply in script(self.scenario, self.requests, seq, zlib.crc32(jpeg)):
            event = reply_event(reply.board, reply.line, seq)
            self._handles.append(loop.call_later(reply.delay_s, self._on_reply, event))
        self._handles = [h for h in self._handles if not h.cancelled() and h.when() > loop.time()]
        self.requests += 1

    async def close(self) -> None:
        for handle in self._handles:
            handle.cancel()
