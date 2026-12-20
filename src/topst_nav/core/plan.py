# OWNER: P2 (observe, plan, draw). The types are P0's contract: keep their fields.
"""Planner and render (design doc: Pi160 › Core › Types, Plan and draw in step())."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .frame import FRAME_SHAPE, Frame
from .ids import FrameKey
from .replies import Box, Pair, Rect


@dataclass(frozen=True)
class Observation:
    obstacles: tuple[Rect, ...]  # every D3-G region of the pair, frame and reference; people never become obstacles


@dataclass(frozen=True)
class Route:
    cells: tuple[tuple[float, float], ...]  # START to GOAL in topst-mini's planner grid (planning/crossing.py, y down)


@dataclass(frozen=True)
class NoRoute:
    """No crossing found; the frame is drawn without the route."""


@dataclass(frozen=True)
class RenderedFrame:
    """What draw() returns; PublishFrame carries it to the encoder's one-frame slot."""

    key: FrameKey
    # BGR uint8 FRAME_SHAPE. Left out of ==/hash: two RenderedFrames compare by key.
    pixels: np.ndarray = field(compare=False, repr=False)

    def __post_init__(self) -> None:
        if self.pixels.shape != FRAME_SHAPE or self.pixels.dtype != np.uint8:
            raise ValueError(f"pixels must be uint8 {FRAME_SHAPE}, got {self.pixels.dtype} {self.pixels.shape}")


def observe(pair: Pair) -> Observation:
    """obstacles = every region in pair.d3, frame and reference; step() has already held an EMPTY pair."""
    raise NotImplementedError


def plan(obs: Observation) -> Route | NoRoute:
    raise NotImplementedError


def draw(frame: Frame, obstacles: tuple[Rect, ...], people: tuple[Box, ...], route: Route | None) -> RenderedFrame:
    """Grid, START, GOAL, obstacle outlines, person boxes, the seq in a corner, and the route unless None."""
    raise NotImplementedError
