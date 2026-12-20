"""io/nats: GridState from ViewState, length-prefixed stdin frames, LIVE only and only for a new seq."""

import re
import struct
from dataclasses import replace
from pathlib import Path

import pytest

from tests.io.helpers import SESSION, FakeState, view_of
from topst_nav.core.grid import GridPoint
from topst_nav.core.state import Capture, PersonState, RouteStatus
from topst_nav.io import nats as N
from topst_nav.proto import crosswalk_pb2 as pb
from topst_nav.replay.nats import RecordingPublisher

HEADER = Path(N.__file__).resolve().parents[3] / "nats/include/topst_nats.h"


def defines() -> dict:
    out = {}
    for m in re.finditer(r'#define (TOPST_\w+) +("[^"]*"|-?\d+)', HEADER.read_text()):
        name, raw = m.groups()
        out[name] = raw[1:-1] if raw.startswith('"') else int(raw)
    return out


def test_constants_match_topst_nats_h():
    d = defines()
    assert N.LEN_BYTES == d["TOPST_NATS_LEN_BYTES"] == struct.calcsize("!I")
    assert N.MAX_FRAME == d["TOPST_NATS_MAX_FRAME"]
    assert N.PUB_BIN == d["TOPST_PUB_BIN"]
    assert N.ENV_URL == d["TOPST_NATS_ENV_URL"]
    assert N.ENV_NODE_ID == d["TOPST_NATS_ENV_NODE_ID"]
    assert N.BEV_NODE_ID == d["TOPST_NATS_BEV_NODE_ID"]
    assert N.PUB_EXIT_OK == d["TOPST_PUB_EXIT_OK"]


def live_view(seq, **kw):
    v = view_of(FakeState(SESSION, live=True, drawn=seq))
    return replace(v, **kw) if kw else v


def test_grid_state_mapping():
    v = live_view(
        42,
        route_visible=True,
        route_status=RouteStatus.READY,
        reason=None,
        person=PersonState.NONE,
        obstacle_count=3,
        route_points=(GridPoint(0.0, 0.0), GridPoint(0.5, 4.0), GridPoint(8.0, 10.0)),
    )
    g = N.grid_state(v, 1_797_000_000_123)
    assert g.event_id == N.event_id("bev-01", SESSION, 42)
    assert (g.session_id, g.frame_seq, g.captured_at_ms) == (SESSION, 42, 1_797_000_000_123)
    assert (g.person, g.route, g.obstacle_count) == (pb.PERSON_NONE, pb.ROUTE_READY, 3)
    assert [(p.x, p.y) for p in g.route_points] == [(0.0, 0.0), (0.5, 4.0), (8.0, 10.0)]


def test_obstacle_count_absent_when_unknown():
    g = N.grid_state(live_view(1, obstacle_count=None), 0)
    assert not g.HasField("obstacle_count")
    g0 = N.grid_state(live_view(1, obstacle_count=0), 0)
    assert g0.HasField("obstacle_count") and g0.obstacle_count == 0


def test_frame_is_length_prefixed():
    data = N.frame(b"abc")
    assert data == b"\x00\x00\x00\x03abc"
    with pytest.raises(ValueError):
        N.frame(b"")
    with pytest.raises(ValueError):
        N.frame(b"x" * (N.MAX_FRAME + 1))


def test_feed_writes_live_only_and_only_for_a_new_seq():
    pub = RecordingPublisher()
    views = iter(
        [
            None,
            view_of(FakeState(SESSION)),  # STARTING
            live_view(None),  # LIVE, nothing drawn yet
            live_view(3),
            live_view(3),  # same seq: not again
            live_view(5),
            replace(live_view(6), capture=Capture.STARTING, route_status=RouteStatus.UNKNOWN),
        ]
    )
    feed = N.NatsFeed(pub, lambda: next(views), wall_ms=lambda: 77)
    written = [feed.read_once() for _ in range(7)]
    assert [w is not None for w in written] == [False, False, False, True, False, True, False]
    sent = [pb.GridState.FromString(f) for f in pub.frames]
    assert [(g.frame_seq, g.captured_at_ms) for g in sent] == [(3, 77), (5, 77)]
    assert len({g.event_id for g in sent}) == 2


def test_child_publisher_env_and_binary():
    child = N.ChildPublisher("nats://bev:pw@127.0.0.1:4222")
    assert child.binary == N.REPO / "nats/publisher/topst-publisher"
    assert child.node_id == "bev-01"


def test_real_publisher_exiting_with_stdin_open_reports_its_status():
    # The C child (P5) cannot reach NATS on a closed port and exits 69 on its own: the worker's crash path.
    import asyncio

    if not (N.REPO / N.PUB_BIN).exists():
        pytest.skip("nats/publisher/topst-publisher is not built (make -C nats all)")

    async def scenario():
        statuses = []
        child = N.ChildPublisher("nats://127.0.0.1:1")
        await child.start(statuses.append)
        for _ in range(100):
            if statuses:
                break
            await asyncio.sleep(0.05)
        child.kill()
        return statuses

    assert asyncio.run(scenario()) == [defines()["TOPST_PUB_EXIT_NATS"]]


RUN = ["run", "--port", "0", "--aig-addr", "192.168.0.11", "--d3-addr", "192.168.0.12"]


def live_io(monkeypatch, argv):
    """cli.main(argv) up to the runtime; returns the Io it would run."""
    from topst_nav import cli
    from topst_nav.io import runtime

    got = []
    monkeypatch.setattr(runtime, "run", lambda io: got.append(io) or 0)
    assert cli.main(argv) == 0
    got[0].http.close()
    return got[0]


def test_run_takes_the_nats_url_from_the_environment_so_argv_carries_none(monkeypatch):
    url = "nats://bev:secret@127.0.0.1:4222"
    monkeypatch.setenv(N.ENV_URL, url)
    io = live_io(monkeypatch, RUN)
    assert isinstance(io.publisher, N.ChildPublisher) and io.publisher.url == url


def test_run_without_a_url_starts_no_publisher_and_the_flag_still_wins(monkeypatch):
    monkeypatch.delenv(N.ENV_URL, raising=False)
    assert live_io(monkeypatch, RUN).publisher is None
    monkeypatch.setenv(N.ENV_URL, "nats://env@127.0.0.1:4222")
    io = live_io(monkeypatch, RUN + ["--nats", "nats://flag@127.0.0.1:4222"])
    assert io.publisher.url == "nats://flag@127.0.0.1:4222"


def test_the_publisher_child_gets_the_url_only_through_its_environment(tmp_path):
    import asyncio

    seen = tmp_path / "seen"
    stub = tmp_path / "publisher"
    stub.write_text(f'#!/bin/sh\nprintf "%s\\n" "$#" "${N.ENV_URL}" > "{seen}"\n')
    stub.chmod(0o755)
    url = "nats://bev:secret@127.0.0.1:4222"

    async def scenario():
        statuses = []
        child = N.ChildPublisher(url, binary=stub)
        await child.start(statuses.append)
        await child.close()

    asyncio.run(scenario())
    argc, env_url = seen.read_text().splitlines()
    assert argc == "0" and env_url == url
