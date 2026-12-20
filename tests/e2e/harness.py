# OWNER: P7
"""Drive `python -m topst_nav replay` as a subprocess over loopback HTTP, the way the viewer does.

Stdlib only. Every process this module starts runs in its own process group and is killed by stop().
The worker answers GET /view (one ViewState JSON) and POST /command; the shapes are BUILD_PLAN.md › P0.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PYTHON = REPO / ".venv" / "bin" / "python"
SRC = REPO / "src" / "topst_nav"

VIEW_KEYS = (
    "session_id", "capture", "seq", "route_visible", "route_status", "reason",
    "person", "obstacle_count", "route_points", "rejects", "path", "motion_clearance",
)  # fmt: skip
REASONS = {"person", "stale", "missing_reply", "rejected", "gate_closed", "no_path", "recalibrate"}
# A hold (Core › Early person stop, Board timeout, Empty list) sets the gate count to 0, so the route returns
# only on the third clean pair after the held frame. A stale gap restarts the count at the next pair.
HOLD_REASONS = {"person", "missing_reply", "rejected", "recalibrate"}
READY_S = 20.0


def missing_pieces() -> list[str]:
    """What the e2e run needs and the tree does not have yet; [] once P1 to P4 have landed."""
    missing = []
    if not PYTHON.exists():
        missing.append(f"{PYTHON} (the uv venv)")
    if not (SRC / "__main__.py").exists():
        missing.append("P4: src/topst_nav/__main__.py (`python -m topst_nav replay`)")
    if not (SRC / "replay" / "run.py").exists():
        missing.append("P4: src/topst_nav/replay/run.py (the replay runner)")
    stubs = [p.name for p in sorted((SRC / "core").glob("*.py")) if "raise NotImplementedError" in p.read_text()]
    if stubs:
        missing.append("P1-P3: stub bodies still raise NotImplementedError in core/" + ", core/".join(stubs))
    return missing


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def check_view(v: dict) -> None:
    """Every ViewState the worker serves, whatever the scenario (Viewer › ViewState, Core › Route points)."""
    assert tuple(v) == VIEW_KEYS, f"/view keys {tuple(v)} != {VIEW_KEYS}"
    assert v["path"] == [] and v["motion_clearance"] is None, f"motion fields touched: {v}"
    sid = v["session_id"]
    assert isinstance(sid, str) and len(sid) == 32 and set(sid) <= set("0123456789abcdef"), sid
    assert v["capture"] in ("STARTING", "LIVE"), v
    assert v["route_status"] in ("UNKNOWN", "HIDDEN", "NO_PATH", "READY"), v
    assert v["person"] in ("UNKNOWN", "NONE", "SEEN"), v
    assert v["seq"] is None or (type(v["seq"]) is int and v["seq"] >= 0), v
    assert v["route_visible"] == (v["reason"] is None), f"reason must be null exactly when the route shows: {v}"
    assert v["reason"] is None or v["reason"] in REASONS, v
    assert all(type(n) is int and n >= 0 for n in v["rejects"].values()), v
    if v["route_visible"]:
        assert v["capture"] == "LIVE" and v["route_status"] == "READY", v
        assert v["person"] != "SEEN", f"route shown with a person in the frame: {v}"
        assert v["route_points"], f"a visible route has no points: {v}"
        assert v["route_points"][0] == [0.0, 0.0] and v["route_points"][-1] == [8.0, 10.0], v
    elif v["reason"] != "stale":
        # A stale view still reports the drawn frame, whose route may have been drawn (Core › Route points);
        # every other hidden view is of a frame drawn without the route.
        assert v["route_points"] == [], f"a hidden route still carries points: {v}"


def check_trace(views: list[dict]) -> None:
    """The gate over a polled trace of one session: three fresh, person-free pairs before any route.

    Polling can miss frames, so this checks only what every observed pair of views must satisfy: a route
    first shows at seq >= 2 (pairs 0, 1, 2 at the earliest), and after a view held at seq h the next visible
    view has seq >= h + 3 (h + 2 after a stale gap, h + 1 after a closed gate that was already counting).
    """
    for v in views:
        check_view(v)
    assert len({v["session_id"] for v in views}) <= 1, "check_trace takes one session"
    floor = 2  # the lowest seq at which a route may show
    for v in views:
        seq = v["seq"]
        if v["route_visible"]:
            assert seq >= floor, f"route shown at seq {seq}, before three clean pairs (needs seq >= {floor}): {v}"
        elif seq is not None:
            gap = 3 if v["reason"] in HOLD_REASONS else 2 if v["reason"] == "stale" else 1
            floor = max(floor, seq + gap)
    seqs = [v["seq"] for v in views if v["seq"] is not None]
    assert seqs == sorted(seqs), f"seq went backwards inside one session: {seqs}"


@dataclass
class Replay:
    """One `python -m topst_nav replay` process group and the evidence it produced."""

    scenario: str
    port: int = field(default_factory=free_port)
    proc: subprocess.Popen | None = None
    log: Path | None = None
    runs: list[int] = field(default_factory=list)  # exit statuses of earlier processes on this port

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> Replay:
        assert self.proc is None or self.proc.poll() is not None, "a replay process is still running"
        fd, name = tempfile.mkstemp(prefix=f"replay-{self.scenario}-", suffix=".log")
        self.log = Path(name)
        cmd = [str(PYTHON), "-I", "-m", "topst_nav", "replay", "--port", str(self.port), "--scenario", self.scenario]
        self.proc = subprocess.Popen(cmd, cwd=REPO, stdin=subprocess.DEVNULL, stdout=fd, stderr=fd, start_new_session=True)
        os.close(fd)
        return self

    def log_tail(self, n: int = 30) -> str:
        if self.log is None or not self.log.exists():
            return "<no log>"
        return "\n".join(self.log.read_text(errors="replace").splitlines()[-n:])

    def stop(self) -> None:
        """INT (Ctrl-C) to the whole group, then KILL; never by name, only the group this object started."""
        p = self.proc
        if p is None:
            return
        for sig, wait_s in ((signal.SIGINT, 3.0), (signal.SIGKILL, 3.0)):
            try:
                os.killpg(p.pid, sig)
            except ProcessLookupError:
                break
            try:
                p.wait(timeout=wait_s)
                if sig is signal.SIGINT:
                    try:
                        os.killpg(p.pid, signal.SIGKILL)  # children the worker left behind
                    except ProcessLookupError:
                        pass
                break
            except subprocess.TimeoutExpired:
                continue
        if p.poll() is None:
            p.wait(timeout=5)

    def exited(self) -> int | None:
        return None if self.proc is None else self.proc.poll()

    # ---- HTTP

    def get_view(self, timeout: float = 1.0) -> dict | None:
        """The newest ViewState, or None while nothing answers (between an exit and a relaunch)."""
        try:
            with urllib.request.urlopen(self.base + "/view", timeout=timeout) as r:
                assert r.status == 200, r.status
                return json.loads(r.read())
        except (urllib.error.URLError, ConnectionError, TimeoutError, socket.timeout):
            return None

    def post_command(self, body: bytes) -> tuple[int, dict]:
        req = urllib.request.Request(
            self.base + "/command", data=body, method="POST", headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    # ---- waiting

    def wait_ready(self, timeout: float = READY_S) -> dict:
        """The first view this process answers, failing with its log if it exits or never answers."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if (code := self.exited()) is not None:
                raise AssertionError(f"replay {self.scenario!r} exited {code} before /view answered:\n{self.log_tail()}")
            if (v := self.get_view(timeout=0.5)) is not None:
                return v
            time.sleep(0.02)
        raise AssertionError(f"replay {self.scenario!r}: /view never answered in {timeout}s:\n{self.log_tail()}")

    def trace_until(self, done, timeout: float, what: str, poll_s: float = 0.01) -> list[dict]:
        """Poll /view until done(view) holds; return every view seen (the last one satisfies done)."""
        views: list[dict] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            v = self.get_view()
            if v is not None:
                check_view(v)
                views.append(v)
                if done(v):
                    return views
            elif (code := self.exited()) is not None:
                raise AssertionError(f"replay {self.scenario!r} exited {code} while waiting for {what}:\n{self.log_tail()}")
            time.sleep(poll_s)
        last = views[-1] if views else None
        raise AssertionError(f"replay {self.scenario!r}: no {what} within {timeout}s; last view {last}\n{self.log_tail()}")

    def trace_for(self, seconds: float, poll_s: float = 0.01) -> list[dict]:
        views: list[dict] = []
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            v = self.get_view()
            if v is None:
                code = self.exited()
                raise AssertionError(f"replay {self.scenario!r} stopped answering (exit {code}):\n{self.log_tail()}")
            check_view(v)
            views.append(v)
            time.sleep(poll_s)
        return views

    def wait_exit(self, timeout: float) -> int:
        assert self.proc is not None
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            raise AssertionError(f"replay {self.scenario!r} still running after {timeout}s:\n{self.log_tail()}") from None

    def relaunch(self) -> None:
        """What systemd does after any exit (Pi160 › Service): start the worker again on the same port."""
        code = self.exited()
        assert code is not None, "relaunch needs the old process to have exited"
        self.runs.append(code)
        self.start()


def live(v: dict) -> bool:
    return v["capture"] == "LIVE" and v["seq"] is not None


if __name__ == "__main__":  # `python tests/e2e/harness.py`: print what is still missing
    m = missing_pieces()
    print("\n".join(m) if m else "e2e ready")
    sys.exit(3 if m else 0)
