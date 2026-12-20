# OWNER: P2
"""draw() (design doc: Pi160 › Worker › Rendering; Verification › Property tests, Drawing rows)."""

import zlib

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import SESSION
from topst_nav.core.frame import FRAME_SHAPE, Frame
from topst_nav.core.ids import FrameKey
from topst_nav.core.plan import Observation, RenderedFrame, Route, _point, draw, plan
from topst_nav.core.replies import Box, Rect

PERSON = (55, 55, 255)  # BGR: the person outline
OBSTACLE = (228, 140, 255)  # BGR: the obstacle outline
ROUTE = (60, 220, 60)  # BGR: the route line
OPEN_ROUTE = plan(Observation(()))


def frame(seq=7, shade=75) -> Frame:
    pixels = np.full(FRAME_SHAPE, shade, np.uint8)
    pixels.setflags(write=False)
    return Frame(key=FrameKey(SESSION, seq), captured_ns=0, jpeg=b"jpeg", crc32=zlib.crc32(b"jpeg"), pixels=pixels)


@st.composite
def boxes(draw):
    x1 = draw(st.integers(0, 638))
    y1 = draw(st.integers(0, 478))
    return Box(x1, y1, draw(st.integers(x1 + 1, 639)), draw(st.integers(y1 + 1, 479)))


@st.composite
def rects(draw):
    x1 = draw(st.integers(0, 639))
    y1 = draw(st.integers(0, 479))
    return Rect(x1, y1, draw(st.integers(x1, 639)), draw(st.integers(y1, 479)))


def outline(b):
    xs = range(b.x1, b.x2 + 1)
    ys = range(b.y1, b.y2 + 1)
    return [(b.y1, x) for x in xs] + [(b.y2, x) for x in xs] + [(y, b.x1) for y in ys] + [(y, b.x2) for y in ys]


@given(
    st.lists(boxes(), max_size=6).map(tuple),
    st.lists(rects(), max_size=8).map(tuple),
    st.booleans(),
    st.integers(0, 2**32 - 1),
)
def test_every_person_box_is_drawn_whole(people, obstacles, with_route, seq):
    out = draw(frame(seq), obstacles, people, OPEN_ROUTE if with_route else None).pixels
    for b in people:
        for y, x in outline(b):
            assert tuple(out[y, x]) == PERSON, (b, x, y)


@given(st.lists(boxes(), max_size=4).map(tuple), st.lists(rects(), max_size=4).map(tuple), st.booleans())
def test_draw_returns_a_new_frame_and_leaves_the_input_alone(people, obstacles, with_route):
    f = frame()
    before = f.pixels.copy()
    rendered = draw(f, obstacles, people, OPEN_ROUTE if with_route else None)
    assert isinstance(rendered, RenderedFrame)
    assert rendered.key == f.key
    assert rendered.pixels.shape == FRAME_SHAPE and rendered.pixels.dtype == np.uint8
    assert not np.shares_memory(rendered.pixels, f.pixels)
    assert np.array_equal(f.pixels, before)
    again = draw(f, obstacles, people, OPEN_ROUTE if with_route else None)
    assert np.array_equal(rendered.pixels, again.pixels), "draw is a function of its inputs"


def test_the_route_is_drawn_only_when_given():
    f = frame()
    with_route = draw(f, (), (), OPEN_ROUTE).pixels
    without = draw(f, (), (), None).pixels
    assert not np.array_equal(with_route, without)
    a, b = OPEN_ROUTE.cells[len(OPEN_ROUTE.cells) // 2], OPEN_ROUTE.cells[len(OPEN_ROUTE.cells) // 2 + 1]
    x, y = (round((p + q) / 2) for p, q in zip(_point(*a), _point(*b)))
    assert tuple(with_route[y, x]) == ROUTE
    assert tuple(without[y, x]) != ROUTE
    assert not (without == np.array(ROUTE, np.uint8)).all(axis=2).any(), "no route colour without the route"


def test_a_detour_is_drawn_where_it_goes():
    detour = plan(Observation((Rect(175, 220, 245, 285),)))
    assert isinstance(detour, Route) and detour != OPEN_ROUTE
    assert not np.array_equal(draw(frame(), (), (), detour).pixels, draw(frame(), (), (), OPEN_ROUTE).pixels)


def test_obstacle_outlines_are_drawn():
    r = Rect(300, 200, 360, 260)
    out = draw(frame(), (r,), (), None).pixels
    for y, x in [(230, 300), (230, 360), (260, 330)]:
        assert tuple(out[y, x]) == OBSTACLE, (x, y)
    assert tuple(draw(frame(), (), (), None).pixels[230, 300]) != OBSTACLE


def test_the_seq_is_stamped_in_the_bottom_right_corner():
    a = draw(frame(seq=7), (), (), None).pixels
    b = draw(frame(seq=123456), (), (), None).pixels
    changed = np.argwhere((a != b).any(axis=2))
    assert len(changed)
    assert changed[:, 0].min() >= 440 and changed[:, 1].min() >= 520, "only the corner stamp differs"


def test_grid_start_and_goal_are_drawn_on_any_frame():
    out = draw(frame(), (), (), None).pixels
    assert not np.array_equal(out, frame().pixels)
    for cell in ((0.5, 12.5), (8.5, 2.5)):
        x, y = (round(v) for v in _point(*cell))
        assert tuple(out[y - 14, x]) != (75, 75, 75), cell
