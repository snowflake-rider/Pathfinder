"""Write tests/parity/fixtures/floor/: layout JPEGs and topst-mini's frame-detector regions for each.

Run under topst-mini's own venv, read-only:
    PYTHONDONTWRITEBYTECODE=1 /Users/snowflake/Workspace/topst-mini/grid-navigation/.venv/bin/python -B \
        tests/parity/gen_floor_expected.py

Each layout is drawn on an empty floor, encoded as JPEG, decoded with the shared flags and run through topst-mini's
live/floor.py observe(). The JPEG bytes are stored, so both sides decode the same bytes. Each floor is stored too:
the rebuild calibrates its reference R from it. Layouts come from topst-mini tests/test_floor.py, issues/nav-01-floor.md,
parallel-repairs.md (NAV-04), parallel-a9cacc4.md (NAV-05), nav-07-tilt.md (NAV-07, NAV-08) and live/replay.py scene().
"""

import json
import sys
from pathlib import Path

import cv2 as cv
import numpy as np

TOPST_MINI = Path("/Users/snowflake/Workspace/topst-mini/grid-navigation")
sys.path.insert(0, str(TOPST_MINI))
from live import floor, replay  # noqa: E402  (topst-mini)

OUT = Path(__file__).resolve().parent / "fixtures" / "floor"
DECODE_FLAGS = cv.IMREAD_COLOR | cv.IMREAD_IGNORE_ORIENTATION  # == topst_nav.core.protocol.DECODE_FLAGS
QUALITY = 98  # topst-mini tests/test_floor.py remote()
BLOCK = np.s_[116:164, 154:213]  # the isolated 245 block most topst-mini floor tests add


def flat(level):
    return np.full((480, 640, 3), level, np.uint8)


def columns(left, right):
    return np.broadcast_to(np.linspace(left, right, 640)[None, :, None], (480, 640, 3)).astype(np.uint8)


FLOORS = {"flat75": flat(75), "flat170": flat(170), "cols145_180": columns(145, 180)}


def poly(image, corners, shade):
    cv.fillConvexPoly(image, np.int32(corners), (shade,) * 3)
    return [list(map(int, p)) for p in corners]


def layouts():
    """(name, tag, floor, image, wall corners or None, wall bounds or None, tolerance)."""
    # NAV-01 (issues/nav-01-floor.md; test_wide_walls_cannot_be_locked)
    image = columns(145, 180).copy()
    image[220:276, 20:620] = 100
    yield "nav01_dark", "NAV-01", "cols145_180", image, None, [20, 220, 619, 275], 1
    image = flat(170)
    image[BLOCK] = 245
    image[220:276, 20:620] = 245
    yield "nav01_white", "NAV-01", "flat170", image, None, [20, 220, 619, 275], 1
    # NAV-04 (parallel-repairs.md; test_wall_covering_less_than_half_of_every_row_blocks_lock)
    for left, right in ((160, 280), (280, 160)):
        for shade in (100, 235):
            image = flat(170)
            image[BLOCK] = 245
            corners = poly(image, [(20, left), (619, right), (619, right + 55), (20, left + 55)], shade)
            if shade == 235:
                image = cv.GaussianBlur(image, (0, 0), 2)
            yield f"nav04_{left}_{right}_{shade}", "NAV-04", "flat170", image, corners, [20, 160, 619, 335], 4
    # NAV-05 (parallel-a9cacc4.md; test_tall_wall_and_isolated_block_cannot_be_locked)
    for shade in (100, 220):
        image = flat(170)
        image[BLOCK] = 245
        image[100:400, 274:335] = shade
        yield f"nav05_{shade}", "NAV-05", "flat170", image, None, [274, 100, 334, 399], 1
    # NAV-07: the issue's two layouts (test_thin_tilted_dark_wall_blocks_lock) and 18 of the 72-case sweep
    # (test_tilted_dark_walls_34_to_44_px_thick_block_lock); tests/core/test_floor_props.py runs all 72
    for block, corners in (
        (False, [(0, 140), (540, 210), (540, 252), (0, 182)]),
        (True, [(0, 200), (540, 250), (540, 289), (0, 239)]),
    ):
        image = flat(75)
        if block:
            image[BLOCK] = 245
        wall = poly(image, corners, 10)
        yield f"nav07_issue_{'block' if block else 'bare'}", "NAV-07", "flat75", image, wall, None, 0
    for tilt in (20, 40, 70):
        for thickness in (34, 38, 44):
            for left, right in ((200, 200 + tilt), (200 + tilt, 200)):
                image = flat(75)
                image[BLOCK] = 245
                wall = poly(image, [(0, left), (540, right), (540, right + thickness), (0, left + thickness)], 10)
                yield f"nav07_{left}_{right}_{thickness}", "NAV-07", "flat75", image, wall, None, 0
    # NAV-08: twelve thin tilted walls across START row 419, with the block (nav-07-tilt.md › NAV-08). The issue
    # gives (0,395),(540,425),(540,463),(0,433); the set is P2's (tests/parity/gen_planner_expected.py), so the planner
    # and floor parity name the same twelve: top {385,395,405} x slope +-30 x thickness {34,38}.
    for top in (385, 395, 405):
        for slope in (30, -30):
            for thickness in (34, 38):
                image = flat(75)
                image[BLOCK] = 245
                corners = [(0, top), (540, top + slope), (540, top + slope + thickness), (0, top + thickness)]
                wall = poly(image, corners, 10)
                yield f"nav08_top{top}_s{slope}_t{thickness}", "NAV-08", "flat75", image, wall, None, 0


