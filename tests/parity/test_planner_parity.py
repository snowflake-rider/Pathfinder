# OWNER: P2
"""plan() against topst-mini's live planner on its synthetic layouts (design doc: Verification › Parity).

The expected routes come from tests/parity/gen_planner_expected.py, run under topst-mini's own venv. Each
difference is a named row in DIFFERENCES with its reason; today there are none.
"""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from topst_nav.core.grid import GOAL_POINT, START_POINT, to_points
from topst_nav.core.plan import NoRoute, Observation, Route, _strip, plan
from topst_nav.core.replies import Rect

LAYOUTS = json.loads((Path(__file__).parent / "fixtures" / "planner" / "layouts.json").read_text())["layouts"]
BY_NAME = {row["name"]: row for row in LAYOUTS}

# name -> why the rebuild's route differs from topst-mini's. Empty: every layout gives the same route.
DIFFERENCES: dict[str, str] = {}

# topst-mini's D3-G misses these NAV-08 walls (issues/nav-07-tilt.md#nav-08, open there), so both planners,
# fed the same regions, route across them. A floor gap for Boards › Floor detection, never a planner one:
# the bbox row of each layout, the whole wall reported, is blocked (test_reported_walls_are_never_crossed).
NAV08_D3_MISSES = frozenset(
    {
        "nav08/top395-s30-t34/d3",
        "nav08/top395-s30-t38/d3",
        "nav08/top405-s30-t34/d3",
        "nav08/top405-s30-t38/d3",
        "nav08/top405-s-30-t34/d3",
    }
)


def planned(row) -> Route | NoRoute:
    return plan(Observation(tuple(Rect(*r) for r in row["obstacles"])))


def crosses(route: Route, wall) -> bool:
    """topst-mini's assert_route_avoids_wall: the swept chassis corridor never covers a wall pixel."""
    mask = np.zeros((480, 640), np.uint8)
    cv2.fillConvexPoly(mask, np.int32(wall), 1)
    corridor = np.zeros_like(mask)
    for a, b in zip(route.cells, route.cells[1:]):
        ends = []
        for x, y in (a, b):
            left, right, top, bottom = _strip(x, y)
            ends.extend((round(u), round(v)) for u in (left, right) for v in (top, bottom))
        cv2.fillConvexPoly(corridor, cv2.convexHull(np.int32(ends)), 1)
    return bool(np.count_nonzero(corridor & mask))


def test_fixture_covers_the_layouts():
    groups = {name.split("/")[0] for name in BY_NAME}
    assert groups == {"replay", "nav07", "nav08", "rects", "random"}
    assert sum(name.startswith("nav08/") and name.endswith("/bbox") for name in BY_NAME) == 12
    assert sum(name.startswith("nav07/") and name.endswith("/bbox") for name in BY_NAME) == 74
    assert sum(row["status"] == "ROUTE" for row in LAYOUTS) >= 50, "too few routes to compare the search"
    assert set(DIFFERENCES) <= set(BY_NAME)


@pytest.mark.parametrize("row", LAYOUTS, ids=[row["name"] for row in LAYOUTS])
def test_same_route_as_topst_mini(row):
    if row["name"] in DIFFERENCES:
        pytest.skip(DIFFERENCES[row["name"]])
    got = planned(row)
    if row["status"] == "WAIT":
        assert got == NoRoute()
        return
    assert row["status"] == "ROUTE"
    assert isinstance(got, Route)
    assert np.allclose(np.array(got.cells), np.array(row["cells"]), rtol=0, atol=1e-9)
    points = to_points(got)
    assert (points[0], points[-1]) == (START_POINT, GOAL_POINT)


@pytest.mark.parametrize(
    "row",
    [row for row in LAYOUTS if "wall" in row and row["source"] == "bbox"],
    ids=lambda row: row["name"],
)
def test_reported_walls_are_never_crossed(row):
    """NAV-07 and NAV-08: a wall D3-G reports whole never gets a route across it."""
    got = planned(row)
    assert got == NoRoute() or not crosses(got, row["wall"])


def test_nav08_misses_are_topst_minis_floor_gap():
    crossing = set()
    for row in LAYOUTS:
        if "wall" in row and row["source"] == "d3":
            got = planned(row)
            if isinstance(got, Route) and crosses(got, row["wall"]):
                crossing.add(row["name"])
    assert crossing == NAV08_D3_MISSES
