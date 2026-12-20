"""deploy/ as text (docs/pi160-service.md), requirements*.txt against uv.lock, the CLI, and the replay scenario scripts."""

import json
import os
import re
import shutil
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

from topst_nav import cli
from topst_nav.core.budgets import DEFAULT_BUDGETS
from topst_nav.core.protocol import AIG_REPLY_KEYS, D3_REPLY_KEYS, FLOOR_REFERENCE_PATH, PERSON_CLASS, REPLAY_HTTP_PORT
from topst_nav.io.nats import ENV_URL
from topst_nav.io.runtime import DRAIN_BOUND_S
from topst_nav.replay import boards as RB
from topst_nav.replay.camera import CAPTURE_END_FRAMES, FakeCamera
from topst_nav.replay.scenarios import Scenario

REPO = Path(__file__).resolve().parents[2]
UNIT = REPO / "deploy/topst-nav.service"
BEV_CAM_RULES = REPO / "deploy/99-bev-cam.rules"


def settings() -> dict[str, str]:
    out = {}
    for line in UNIT.read_text().splitlines():
        if line and not line.startswith(("#", "[")):
            key, _, value = line.partition("=")
            out[key] = value
    return out


def test_unit_settings():
    s = settings()
    assert s["Type"] == "notify"
    assert s["Restart"] == "always"
    assert s["RestartSec"] == "3"
    assert s["StartLimitIntervalSec"] == "0"
    assert s["WatchdogSec"] == "10"
    # SIGTERM reaches the worker alone; it drains its children and exits 143 before the group gets SIGKILL.
    assert s["KillMode"] == "mixed"
    assert s["TimeoutStopSec"] == "15"
    assert DRAIN_BOUND_S < float(s["WatchdogSec"]) and DRAIN_BOUND_S < float(s["TimeoutStopSec"])
    assert s["SuccessExitStatus"] == "143"  # SIGTERM from systemctl stop is a clean stop
    assert re.fullmatch(r"\S+/\.venv/bin/python -I -m topst_nav run \$TOPST_NAV_ARGS", s["ExecStart"])


def test_unit_runs_as_topst_with_its_state_directory():
    s = settings()
    assert (s["User"], s["Group"], s["SupplementaryGroups"]) == ("topst", "topst", "video")
    assert f"/var/lib/{s['StateDirectory']}/" in FLOOR_REFERENCE_PATH
    assert (s["NoNewPrivileges"], s["UMask"]) == ("yes", "0077")


def test_nats_url_comes_from_the_environment_not_the_arguments():
    text = UNIT.read_text()
    assert "--nats" not in text and f"{ENV_URL}=nats://" in text


def test_unit_names_no_camera_device():
    assert "/dev/video" not in UNIT.read_text()


def test_bev_cam_rule_links_one_camera_by_its_ids():
    rules = [line for line in BEV_CAM_RULES.read_text().splitlines() if line and not line.startswith("#")]
    assert len(rules) == 1
    keys = dict(re.findall(r'(\S+?)[=+!]=?"([^"]*)"', rules[0]))
    assert keys["SUBSYSTEM"] == "video4linux" and keys["ATTR{index}"] == "0"
    assert keys["SYMLINK"] == "bev-cam"
    for key in ("ATTRS{idVendor}", "ATTRS{idProduct}", "ATTRS{serial}"):  # filled in at install, never a glob
        assert keys[key] and not set(keys[key]) & set("*?[|")


UV = os.environ.get("UV") or shutil.which("uv")


@pytest.mark.skipif(UV is None, reason="no uv binary")
@pytest.mark.parametrize("name", ["requirements.txt", "requirements-dev.txt"])
def test_requirements_are_uv_export_of_the_lock(name):
    """Each file names its own command in its header; rerunning it on uv.lock gives the file back."""
    text = (REPO / name).read_text()
    command = text.splitlines()[1].removeprefix("#    ").split()
    assert command[:3] == ["uv", "export", "--frozen"] and "-o" not in command and "--output-file" not in command
    out = subprocess.run([UV, *command[1:]], cwd=REPO, capture_output=True, text=True, check=True)
    assert out.stdout == text