def scene_frames():
    """topst-mini live/replay.py scene() JPEGs, as replay sends them (default quality); frame 3 is scene(2, dark_box)."""
    box = replay.YOLO_BOX
    yield "replay_frame3", "frame3", bytes(replay.scene(2, dark_box=box)), list(box)
    for name, kwargs in (
        ("replay_count1", dict(count=1, dark_box=box)),
        ("replay_count3", dict(count=3, dark_box=box)),
        ("replay_roof", dict(count=2, roof=True, dark_box=box)),
        ("replay_wall", dict(count=2, wall=True, dark_box=box)),
    ):
        yield name, "replay", bytes(replay.scene(**kwargs)), list(box)


def regions(jpeg):
    image = cv.imdecode(np.frombuffer(jpeg, np.uint8), DECODE_FLAGS)
    assert image is not None and image.shape == (480, 640, 3)
    return floor.observe(image)


def encode(image, quality=QUALITY):
    ok, buf = cv.imencode(".jpg", image, [cv.IMWRITE_JPEG_QUALITY, quality])
    assert ok
    return buf.tobytes()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.jpg"):
        old.unlink()
    floors = {}
    for name, image in FLOORS.items():
        (OUT / f"floor_{name}.jpg").write_bytes(encode(image))
        floors[name] = f"floor_{name}.jpg"
    (OUT / "floor_scene0.jpg").write_bytes(bytes(replay.scene(0)))  # the empty replay floor, default quality
    floors["scene0"] = "floor_scene0.jpg"
    rows = []
    for name, tag, floor_name, image, wall, bounds, tolerance in layouts():
        jpeg = encode(image)
        (OUT / f"{name}.jpg").write_bytes(jpeg)
        rows.append(dict(name=name, tag=tag, floor=floor_name, jpeg=f"{name}.jpg", frame_regions=regions(jpeg),
                         wall=wall, wall_bounds=bounds, tolerance=tolerance, dark_box=None))
    for name, tag, jpeg, box in scene_frames():
        (OUT / f"{name}.jpg").write_bytes(jpeg)
        rows.append(dict(name=name, tag=tag, floor="scene0", jpeg=f"{name}.jpg", frame_regions=regions(jpeg),
                         wall=None, wall_bounds=None, tolerance=0, dark_box=box))
    expected = dict(source="topst-mini grid-navigation/live/floor.py observe()", opencv=cv.__version__,
                    numpy=np.__version__, decode_flags=DECODE_FLAGS, quality=QUALITY, floors=floors, layouts=rows)
    (OUT / "expected.json").write_text(json.dumps(expected, indent=1) + "\n")
    print(f"{len(rows)} layouts, {len(floors)} floors -> {OUT}")


if __name__ == "__main__":
    main()
