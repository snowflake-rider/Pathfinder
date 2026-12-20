"""Floor detection properties (design doc: Verification › Property tests, Floor detection; Floor detection › The rule)."""

import cv2
import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from topst_nav.core import floor
from topst_nav.core import protocol as P
from topst_nav.core.floor import FloorReference, FloorResult

H, W = P.FRAME_HEIGHT, P.FRAME_WIDTH
GRID_ROWS = slice(72, 420)  # GOAL tape row 72 to START tape row 419


def flat(level: int) -> np.ndarray:
    return np.full((H, W, 3), level, np.uint8)


def ref_of(image: np.ndarray, threshold: int = floor.T) -> FloorReference:
    return FloorReference(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), threshold)


def uncovered(mask: np.ndarray, result: FloorResult, rows=slice(None)) -> int:
    covered = np.zeros_like(mask, bool)
    for r in result.frame_regions + result.reference_regions:
        covered[r.y1 : r.y2 + 1, r.x1 : r.x2 + 1] = True
    return int(np.count_nonzero(mask[rows] & ~covered[rows]))


def jpeg_round_trip(image: np.ndarray, quality: int = 98) -> np.ndarray:
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    assert ok
    return cv2.imdecode(buf, P.DECODE_FLAGS)


floors = st.integers(30, 225)
rects = st.tuples(st.integers(0, W - 1), st.integers(0, H - 1), st.integers(1, 200), st.integers(1, 200))


def contrast(level: int):
    """A shade more than T off the floor level."""
    return st.one_of(st.integers(0, max(0, level - floor.T - 1)), st.integers(min(255, level + floor.T + 1), 255)).filter(
        lambda s: abs(s - level) > floor.T
    )


@st.composite
def scenes(draw):
    level = draw(floors)
    image = flat(level)
    for x, y, w, h in draw(st.lists(rects, max_size=4)):
        image[y : y + h, x : x + w] = draw(st.integers(0, 255))
    return image


@settings(max_examples=40)
@given(scenes(), st.integers(0, 255), st.integers(0, 255), st.integers(0, 60))
def test_the_reference_never_changes_the_frame_regions(image, a, b, threshold):
    """The reference can only add obstacles: the frame list is the same whatever R is, or none."""
    left = floor.observe_floor(image, FloorReference(np.full((H, W), a, np.uint8), threshold))
    right = floor.observe_floor(image, FloorReference(np.full((H, W), b, np.uint8)))
    assert left.frame_regions == right.frame_regions == floor._frame_regions(image)


@settings(max_examples=60)
@given(
    floors.flatmap(lambda level: st.tuples(st.just(level), contrast(level))),
    st.integers(0, W - 6),
    st.integers(0, H - 34),
    st.integers(6, 400),
    st.integers(34, 300),
)
def test_every_generated_wall_is_covered(levels, x, y, w, h):
    """A wall at least VERTICAL_SPAN + 1 rows tall and REF_MIN_AREA in area, more than T off R, is always reported."""
    level, shade = levels
    w, h = min(w, W - x), min(h, H - y)
    if w * h < floor.REF_MIN_AREA:
        w = min(W - x, -(-floor.REF_MIN_AREA // h))
    image = flat(level)
    image[y : y + h, x : x + w] = shade
    mask = np.zeros((H, W), bool)
    mask[y : y + h, x : x + w] = True
    assert uncovered(mask, floor.observe_floor(image, ref_of(flat(level)))) == 0


@settings(max_examples=60)
@given(
    floors.flatmap(lambda level: st.tuples(st.just(level), contrast(level))),
    st.integers(0, H - 40),
    st.integers(-120, 120),
    st.integers(34, 44),
)
def test_tilted_walls_34_to_44_rows_thick_are_covered(levels, top, tilt, thickness):
    level, shade = levels
    left, right = top, int(np.clip(top + tilt, 0, H - thickness - 1))
    corners = np.int32([(0, left), (W - 1, right), (W - 1, right + thickness), (0, left + thickness)])
    image = flat(level)
    cv2.fillConvexPoly(image, corners, (shade,) * 3)
    mask = np.zeros((H, W), np.uint8)
    cv2.fillConvexPoly(mask, corners, 1)
    assert uncovered(mask.astype(bool), floor.observe_floor(image, ref_of(flat(level)))) == 0


@settings(max_examples=60)
@given(
    floors.flatmap(lambda level: st.tuples(st.just(level), contrast(level))),
    st.integers(0, H - 40),
    st.integers(-200, 200),
    st.integers(0, floor.VERTICAL_SPAN - 2),
)
def test_thin_tilted_shadows_never_become_reference_regions(levels, top, tilt, thickness):
    """Fewer than VERTICAL_SPAN rows in every column: the opening drops it however far it is off R."""
    level, shade = levels
    left, right = top, int(np.clip(top + tilt, 0, H - thickness - 1))
    image = flat(level)
    corners = np.int32([(0, left), (W - 1, right), (W - 1, right + thickness), (0, left + thickness)])
    cv2.fillConvexPoly(image, corners, (shade,) * 3)
    assert floor.observe_floor(image, ref_of(flat(level))).reference_regions == ()


def test_nav07_sweep_of_72_tilted_walls_is_covered():
    """topst-mini test_tilted_dark_walls_34_to_44_px_thick_block_lock, through JPEG as the board gets it."""
    ref = ref_of(jpeg_round_trip(flat(75)))
    for tilt in range(20, 71, 10):
        for thickness in range(34, 45, 2):
            for left, right in ((200, 200 + tilt), (200 + tilt, 200)):
                image = flat(75)
                image[116:164, 154:213] = 245
                corners = np.int32([(0, left), (540, right), (540, right + thickness), (0, left + thickness)])
                cv2.fillConvexPoly(image, corners, (10,) * 3)
                mask = np.zeros((H, W), np.uint8)
                cv2.fillConvexPoly(mask, corners, 1)
                mask = cv2.erode(mask, np.ones((3, 3), np.uint8)).astype(bool)  # JPEG blurs the one-pixel rim
                result = floor.observe_floor(jpeg_round_trip(image), ref)
                assert uncovered(mask, result, GRID_ROWS) == 0, (tilt, thickness, left, right, result)


def test_remove_tape_runs_on_the_frame_mask_only():
    """topst-mini test_tape_does_not_merge_with_rover: the frame detector drops the tape; R, taken without it, keeps it."""
    image = flat(75)
    tape = np.int32([[54, 378], [38, 419], [84, 419]])
    cv2.polylines(image, [tape], False, (245, 245, 245), 11)
    result = floor.observe_floor(image, ref_of(flat(75)))
    assert result.frame_regions == ()
    assert result.reference_regions, "the reference has no tape step, so the tape arm is an obstacle to it"
    with_tape = floor.observe_floor(image, ref_of(image))
    assert with_tape == FloorResult((), ())


def test_observe_floor_refuses_a_frame_of_the_wrong_shape():
    import pytest

    with pytest.raises(ValueError):
        floor.observe_floor(np.zeros((H, W), np.uint8), ref_of(flat(75)))