def test_replay_defaults_and_scenarios():
    args = cli._parser().parse_args(["replay"])
    assert (args.port, args.scenario, args.nats, args.video) == (REPLAY_HTTP_PORT, "clear", None, None)
    assert args.broadcast == "bev-01"
    for s in Scenario:
        assert cli._parser().parse_args(["replay", "--scenario", s.value]).scenario == s.value
    with pytest.raises(SystemExit):
        cli._parser().parse_args(["replay", "--scenario", "nope"])


def test_run_needs_both_board_addresses():
    with pytest.raises(SystemExit):
        cli._parser().parse_args(["run", "--aig-addr", "10.0.0.2"])
    args = cli._parser().parse_args(["run", "--aig-addr", "10.0.0.2", "--d3-addr", "10.0.0.3"])
    assert args.port == 8765 and args.nats is None and args.video is None


def test_module_help_runs_under_isolated_python():
    out = subprocess.run([sys.executable, "-I", "-m", "topst_nav", "--help"], capture_output=True, text=True)
    assert out.returncode == 0 and "replay" in out.stdout and "calibrate" in out.stdout


# ---- replay scripts: every scenario answers through the wire formats


def lines(scenario: Scenario, n: int):
    jpeg = FakeCamera(scenario).jpeg
    return {r.board: r for r in RB.script(scenario, n, seq=100 + n, crc=zlib.crc32(jpeg))}, zlib.crc32(jpeg)


@pytest.mark.parametrize("scenario", list(Scenario))
def test_every_reply_line_keeps_the_wire_shape(scenario):
    for n in range(RB.CYCLE * 2):
        replies, _ = lines(scenario, n)
        for board, reply in replies.items():
            obj = json.loads(reply.line)
            assert reply.line.endswith(b"\n") and obj["seq"] == 100 + n
            assert tuple(obj) == (AIG_REPLY_KEYS if board == "aig" else D3_REPLY_KEYS)
            if board == "aig":
                assert all(box[0] == PERSON_CLASS and len(box) == 6 for box in obj["boxes"])


def faulted(n: int) -> bool:
    return n % RB.CYCLE in RB.FAULT_WINDOW


def test_clear_shows_a_layout_every_frame():
    for n in range(RB.CYCLE):
        replies, crc = lines(Scenario.CLEAR, n)
        d3, aig = json.loads(replies["d3"].line), json.loads(replies["aig"].line)
        assert d3["frame_regions"] and d3["reject"] is None and d3["crc"] == aig["crc"] == crc
        assert aig["boxes"] == []
        assert max(r.delay_s for r in replies.values()) * 1000 < DEFAULT_BUDGETS.board_reply_ms


def test_fault_scenarios_fault_only_in_their_window():
    for n in range(RB.CYCLE):
        person, _ = lines(Scenario.PERSON, n)
        assert bool(json.loads(person["aig"].line)["boxes"]) is faulted(n)
        crc_bad, crc = lines(Scenario.CRC_BAD, n)
        assert (json.loads(crc_bad["aig"].line)["crc"] != crc) is faulted(n)
        empty, _ = lines(Scenario.EMPTY, n)
        assert (json.loads(empty["d3"].line)["frame_regions"] == []) is faulted(n)
        late, _ = lines(Scenario.BOARD_TIMEOUT, n)
        assert (late["d3"].delay_s * 1000 > DEFAULT_BUDGETS.board_reply_ms) is faulted(n)


def test_wall_no_reference_and_stall():
    wall = json.loads(lines(Scenario.WALL, 0)[0]["d3"].line)
    assert list(RB.WALL_REGION) in wall["frame_regions"]
    noref = json.loads(lines(Scenario.NO_REFERENCE, 0)[0]["d3"].line)
    assert noref["reject"] == "NO_REFERENCE" and noref["frame_regions"] == noref["reference_regions"] == []
    assert set(lines(Scenario.STALL, RB.STALL_AFTER - 1)[0]) == {"aig", "d3"}
    assert set(lines(Scenario.STALL, RB.STALL_AFTER)[0]) == {"aig"}


def test_capture_end_camera_stops():
    import asyncio

    async def count():
        cam = FakeCamera(Scenario.CAPTURE_END, period_s=0)
        return len([j async for j in cam.jpegs()])

    assert asyncio.run(count()) == CAPTURE_END_FRAMES
