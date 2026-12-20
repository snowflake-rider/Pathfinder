# OWNER: P2
"""Planner properties (design doc: Verification › Property tests, Planner and Drawing rows; Pi160 › Core › Route points)."""

from hypothesis import given
from hypothesis import strategies as st

from topst_nav.core.grid import GOAL_POINT, START_POINT, to_points
from topst_nav.core.plan import NoRoute, Observation, Route, _point, _strip, observe, plan
from topst_nav.core.replies import AigReply, Box, D3Reply, Pair, Rect

START_V = _point(0.5, 12.5)[1]  # pixel row of START's centre
GOAL_V = _point(8.5, 2.5)[1]


@st.composite
def rects(draw, max_w=160, max_h=120):
    x1 = draw(st.integers(0, 639))
    y1 = draw(st.integers(0, 479))
    return Rect(x1, y1, min(639, x1 + draw(st.integers(0, max_w))), min(479, y1 + draw(st.integers(0, max_h))))


@st.composite
def boxes(draw):
    x1 = draw(st.integers(0, 638))
    y1 = draw(st.integers(0, 478))
    return Box(x1, y1, draw(st.integers(x1 + 1, 639)), draw(st.integers(y1 + 1, 479)))


layouts = st.lists(rects(), max_size=6).map(tuple)


def _hull(points):
    """Monotone-chain convex hull, counter-clockwise, floats kept exact."""
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def half(seq):
        out = []
        for p in seq:
            while len(out) >= 2 and (
                (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])
            ) <= 0:
                out.pop()
            out.append(p)
        return out

    lower, upper = half(pts), half(reversed(pts))
    return lower[:-1] + upper[:-1]


def _overlaps(poly, r: Rect, eps=1e-6) -> bool:
    """Separating axes for a convex polygon and an inclusive rectangle; touching within eps is not overlap."""
    corners = [(r.x1, r.y1), (r.x2, r.y1), (r.x2, r.y2), (r.x1, r.y2)]
    axes = [(1.0, 0.0), (0.0, 1.0)]
    axes += [(b[1] - a[1], a[0] - b[0]) for a, b in zip(poly, poly[1:] + poly[:1])]
    for ax, ay in axes:
        p = [ax * x + ay * y for x, y in poly]
        q = [ax * x + ay * y for x, y in corners]
        scale = max(1.0, abs(ax) + abs(ay))
        if max(p) < min(q) + eps * scale or max(q) < min(p) + eps * scale:
            return False
    return True


def _swept(a, b):
    """The area the chassis strip covers moving from cell a to cell b: the hull of both end strips."""
    ends = []
    for x, y in (a, b):
        left, right, top, bottom = _strip(x, y)
        ends += [(left, top), (right, top), (right, bottom), (left, bottom)]
    return _hull(ends)


def _segment_hits(p, q, r: Rect) -> bool:
    """Liang-Barsky: does the segment p->q touch the inclusive rectangle r?"""
    lo, hi = 0.0, 1.0
    for d, start, low, high in ((q[0] - p[0], p[0], r.x1, r.x2), (q[1] - p[1], p[1], r.y1, r.y2)):
        if d == 0:
            if not low <= start <= high:
                return False
            continue
        t1, t2 = (low - start) / d, (high - start) / d
        lo, hi = max(lo, min(t1, t2)), min(hi, max(t1, t2))
    return lo <= hi


@given(layouts)
def test_a_route_never_meets_an_obstacle(obstacles):
    route = plan(Observation(obstacles))
    if isinstance(route, NoRoute):
        return
    for a, b in zip(route.cells, route.cells[1:]):
        hull = _swept(a, b)
        for r in obstacles:
            assert not _overlaps(hull, r), (a, b, r)
            assert not _segment_hits(_point(*a), _point(*b), r), (a, b, r)


@given(layouts)
def test_every_route_runs_start_to_goal_on_half_cells(obstacles):
    route = plan(Observation(obstacles))
    if isinstance(route, NoRoute):
        return
    points = to_points(route)
    assert points[0] == START_POINT and points[-1] == GOAL_POINT
    assert all((2 * p.x).is_integer() and 0 <= p.x <= GOAL_POINT.x for p in points)
    assert all(a.y <= b.y for a, b in zip(points, points[1:])), "the route never steps back toward START"


def test_open_floor_has_a_route():
    route = plan(Observation(()))
    assert isinstance(route, Route)
    assert to_points(route)[0] == START_POINT and to_points(route)[-1] == GOAL_POINT


@given(layouts, st.integers(int(GOAL_V) + 1, int(START_V) - 1), st.integers(0, 20))
def test_a_band_across_the_grid_always_blocks(obstacles, top, height):
    wall = Rect(0, top, 639, min(479, top + height))
    assert plan(Observation(obstacles + (wall,))) == NoRoute()


@given(layouts, rects())
def test_an_added_obstacle_never_opens_a_route(obstacles, extra):
    if plan(Observation(obstacles)) == NoRoute():
        assert plan(Observation(obstacles + (extra,))) == NoRoute()


@given(layouts)
def test_plan_is_a_function_of_its_obstacles(obstacles):
    assert plan(Observation(obstacles)) == plan(Observation(tuple(obstacles)))


@given(
    st.lists(rects(), min_size=1, max_size=8).map(tuple),
    st.lists(rects(), max_size=8).map(tuple),
    st.lists(boxes(), max_size=6).map(tuple),
)
def test_obstacles_are_every_d3_region_whatever_aig_reports(golden_frame, frame_regions, reference_regions, people):
    key = golden_frame.key
    pair = Pair(golden_frame, AigReply(key, people), D3Reply(key, frame_regions, reference_regions))
    assert observe(pair).obstacles == frame_regions + reference_regions
    no_people = Pair(golden_frame, AigReply(key, ()), D3Reply(key, frame_regions, reference_regions))
    assert observe(pair) == observe(no_people)


def test_observe_keeps_reference_only_regions_as_obstacles(golden_frame):
    key = golden_frame.key
    frame_regions, reference = (Rect(0, 0, 5, 5),), (Rect(100, 300, 160, 340), Rect(10, 10, 20, 20))
    pair = Pair(golden_frame, AigReply(key, ()), D3Reply(key, frame_regions, reference))
    assert set(reference) <= set(observe(pair).obstacles)
