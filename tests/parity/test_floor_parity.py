"""Floor detection against topst-mini (design doc: Verification › Floor detection, Parity).

Expected frame regions come from topst-mini's own observe() (tests/parity/gen_floor_expected.py). The reference R for
each layout is calibrated from the empty floor that layout was drawn on.
"""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from topst_nav.core import floor
from topst_nav.core import protocol as P
from topst_nav.core.replies import Rect

HERE = Path(__file__).resolve().parent / "fixtures" / "floor"
EXPECTED = json.loads((HERE / "expected.json").read_text())
LAYOUTS = {row["name"]: row for row in EXPECTED["layouts"]}
GRID_ROWS = slice(72, 420)  # GOAL tape row 72 to START tape row 419 (topst-mini planning/crossing.py:24-25)


def decode(name: str) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer((HERE / name).read_bytes(), np.uint8), P.DECODE_FLAGS)
    assert image is not None and image.shape == (P.FRAME_HEIGHT, P.FRAME_WIDTH, 3)
    return image


def reference(floor_name: str) -> floor.FloorReference:
    ref = floor.calibrate((decode(EXPECTED["floors"][floor_name]),) * floor.CALIBRATION_FRAMES)
    assert isinstance(ref, floor.FloorReference), ref
    return ref


def observe(name: str) -> floor.FloorResult:
    row = LAYOUTS[name]
    return floor.observe_floor(decode(row["jpeg"]), reference(row["floor"]))


def as_lists(rects: tuple[Rect, ...]) -> list[list[int]]:
    return [[r.x1, r.y1, r.x2, r.y2] for r in rects]


def uncovered(mask: np.ndarray, result: floor.FloorResult) -> int:
    """Mask pixels inside the grid rows that no region of either list covers."""
    covered = np.zeros_like(mask, bool)
    for r in result.frame_regions + result.reference_regions:
        covered[r.y1 : r.y2 + 1, r.x1 : r.x2 + 1] = True
    return int(np.count_nonzero(mask[GRID_ROWS] & ~covered[GRID_ROWS]))


def wall_mask(corners: list[list[int]]) -> np.ndarray:
    """The wall's pixels less a one-pixel rim, which JPEG blurs into the floor."""
    mask = np.zeros((P.FRAME_HEIGHT, P.FRAME_WIDTH), np.uint8)
    cv2.fillConvexPoly(mask, np.int32(corners), 1)
    return cv2.erode(mask, np.ones((3, 3), np.uint8)).astype(bool)


def test_fixture_matches_this_decoder():
    assert EXPECTED["decode_flags"] == P.DECODE_FLAGS
    assert EXPECTED["opencv"] == cv2.__version__, "regenerate with gen_floor_expected.py after an OpenCV change"
    assert len([r for r in LAYOUTS.values() if r["tag"] == "NAV-08"]) == 12


@pytest.mark.parametrize("name", sorted(LAYOUTS))
def test_frame_regions_equal_topst_mini(name):
    assert as_lists(observe(name).frame_regions) == LAYOUTS[name]["frame_regions"]


@pytest.mark.parametrize("name", sorted(n for n, r in LAYOUTS.items() if r["tag"] in ("NAV-01", "NAV-04", "NAV-05")))
def test_frame_detector_keeps_nav01_04_05_walls(name):
    row = LAYOUTS[name]
    frame = as_lists(observe(name).frame_regions)
    assert any(np.allclose(box, row["wall_bounds"], rtol=0, atol=row["tolerance"]) for box in frame), frame


@pytest.mark.parametrize("name", sorted(n for n, r in LAYOUTS.items() if r["tag"] in ("NAV-07", "NAV-08")))
def test_thin_tilted_walls_are_covered_so_no_route_crosses(name):
    """NAV-07 and NAV-08: every wall pixel in the grid lies inside a reported region, so no route can cross it."""
    result = observe(name)
    assert uncovered(wall_mask(LAYOUTS[name]["wall"]), result) == 0, result


# NAV-08 is open in topst-mini: its frame detector leaves these walls partly or wholly unreported inside the grid.
# P2's planner parity names five of them as routes across (NAV08_D3_MISSES); top385_s30_t34 keeps a 47 px stub the
# planner happens to route around. The reference covers all twelve.
NAV08_FRAME_MISSES = {
    "nav08_top385_s30_t34",
    "nav08_top395_s30_t34",
    "nav08_top395_s30_t38",
    "nav08_top405_s30_t34",
    "nav08_top405_s30_t38",
    "nav08_top405_s-30_t34",
}


def test_nav08_walls_the_frame_detector_misses_come_from_the_reference():
    missed = set()
    for name, row in LAYOUTS.items():
        if row["tag"] == "NAV-08":
            mask, result = wall_mask(row["wall"]), observe(name)
            if uncovered(mask, floor.FloorResult(result.frame_regions, ())):
                missed.add(name)
            assert uncovered(mask, result) == 0, name
    assert missed == NAV08_FRAME_MISSES


@pytest.mark.parametrize("name", sorted(n for n, r in LAYOUTS.items() if r["dark_box"]))
def test_replay_dark_box_is_kept_by_the_reference(name):
    """Frame 3's dark 36x44 box: the frame detector's size limits drop it, the reference keeps it."""
    x1, y1, x2, y2 = box = LAYOUTS[name]["dark_box"]
    assert (x2 - x1 + 1, y2 - y1 + 1) == (36, 44)
    result = observe(name)
    assert not any(np.allclose(r, box, atol=2) for r in as_lists(result.frame_regions))
    assert any(np.allclose(r, box, rtol=0, atol=1) for r in as_lists(result.reference_regions)), result
    mask = np.zeros((P.FRAME_HEIGHT, P.FRAME_WIDTH), bool)
    mask[y1 : y2 + 1, x1 : x2 + 1] = True
    assert uncovered(mask, result) == 0


@pytest.mark.parametrize("floor_name", sorted(EXPECTED["floors"]))
def test_empty_floor_against_its_own_reference_has_no_regions(floor_name):
    result = floor.observe_floor(decode(EXPECTED["floors"][floor_name]), reference(floor_name))
    assert result == floor.FloorResult((), ())
