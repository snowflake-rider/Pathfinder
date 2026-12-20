# OWNER: P2 (to_points). GridPoint, START_POINT and GOAL_POINT are P0's contract.
"""Route points on a Cartesian cell grid (design doc: Pi160 › Core › Types, Route points)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .plan import Route


@dataclass(frozen=True)
class GridPoint:
    """Cartesian, one unit = one cell; (0, 0) = the START cell's centre. A record, never a motion command."""

    x: float  # toward GOAL's column; a multiple of 0.5, since the planner steps half a cell sideways
    y: float  # toward GOAL's row


START_POINT = GridPoint(0.0, 0.0)
GOAL_POINT = GridPoint(8.0, 10.0)  # 9 columns, 11 rows between START and GOAL


def to_points(route: Route) -> tuple[GridPoint, ...]:
    """(0, 0) first, GOAL_POINT last; topst-mini's START (0.5, 12.5) and GOAL (8.5, 2.5), y down, map here."""
    return tuple(GridPoint(x - _START_CELL[0], _START_CELL[1] - y) for x, y in route.cells)


_START_CELL = (0.5, 12.5)  # planning/crossing.py START: column 0's centre, row 12's centre, y down
