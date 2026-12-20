# OWNER: P2
"""Write topst-mini's planner routes on its synthetic layouts to tests/parity/fixtures/planner/layouts.json.

Runs under topst-mini's own venv, read only:
    PYTHONDONTWRITEBYTECODE=1 <topst-mini>/grid-navigation/.venv/bin/python -B tests/parity/gen_planner_expected.py

Each row is one layout: the obstacle rectangles topst-mini's live planner gets (`unknown`), and the route
`planning.crossing.route_from_cell(unknown, START, TAPE_CORNERS)` returns for them, as live/aig.py calls it.
Sources: "d3" rows run topst-mini's real D3-G detector (live/d3_worker.analyze) on a drawn frame; "bbox" rows
give the wall's bounding rectangle, what a D3-G that sees the whole wall reports; "rects" rows are rectangle
lists from topst-mini's own tests.
"""

import json
import random
import sys
from pathlib import Path

TOPST_MINI = Path("/Users/snowflake/Workspace/topst-mini/grid-navigation")
OUT = Path(__file__).resolve().parent / "fixtures" / "planner" / "layouts.json"
sys.path.insert(0, str(TOPST_MINI))

import cv2 as cv  # noqa: E402
import numpy as np  # noqa: E402

from live import d3_worker, replay  # noqa: E402
from planning import crossing as grid  # noqa: E402

BLOCK = (154, 116, 212, 163)  # x1, y1, x2, y2 of the white block in tests/test_floor.py and issues/nav-07-tilt.md


def floor(shade=75):
    return np.full((480, 640, 3), shade, np.uint8)


def with_block(image):
    image[BLOCK[1] : BLOCK[3] + 1, BLOCK[0] : BLOCK[2] + 1] = 245
    return image


def d3_regions(image):
    jpeg = cv.imencode(".jpg", image, [cv.IMWRITE_JPEG_QUALITY, 98])[1].tobytes()
    return d3_worker.analyze(1, jpeg)["unknown"]


def wall_rows(name, corners, block):
    """The wall filled with 10 on a floor of 75 (assert_route_avoids_wall), seen by D3-G and as its bounding box."""
    image = with_block(floor()) if block else floor()
    cv.fillConvexPoly(image, np.int32(corners), (10, 10, 10))
    xs, ys = [x for x, _ in corners], [y for _, y in corners]
    bbox = [max(0, min(xs)), max(0, min(ys)), min(639, max(xs)), min(479, max(ys))]
    extra = {"wall": [list(c) for c in corners]}
    yield row(f"{name}/d3", "d3", d3_regions(image), **extra)
    yield row(f"{name}/bbox", "bbox", [bbox] + ([list(BLOCK)] if block else []), **extra)


def row(name, source, obstacles, **extra):
    status, cells = grid.route_from_cell(obstacles, grid.START, grid.TAPE_CORNERS)
    return {
        "name": name,
        "source": source,
        "obstacles": [list(map(int, r)) for r in obstacles],
        "status": status,
        "cells": [[float(x), float(y)] for x, y in cells],
        **extra,
    }


def layouts():
    # live/replay.py: the overhead replay's scenes, with the dark box AI-G alone sees.
    for count in (1, 2, 3):
        for roof in (False, True):
            for wall in (False, True):
                jpeg = replay.scene(count, roof=roof, wall=wall, dark_box=replay.YOLO_BOX)
                name = f"replay/count{count}{'-roof' if roof else ''}{'-wall' if wall else ''}"
                yield row(name, "d3", d3_worker.analyze(1, bytes(jpeg))["unknown"])

    # NAV-07 (issues/nav-07-tilt.md, test_floor.py test_thin_tilted_dark_wall_blocks_lock and the 72-case sweep).
    yield from wall_rows("nav07/a", [(0, 140), (540, 210), (540, 252), (0, 182)], block=False)
    yield from wall_rows("nav07/b", [(0, 200), (540, 250), (540, 289), (0, 239)], block=True)
    for tilt in range(20, 71, 10):
        for thickness in range(34, 45, 2):
            for left, right in ((200, 200 + tilt), (200 + tilt, 200)):
                corners = [(0, left), (540, right), (540, right + thickness), (0, left + thickness)]
                yield from wall_rows(f"nav07/sweep-l{left}-r{right}-t{thickness}", corners, block=True)

    # NAV-08: twelve thin tilted walls across START row 419, with the block (issues/nav-07-tilt.md#nav-08).
    # The issue gives (0,395),(540,425),(540,463),(0,433); the other eleven vary its top, slope and thickness.
    for top in (385, 395, 405):
        for slope in (30, -30):
            for thickness in (34, 38):
                corners = [(0, top), (540, top + slope), (540, top + slope + thickness), (0, top + thickness)]
                yield from wall_rows(f"nav08/top{top}-s{slope}-t{thickness}", corners, block=True)

    # Rectangle lists from topst-mini's tests (test_aig.py, test_floor.py), fed straight to the planner.
    rects = {
        "open": [],
        "block": [list(BLOCK)],
        "aig-left": [[175, 220, 245, 285]],
        "aig-right": [[350, 220, 420, 285]],
        "aig-two-chairs": [[122, 173, 295, 431], [304, 89, 449, 310]],
        "wide-barrier": [[20, 220, 619, 275]],
        "tilted-bounds": [[20, 150, 619, 345], list(BLOCK)],
        "tall-wall-and-block": [[274, 100, 334, 399], list(BLOCK)],
        "edge-wall-left": [[0, 72, 79, 419], [300, 80, 369, 279]],
        "edge-wall-right": [[584, 72, 639, 419], [270, 80, 339, 279]],
        "start-corner": [[0, 419, 38, 479]],
        "goal-corner": [[550, 60, 600, 80]],
    }
    for name, obstacles in rects.items():
        yield row(f"rects/{name}", "rects", obstacles)

    # Seeded random small boxes, so the A* costs and tie-breaks are compared on many different routes.
    rng = random.Random(20261220)
    for i in range(80):
        obstacles = []
        for _ in range(rng.randint(1, 4)):
            w, h = rng.randint(10, 90), rng.randint(10, 60)
            x, y = rng.randint(0, 639 - w), rng.randint(40, 479 - h)
            obstacles.append([x, y, x + w, y + h])
        yield row(f"random/{i:02d}", "random", obstacles)


def main():
    rows = list(layouts())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    meta = {"generator": "tests/parity/gen_planner_expected.py", "opencv": cv.__version__, "numpy": np.__version__}
    OUT.write_text(json.dumps({"meta": meta, "layouts": rows}, indent=1) + "\n")
    routes = sum(r["status"] == "ROUTE" for r in rows)
    print(f"{len(rows)} layouts, {routes} with a route -> {OUT}")


if __name__ == "__main__":
    main()
