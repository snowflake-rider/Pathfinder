# OWNER: P2 (observe, plan, draw). The types are P0's contract: keep their fields.
"""Planner and render (design doc: Pi160 › Core › Types, Plan and draw in step())."""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from functools import cache

import cv2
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
    return Observation(obstacles=pair.d3.frame_regions + pair.d3.reference_regions)


def plan(obs: Observation) -> Route | NoRoute:
    """topst-mini's live search (planning/crossing.py route_from_cell from START, search.py Graph.plan)."""
    nodes = _graph().search(obs.obstacles)
    return Route(cells=tuple(_GRAPH_CELLS[n] for n in nodes)) if nodes else NoRoute()


def draw(frame: Frame, obstacles: tuple[Rect, ...], people: tuple[Box, ...], route: Route | None) -> RenderedFrame:
    """Grid, START, GOAL, obstacle outlines, person boxes, the seq in a corner, and the route unless None."""
    im = frame.pixels
    columns, rows, landmarks = _grid_lines()
    tint = im.copy()
    for b in people:
        cv2.rectangle(tint, (b.x1, b.y1), (b.x2, b.y2), _PERSON_TINT, -1)
    for _, corners, color in landmarks:
        cv2.fillConvexPoly(tint, corners, color)
    out = cv2.addWeighted(im, 0.57, tint, 0.43, 0)
    lines = out.copy()
    cv2.polylines(lines, columns, False, _GRID_COLOR, 1, cv2.LINE_AA)
    for a, z in rows:
        cv2.line(lines, a, z, _GRID_COLOR, 1, cv2.LINE_AA)
    out = cv2.addWeighted(out, 0.62, lines, 0.38, 0)
    for name, corners, color in landmarks:
        cv2.polylines(out, [corners], True, color, 3, cv2.LINE_AA)
        cx, cy = corners.mean(axis=0).astype(int)
        _label(out, int(cx), int(cy) + 8, name, color)
    for r in obstacles:
        cv2.rectangle(out, (r.x1, r.y1), (r.x2, r.y2), _OBSTACLE_COLOR, 2)
        cv2.putText(out, "Obstacle", (r.x1, max(r.y1 - 6, 15)), 0, 0.46, _OBSTACLE_COLOR, 1, cv2.LINE_AA)
    if route is not None:
        path = np.int32([[round(v) for v in _point(x, y)] for x, y in route.cells])
        cv2.polylines(out, [path], False, _ROUTE_COLOR, 3, cv2.LINE_AA)
    _stamp(out, f"seq {frame.key.seq}")
    # People last, labels before outlines, so every person outline is whole on top of everything else.
    for b in people:
        _person_label(out, b)
    for b in people:
        cv2.rectangle(out, (b.x1, b.y1), (b.x2, b.y2), _PERSON_COLOR, 2, cv2.LINE_8)
    return RenderedFrame(key=frame.key, pixels=out)


# ---- Planner geometry: topst-mini planning/crossing.py with the live tape alignment (TAPE_CORNERS) only.

_ROWS = 14
_COLS = 9
_LANES = 2 * _COLS - 1  # half-cell lateral steps between column centres
_MARGIN_FRACTION = 0.8 / 16  # extra clearance as a fraction of the row width
_HALF_WIDTH = 0.5
_VISIBLE_TOP = 2
_VISIBLE_BOTTOM = _VISIBLE_TOP + 11
_START_TAPE = (38, 419)  # the white L-tape bends: outer corners of the live grid
_GOAL_TAPE = (555, 72)
_TOP_LEFT_X = 81
_BOTTOM_RIGHT_X = 625
_START_CELL = (0.5, _VISIBLE_BOTTOM - 0.5)  # (0.5, 12.5), y down
_GOAL_CELL = (_COLS - 0.5, _VISIBLE_TOP + 0.5)  # (8.5, 2.5)


def _depth(y: float) -> float:
    t = y / _ROWS
    return 0.7 * t + 0.3 * t * t


_NEAR = _depth(_VISIBLE_BOTTOM)
_FAR = _depth(_VISIBLE_TOP)


def _row_width(y: float) -> float:
    return 436 + 204 * _depth(y)


def _edges(f: float) -> tuple[float, float]:
    left = _TOP_LEFT_X + f * (_START_TAPE[0] - _TOP_LEFT_X)
    right = _GOAL_TAPE[0] + f * (_BOTTOM_RIGHT_X - _GOAL_TAPE[0])
    return left, right


def _point(x: float, y: float) -> tuple[float, float]:
    """A planner cell (x, y down) in the frame's pixels."""
    f = (_depth(y) - _FAR) / (_NEAR - _FAR)
    left, right = _edges(f)
    v = _GOAL_TAPE[1] + f * (_START_TAPE[1] - _GOAL_TAPE[1])
    return left + (right - left) * x / _COLS, v


