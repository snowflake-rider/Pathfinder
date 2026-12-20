# OWNER: P0
"""Replay scenario names: `python -m topst_nav replay --scenario NAME` (BUILD_PLAN.md › P0)."""

from enum import Enum


class Scenario(Enum):
    CLEAR = "clear"  # empty-floor reference loaded, walls clear of the crossing: the route shows after 3 pairs
    WALL = "wall"  # a wall across the crossing: NO_PATH
    PERSON = "person"  # AI-G reports a person: the frame is held and the route hidden
    CRC_BAD = "crc_bad"  # a board reply's crc differs from the frame's: Reject(CRC_MISMATCH)
    NO_REFERENCE = "no_reference"  # D3-G replies reject=NO_REFERENCE: reason recalibrate
    EMPTY = "empty"  # D3-G's frame_regions is empty: Reject(EMPTY)
    BOARD_TIMEOUT = "board_timeout"  # a board misses board_reply_ms: the frame is held, the gate resets
    CAPTURE_END = "capture_end"  # the camera stream ends: Exit(CAPTURE_ENDED), status 1
    STALL = "stall"  # a board never answers: no board is free, so nothing is drawn and the watchdog pings stop


DEFAULT_SCENARIO = Scenario.CLEAR