def _strip(x: float, y: float) -> list[float]:
    """[left, right, top, bottom] pixels the chassis covers at cell (x, y), with its margin."""
    left, center = _point(x - _HALF_WIDTH, y)
    right, _ = _point(x + _HALF_WIDTH, y)
    width = max(_row_width(y), (right - left) * _COLS / (2 * _HALF_WIDTH))  # never shrink the chassis
    pad = max(0, width * _HALF_WIDTH / _COLS - (right - left) / 2)
    left, right = left - pad, right + pad
    margin = _MARGIN_FRACTION * width
    return [left - margin, right + margin, center - margin, center + margin]


def _layout() -> tuple[int, list[tuple[float, float]], list[tuple[int, int]], int]:
    """remaining_graph(START): (steps, cells, edges, goal); node = lane * steps + step."""
    x, y = _START_CELL
    lane_start = round(2 * x - 1)
    lane_goal = round(2 * _GOAL_CELL[0] - 1)
    moves = max(1, abs(lane_goal - lane_start), math.ceil(abs(y - _GOAL_CELL[1]) - 1e-8))
    steps = moves + 1
    cells = [
        _START_CELL
        if step == 0 and lane == lane_start
        else ((lane + 1) / 2, _GOAL_CELL[1] + (y - _GOAL_CELL[1]) * (moves - step) / moves)
        for lane in range(_LANES)
        for step in range(steps)
    ]
    edges = []
    for u in range(len(cells)):
        lane, step = divmod(u, steps)
        for other in range(max(0, lane - 1), min(_LANES, lane + 2)):  # swept sideways exits on the same row too
            for next_step in range(step, min(steps, step + 2)):
                v = other * steps + next_step
                if u != v:
                    edges.append((u, v))
    return steps, cells, edges, lane_goal * steps + moves


_STEPS, _GRAPH_CELLS, _GRAPH_EDGES, _GOAL_NODE = _layout()
_START_NODE = round(2 * _START_CELL[0] - 1) * _STEPS


@dataclass(frozen=True)
class _Graph:
    """topst-mini planning/search.py: A* on a fixed map, fewest moves first, then lowest exposure."""

    points: np.ndarray  # (nodes, 2) pixel centres
    adj: tuple[tuple[tuple[int, int, float], ...], ...]  # per node: (v, edge, pixel distance)
    sweeps: np.ndarray  # (edges, 2, 4): the chassis strip at each end of each edge

    def blocked(self, boxes: tuple[Rect, ...]) -> np.ndarray:
        """Edges whose swept strip meets a box, contact included: the four overlap intervals intersect."""
        mask = np.zeros(len(self.sweeps), dtype=bool)
        if not boxes:
            return mask
        b = np.array([(r.x1, r.y1, r.x2, r.y2) for r in boxes], dtype=float)
        bl, bt, br, bb = (b[:, i, None, None] for i in range(4))  # (boxes, 1, 1)
        left, right, top, bottom = (self.sweeps[None, :, :, i] for i in range(4))  # (1, edges, 2)
        lo = np.zeros((len(b), len(mask)))
        hi = np.ones((len(b), len(mask)))
        for overlap in (right - bl, br - left, bottom - bt, bb - top):
            a, z = overlap[..., 0], overlap[..., 1]
            diff = z - a
            cut = np.divide(-a, diff, out=np.zeros_like(a), where=diff != 0)
            lo = np.where(diff > 0, np.maximum(lo, cut), lo)
            hi = np.where(diff < 0, np.minimum(hi, cut), hi)
            hi[(a < 0) & (z < 0)] = -1
        return (lo <= hi).any(axis=0)

    def risks(self, boxes: tuple[Rect, ...]) -> np.ndarray:
        x, y = self.points.T
        risk = np.zeros(len(x))
        for r in boxes:  # one box at a time, in order, so the sums match topst-mini to the last bit
            dx = np.maximum(0, np.maximum(r.x1 - x, x - r.x2))
            dy = np.maximum(0, np.maximum(r.y1 - y, y - r.y2))
            risk += np.exp(-(dx * dx + dy * dy) / (2 * 48**2))
        return risk

    def search(self, boxes: tuple[Rect, ...]) -> list[int]:
        """Nodes START to GOAL, or [] when every way is blocked."""
        blocked, risk = self.blocked(boxes), self.risks(boxes)
        best = {_START_NODE: (0, 0.0)}
        queue = [(0, 0.0, 0, _START_NODE)]
        previous: dict[int, int] = {}
        while queue:
            _, cost, moves, u = heapq.heappop(queue)
            if (moves, cost) != best[u]:
                continue
            if u == _GOAL_NODE:
                path = [u]
                while u != _START_NODE:
                    u = previous[u]
                    path.append(u)
                return path[::-1]
            for v, edge, distance in self.adj[u]:
                if blocked[edge]:
                    continue
                new_cost = cost + distance * (1 + 2.5 * (risk[u] + risk[v]))
                score = moves + 1, new_cost
                if v not in best or score < best[v]:
                    best[v] = score
                    previous[v] = u
                    lane, step = divmod(v, _STEPS)
                    remaining = max(abs(_GOAL_NODE // _STEPS - lane), _STEPS - 1 - step)
                    heapq.heappush(queue, (moves + 1 + remaining, new_cost, moves + 1, v))
        return []


@cache
def _graph() -> _Graph:
    points = np.array([_point(*c) for c in _GRAPH_CELLS])
    adj: list[list[tuple[int, int, float]]] = [[] for _ in _GRAPH_CELLS]
    for edge, (u, v) in enumerate(_GRAPH_EDGES):
        adj[u].append((v, edge, math.dist(points[u], points[v])))
    strips = np.asarray([_strip(*c) for c in _GRAPH_CELLS], dtype=float)
    sweeps = strips[np.asarray(_GRAPH_EDGES, dtype=int)]
    for a in (points, sweeps):
        a.setflags(write=False)
    return _Graph(points=points, adj=tuple(map(tuple, adj)), sweeps=sweeps)


# ---- Drawing: topst-mini live/render.py, plus the route and the seq stamp (Pi160 › Worker › Rendering). BGR.

_GRID_COLOR = (235, 245, 255)
_START_COLOR = (155, 244, 80)
_GOAL_COLOR = (255, 236, 76)
_PERSON_TINT = (0, 115, 255)
_PERSON_COLOR = (55, 55, 255)
_OBSTACLE_COLOR = (228, 140, 255)
_ROUTE_COLOR = (60, 220, 60)
_LABEL_BG = (40, 25, 12)


def _pixel(x: float, y: float) -> tuple[int, int]:
    u, v = _point(x, y)
    return round(u), round(v)


@cache
def _grid_lines() -> tuple[tuple[np.ndarray, ...], tuple[tuple[tuple[int, int], tuple[int, int]], ...], tuple]:
    """Column polylines, row lines and the START and GOAL cells, all in pixels; built once."""
    rows = range(_VISIBLE_TOP, _VISIBLE_BOTTOM + 1)
    columns = tuple(np.int32([_pixel(i, j) for j in rows]) for i in range(_COLS + 1))
    edges = tuple((_pixel(0, j), _pixel(_COLS, j)) for j in rows)
    landmarks = []
    for name, (cx, cy), color in (("START", _START_CELL, _START_COLOR), ("GOAL", _GOAL_CELL, _GOAL_COLOR)):
        x, y = cx - 0.5, cy - 0.5
        corners = np.int32([_pixel(x, y), _pixel(x + 1, y), _pixel(x + 1, y + 1), _pixel(x, y + 1)])
        landmarks.append((name, corners, color))
    for a in (*columns, *(c for _, c, _ in landmarks)):
        a.setflags(write=False)
    return columns, edges, tuple(landmarks)


def _label(out: np.ndarray, x: int, y: int, text: str, color: tuple[int, int, int]) -> None:
    width = cv2.getTextSize(text, 0, 0.44, 1)[0][0] + 10
    x = min(out.shape[1] - width, max(0, x - width // 2))
    y = max(18, y)
    cv2.rectangle(out, (x, y - 18), (x + width, y + 2), _LABEL_BG, -1)
    cv2.putText(out, text, (x + 5, y - 4), 0, 0.44, color, 1, cv2.LINE_AA)


def _person_label(out: np.ndarray, b: Box) -> None:
    w = cv2.getTextSize("Person", 0, 0.46, 1)[0][0] + 12
    x = min(b.x1, out.shape[1] - w)
    y = b.y1 - 21 if b.y1 >= 22 else b.y1 + 1
    cv2.rectangle(out, (x, y), (x + w, y + 20), _PERSON_COLOR, -1)
    cv2.putText(out, "Person", (x + 6, y + 15), 0, 0.46, (24, 19, 12), 1, cv2.LINE_AA)


def _stamp(out: np.ndarray, text: str) -> None:
    """Small text in the bottom-right corner, on a dark box so it reads on any floor."""
    (w, h), _ = cv2.getTextSize(text, 0, 0.4, 1)
    x, y = out.shape[1] - w - 8, out.shape[0] - 6
    cv2.rectangle(out, (x - 4, y - h - 4), (x + w + 4, y + 3), _LABEL_BG, -1)
    cv2.putText(out, text, (x, y), 0, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
