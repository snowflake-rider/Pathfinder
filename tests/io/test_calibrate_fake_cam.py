"""`topst calibrate` end to end with a fake BEV-CAM (design doc: Boards › Floor detection › Empty-floor reference;
Verification › Floor detection › Calibration, No reference; Verification › BEV-CAM only).

The real CLI runs: cli.main(["calibrate"]) -> io/capture FfmpegCamera -> MjpegSplitter -> decode_strict ->
core.floor.calibrate -> the R file. Only the FFmpeg child is fake: asyncio.create_subprocess_exec is replaced, so
no process starts and no /dev/video device is opened. The fake streams MJPEG bytes from tests/fixtures/calibrate.

The R file is then used the way the worker uses it: the real D3-G reply (boards/d3g/worker.reply) on the real
io/runtime and core, with fake boards, camera, HTTP and video in place of sockets and devices.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
import zlib
from dataclasses import dataclass, field

import cv2
import numpy as np
import pytest

from boards.d3g import worker as d3g
from tests.fixtures.calibrate import frames as F
from topst_nav import cli
from topst_nav.core import floor
from topst_nav.core import plan as core_plan
from topst_nav.core.budgets import Budgets
from topst_nav.core.floor import CALIBRATION_FRAMES, T, FloorReference
from topst_nav.core.plan import Observation, NoRoute
from topst_nav.core.protocol import DECODE_FLAGS
from topst_nav.core.replies import Rect, RejectReason
from topst_nav.io import capture
from topst_nav.io.boards import reply_event
from topst_nav.io.capture import BEV_CAM_DEVICE, capture_command
from topst_nav.io.runtime import Io, Runtime

REF_FILE_SIZE = 307_217  # Floor detection › Where R lives: "It is 307,217 bytes."
CHUNK = 50_000  # FFmpeg's stdout arrives in pieces that cut JPEGs apart


# ---- the fake FFmpeg child: the only thing between the real CLI and a camera


class Stall:
    """A read that blocks until the test releases it (a camera that stops sending without closing)."""

    def __init__(self) -> None:
        self.reached = threading.Event()
        self.release: asyncio.Event | None = None
        self.loop: asyncio.AbstractEventLoop | None = None

    def let_go(self) -> None:
        assert self.loop is not None and self.release is not None
        self.loop.call_soon_threadsafe(self.release.set)


@dataclass(frozen=True)
class Delay:
    """A read that waits this long before the next piece (a slow FFmpeg start, a gap between frames)."""

    seconds: float


class FakeStdout:
    def __init__(self, pieces: list) -> None:
        self._items: list = []
        for piece in pieces:
            if isinstance(piece, (Stall, Delay)):
                self._items.append(piece)
            else:
                self._items += [piece[i : i + CHUNK] for i in range(0, len(piece), CHUNK)]

    async def read(self, n: int) -> bytes:
        while self._items:
            item = self._items.pop(0)
            if isinstance(item, Stall):
                item.loop, item.release = asyncio.get_running_loop(), asyncio.Event()
                item.reached.set()
                await item.release.wait()
                continue
            if isinstance(item, Delay):
                await asyncio.sleep(item.seconds)
                continue
            return item
        return b""  # FFmpeg exited: capture ends


class FakeFfmpeg:
    def __init__(self, argv: tuple[str, ...], pieces: list) -> None:
        self.argv = argv
        self.stdout = FakeStdout(pieces)
        self.returncode: int | None = None
        self.terminated = False

    def terminate(self) -> None:
        self.terminated, self.returncode = True, -15

    async def wait(self) -> int:
        return self.returncode if self.returncode is not None else 0


@dataclass
class FakeCam:
    pieces: list = field(default_factory=list)  # JPEG bytes (or any bytes), Stall and Delay markers, in stream order
    spawned: list[FakeFfmpeg] = field(default_factory=list)

    async def exec(self, *argv, stdin=None, stdout=None, **kw) -> FakeFfmpeg:
        proc = FakeFfmpeg(tuple(argv), self.pieces)
        self.spawned.append(proc)
        return proc


@pytest.fixture
def cam(monkeypatch, tmp_path) -> FakeCam:
    fake = FakeCam()
    # The BEV-CAM link as udev makes it, so capture starts; the fake below stands in for what it points at.
    (tmp_path / "bev-video").touch()
    (tmp_path / "bev-cam").symlink_to(tmp_path / "bev-video")
    monkeypatch.setattr(capture, "BEV_CAM_DEVICE", str(tmp_path / "bev-cam"))
    # io/capture's only way to a camera. With this in place nothing can start FFmpeg or open /dev/video*.
    monkeypatch.setattr(capture.asyncio, "create_subprocess_exec", fake.exec)
    return fake


@dataclass
class Result:
    code: int
    out: str
    err: str


def calibrate(cam: FakeCam, pieces: list, out, capfd) -> Result:
    cam.pieces = pieces
    code = cli.main(["calibrate", "--out", str(out)])
    got = capfd.readouterr()
    return Result(code, got.out, got.err)


def gray(jpeg: bytes) -> np.ndarray:
    return cv2.cvtColor(cv2.imdecode(np.frombuffer(jpeg, np.uint8), DECODE_FLAGS), cv2.COLOR_BGR2GRAY)


def median_floor(jpegs: list[bytes]) -> np.ndarray:
    """Floor detection: the per-pixel median of the grayscale uint8 frames, rounded down."""
    return np.floor(np.median(np.stack([gray(j) for j in jpegs]), axis=0)).astype(np.uint8)


OLD_R = FloorReference(np.full((480, 640), 77, np.uint8)).to_bytes()


# ---- a good run


def test_good_run_writes_a_reference_that_round_trips(cam, tmp_path, capfd):
    empty = F.run(CALIBRATION_FRAMES)
    later = F.run(10, [F.PERSON], first_seed=100)  # past frame 30: never read
    out = tmp_path / "var/lib/topst-nav/floor-reference.bin"

    r = calibrate(cam, empty + later, out, capfd)

    assert (r.code, r.out, r.err) == (0, f"wrote {out}\n", "")
    raw = out.read_bytes()
    assert len(raw) == REF_FILE_SIZE and raw.startswith(b"TOPSTFR1")
    ref = FloorReference.from_bytes(raw)
    assert ref.to_bytes() == raw and ref.threshold == T
    assert np.array_equal(ref.pixels, median_floor(empty))  # the 30 empty frames, not the person after them
    assert not out.with_suffix(".bin.tmp").exists()
    assert len(cam.spawned) == 1 and cam.spawned[0].terminated  # FFmpeg stopped once 30 frames were in


def test_the_reference_is_used_by_the_worker(cam, tmp_path, capfd):
    """Calibrate, then run the worker: D3-G loads that R, its reference regions are drawn, and no recalibrate."""
    out = tmp_path / "floor-reference.bin"
    assert calibrate(cam, F.run(CALIBRATION_FRAMES), out, capfd).code == 0
    ref = FloorReference.from_bytes(out.read_bytes())

    run = run_worker(ref, F.run(40, [F.SMALL, F.CORNER], first_seed=200))

    small = Rect(*F.SMALL[:4])
    assert run.status == 1  # the fake camera ends: Exit(CAPTURE_ENDED)
    assert all(d["reject"] is None and [small.x1, small.y1, small.x2, small.y2] in d["reference_regions"] for d in run.d3)
    live = [v for v in run.views if v["capture"] == "LIVE" and v["seq"] is not None]
    assert live and all(v["reason"] != "recalibrate" for v in run.views)
    assert all(v["rejects"][RejectReason.NO_REFERENCE.value] == 0 for v in run.views)
    assert any(v["route_visible"] and v["route_status"] == "READY" for v in live)
    last = live[-1]
    d3 = next(d for d in run.d3 if d["seq"] == last["seq"])
    assert last["obstacle_count"] == len(d3["frame_regions"]) + len(d3["reference_regions"])
    # The reference-only box is drawn as an obstacle on the published frame.
    assert run.frames and all(edge_is_obstacle(f, small) for f in run.frames)


def test_without_the_reference_the_worker_shows_recalibrate():
    run = run_worker(None, F.run(20, [F.SMALL, F.CORNER], first_seed=200))
    assert all(d["reject"] == "NO_REFERENCE" for d in run.d3)
    live = [v for v in run.views if v["seq"] is not None]
    assert live and all(v["reason"] == "recalibrate" and not v["route_visible"] for v in live)
    assert live[-1]["rejects"][RejectReason.NO_REFERENCE.value] > 0


# ---- every refusal: exit 1, the reason on stderr, no new file, the old R kept


def frames_with(n_bad: range, bad) -> list[bytes]:
    return [bad(i) if i in n_bad else F.floor_jpeg(i) for i in range(CALIBRATION_FRAMES)]


REFUSALS = {
    # FRAME_COUNT: CALIBRATION_FRAMES frames are needed ("R is their per-pixel median" of 30)
    "camera ends after 29 frames": (F.run(29), "FRAME_COUNT", "got 29"),
    "camera ends mid-run": (F.run(12), "FRAME_COUNT", "got 12"),
    "camera sends nothing": ([], "FRAME_COUNT", "got 0"),
    # TRUNCATED / JOINED: decode_strict's Reject, so a damaged frame says why instead of "got 29"
    "a damaged JPEG": (frames_with(range(7, 8), lambda i: F.damaged_jpeg()), "TRUNCATED", "frame 7: "),
    "a truncated JPEG that still decodes": (frames_with(range(7, 8), F.truncated_jpeg), "TRUNCATED", "frame 7: "),
    "two JPEGs joined": (frames_with(range(7, 8), F.joined_jpeg), "JOINED", "frame 7: second SOI"),
    "the frame size changes": (
        frames_with(range(15, 30), lambda i: F.floor_jpeg(i, size=(320, 240))),
        "TRUNCATED",  # decode_strict rejects any shape but FRAME_SHAPE as TRUNCATED
        "frame 15: SOF size 320x240, want 640x480",
    ),
    # SPREAD: "Calibration refuses R if any pixel's spread exceeds T"
    "a person walks through": (frames_with(range(10, 14), lambda i: F.floor_jpeg(i, [F.PERSON])), "SPREAD", f"> {T}"),
    "the lighting changes": (frames_with(range(15, 30), lambda i: F.floor_jpeg(i, level=150)), "SPREAD", f"> {T}"),
    # FRAME_REGION: "... or any frame has a frame-detector region"
    "an obstacle in view all run": (F.run(CALIBRATION_FRAMES, [F.PERSON]), "FRAME_REGION", "frame 0 has frame regions"),
    # CAPTURE: io/capture's CaptureError (a frame over MAX_JPEG) is a refusal, never a traceback
    "a frame over MAX_JPEG": (F.run(5) + [F.oversized_jpeg()] + F.run(30), "CAPTURE", "over MAX_JPEG"),
}


def assert_refused(r: "Result", reason: str, detail: str = "") -> None:
    """Exit 1 and exactly one stderr line, `calibrate refused: <REASON>: <detail>`; nothing on stdout."""
    assert r.code == 1 and r.out == ""
    assert r.err.startswith(f"calibrate refused: {reason}: ") and detail in r.err
    assert r.err.count("\n") == 1 and r.err.endswith("\n") and "Traceback" not in r.err


@pytest.mark.parametrize("case", list(REFUSALS))
def test_refusal(case, cam, tmp_path, capfd):
    pieces, reason, detail = REFUSALS[case]
    out = tmp_path / "floor-reference.bin"
    out.write_bytes(OLD_R)

    r = calibrate(cam, pieces, out, capfd)

    assert_refused(r, reason, detail)
    assert out.read_bytes() == OLD_R and not out.with_suffix(".bin.tmp").exists()
    assert len(cam.spawned) == 1 and cam.spawned[0].terminated


def test_refusal_with_no_old_reference_writes_nothing(cam, tmp_path, capfd):
    out = tmp_path / "new/floor-reference.bin"
    assert calibrate(cam, F.run(29), out, capfd).code == 1
    assert not out.exists()


def test_capture_error_is_a_refusal_not_a_traceback(cam, tmp_path, capfd):
    """CaptureError ends capture; main returns 1 with one stderr line instead of raising."""
    out = tmp_path / "floor-reference.bin"
    out.write_bytes(OLD_R)
    r = calibrate(cam, F.run(5) + [F.oversized_jpeg()] + F.run(30), out, capfd)

    assert_refused(r, "CAPTURE", "over MAX_JPEG")
    assert out.read_bytes() == OLD_R and not out.with_suffix(".bin.tmp").exists()
    assert cam.spawned[0].terminated


def calibrate_in_thread(cam: FakeCam, pieces: list, out, capfd, limit_s: float) -> Result:
    """Run calibrate where a hang fails the test instead of the suite; a Stall left waiting is let go after."""
    cam.pieces = pieces
    result: list[int] = []
    t = threading.Thread(target=lambda: result.append(cli.main(["calibrate", "--out", str(out)])), daemon=True)
    t.start()
    t.join(limit_s)
    hung = t.is_alive()
    if hung:
        for stall in (p for p in pieces if isinstance(p, Stall)):
            stall.let_go()  # EOF next: calibrate refuses FRAME_COUNT and the thread ends
        t.join(5)
    got = capfd.readouterr()
    assert not hung, f"calibrate still waiting on a stalled camera after {limit_s} s"
    return Result(result[0], got.out, got.err)


def test_the_first_frame_deadline_is_5_s():
    assert cli.FIRST_FRAME_TIMEOUT_S == 5.0


def test_a_camera_that_never_sends_refuses_timeout(cam, tmp_path, capfd, monkeypatch):
    """FFmpeg starts and no frame comes: TIMEOUT at the first-frame deadline (patched down from 5 s to stay fast)."""
    monkeypatch.setattr(cli, "FIRST_FRAME_TIMEOUT_S", 0.3)
    out = tmp_path / "floor-reference.bin"
    out.write_bytes(OLD_R)
    started = time.monotonic()

    r = calibrate_in_thread(cam, [Stall()], out, capfd, limit_s=3.0)

    assert 0.3 <= time.monotonic() - started < 2.0
    assert_refused(r, "TIMEOUT", "first frame")
    assert out.read_bytes() == OLD_R and not out.with_suffix(".bin.tmp").exists()
    assert cam.spawned[0].terminated


def test_a_camera_that_stalls_after_10_frames_refuses_timeout(cam, tmp_path, capfd):
    """After the first frame each next one must come within Budgets().frame_fresh_ms (200 ms)."""
    out = tmp_path / "floor-reference.bin"
    out.write_bytes(OLD_R)

    r = calibrate_in_thread(cam, F.run(10) + [Stall()], out, capfd, limit_s=3.0)

    assert_refused(r, "TIMEOUT", f"{Budgets().frame_fresh_ms} ms after frame 9")
    assert out.read_bytes() == OLD_R and not out.with_suffix(".bin.tmp").exists()
    assert cam.spawned[0].terminated


def test_a_slow_start_and_gaps_inside_the_budgets_still_calibrate(cam, tmp_path, capfd):
    """The first frame may take longer than 200 ms (FFmpeg and the camera starting); a gap under 200 ms is fine."""
    gap = Delay(Budgets().frame_fresh_ms / 1000 / 2)
    pieces = [Delay(0.6)] + F.run(10) + [gap] + F.run(20, first_seed=10)
    out = tmp_path / "floor-reference.bin"

    r = calibrate_in_thread(cam, pieces, out, capfd, limit_s=5.0)

    assert (r.code, r.out, r.err) == (0, f"wrote {out}\n", "")


# ---- calibration never marks space free


def wall_reference() -> FloorReference:
    """R as it would be if a wall stood through calibration (calibrate itself refuses these frames)."""
    return FloorReference(median_floor(F.run(CALIBRATION_FRAMES, [F.WALL])))


def test_calibrate_refuses_frames_with_a_wall_in_view(cam, tmp_path, capfd):
    r = calibrate(cam, F.run(CALIBRATION_FRAMES, [F.WALL]), tmp_path / "r.bin", capfd)
    assert_refused(r, "FRAME_REGION")
    assert not (tmp_path / "r.bin").exists()


@pytest.mark.parametrize("ref_name", ["empty floor", "wall in R", "small box in R"])
@pytest.mark.parametrize("scene", [[F.WALL, F.CORNER], [F.SMALL, F.CORNER], [F.CORNER]], ids=["wall", "small", "corner"])
def test_a_reference_only_adds_obstacles(ref_name, scene, cam, tmp_path, capfd):
    """Space is free only if both detectors report it free: obstacles with any R include the frame detector's, and a
    scene with no route by the frame detector alone has no route with R either."""
    if ref_name == "wall in R":
        ref = wall_reference()
    else:  # through the real CLI; the small box is under the frame detector's limits, so calibrate accepts it
        boxes = [F.SMALL] if ref_name == "small box in R" else []
        assert calibrate(cam, F.run(CALIBRATION_FRAMES, boxes), tmp_path / "r.bin", capfd).code == 0
        ref = FloorReference.from_bytes((tmp_path / "r.bin").read_bytes())
    image = cv2.imdecode(np.frombuffer(F.floor_jpeg(300, scene), np.uint8), DECODE_FLAGS)

    frame_only = floor._frame_regions(image)
    seen = floor.observe_floor(image, ref)
    obstacles = seen.frame_regions + seen.reference_regions

    assert set(frame_only) <= set(obstacles)
    if isinstance(core_plan.plan(Observation(frame_only)), NoRoute):
        assert isinstance(core_plan.plan(Observation(obstacles)), NoRoute)
    if F.WALL in scene:
        assert isinstance(core_plan.plan(Observation(obstacles)), NoRoute)


def test_a_wall_baked_into_r_still_blocks_the_worker():
    run = run_worker(wall_reference(), F.run(30, [F.WALL, F.CORNER], first_seed=400))
    live = [v for v in run.views if v["seq"] is not None]
    assert live and not any(v["route_visible"] for v in run.views)
    assert all(v["route_status"] == "NO_PATH" for v in live)


# ---- BEV-CAM only


def test_calibrate_opens_bev_cam_only(cam, tmp_path, capfd, monkeypatch):
    for name in ("VIDEO_DEVICE", "TOPST_CAMERA", "CAMERA"):  # topst-mini's camera/mjpeg.py read VIDEO_DEVICE
        monkeypatch.setenv(name, "/dev/video3")
    calibrate(cam, F.run(CALIBRATION_FRAMES), tmp_path / "r.bin", capfd)

    assert len(cam.spawned) == 1
    argv = list(cam.spawned[0].argv)
    assert argv == capture_command()
    assert argv[argv.index("-i") + 1] == capture.BEV_CAM_DEVICE  # the link; BEV_CAM_DEVICE is "/dev/bev-cam"
    assert BEV_CAM_DEVICE == "/dev/bev-cam"
    assert not [a for a in argv if "/dev/video" in a]


def test_calibrate_without_the_link_refuses_and_starts_nothing(cam, tmp_path, capfd, monkeypatch):
    monkeypatch.setattr(capture, "BEV_CAM_DEVICE", str(tmp_path / "no-bev-cam"))
    got = calibrate(cam, F.run(CALIBRATION_FRAMES), tmp_path / "r.bin", capfd)
    assert got.code == 1
    assert got.err.startswith("calibrate refused: CAPTURE: the BEV-CAM link") and "missing" in got.err
    assert cam.spawned == []
    assert not (tmp_path / "r.bin").exists()


def test_calibrate_takes_no_camera_choice():
    sub = next(a for a in cli._parser()._actions if a.dest == "command").choices["calibrate"]
    assert {a.dest for a in sub._actions} == {"help", "out"}
    for flag in ("--device", "--camera", "--video-device", "--front"):
        with pytest.raises(SystemExit):
            cli._parser().parse_args(["calibrate", flag, "/dev/video1"])


# ---- the worker with the real runtime and core; every outside thing faked, no sockets or devices


@dataclass
class WorkerRun:
    status: int
    views: list[dict]
    d3: list[dict]
    frames: list[np.ndarray]


class ListCamera:
    def __init__(self, jpegs: list[bytes], period_s: float = 0.02) -> None:
        self.jpegs_, self.period_s = jpegs, period_s

    async def jpegs(self):
        for jpeg in self.jpegs_:
            await asyncio.sleep(self.period_s)
            yield jpeg, time.monotonic_ns()

    async def close(self) -> None:
        pass


class D3Boards:
    """AI-G sees no one; D3-G answers with boards/d3g/worker.reply on the R it loaded, as on the board."""

    def __init__(self, ref: FloorReference | None) -> None:
        self.ref, self.d3_lines = ref, []

    async def open(self, on_reply, on_lost) -> None:
        self.on_reply = on_reply

    async def connected(self) -> None:
        pass

    def send(self, seq: int, jpeg: bytes) -> None:
        aig = json.dumps({"seq": seq, "crc": zlib.crc32(jpeg), "prep": 0.0, "npu": 0.0, "post": 0.0, "work": 0.0, "boxes": []})
        d3 = d3g.reply(seq, jpeg, self.ref)
        self.d3_lines.append(json.loads(d3))
        loop = asyncio.get_running_loop()
        loop.call_later(0.005, self.on_reply, reply_event("aig", aig.encode() + b"\n", seq))
        loop.call_later(0.010, self.on_reply, reply_event("d3", d3, seq))

    async def close(self) -> None:
        pass


class Views:
    def __init__(self) -> None:
        self.seen: list[dict] = []

    def start(self, submit) -> None:
        pass

    def publish(self, view) -> None:
        self.seen.append(view.to_dict())

    def close(self) -> None:
        pass


class Frames:
    def __init__(self) -> None:
        self.seen: list[np.ndarray] = []

    def start(self) -> None:
        pass

    def put(self, frame, captured_ns: int) -> None:
        self.seen.append(frame.pixels)

    def close(self) -> None:
        pass


class Quiet:
    def ready(self) -> None:
        pass

    def watchdog(self) -> None:
        pass

    def close(self) -> None:
        pass


def run_worker(ref: FloorReference | None, jpegs: list[bytes]) -> WorkerRun:
    boards, views, video = D3Boards(ref), Views(), Frames()
    io = Io(camera=ListCamera(jpegs), boards=boards, http=views, notify=Quiet(), video=video, publisher=None)
    status = asyncio.run(Runtime(io, handle_signals=False).main())
    return WorkerRun(status, views.seen, boards.d3_lines, video.seen)


def edge_is_obstacle(pixels: np.ndarray, r: Rect) -> bool:
    """The middle of the rect's left edge is in draw()'s obstacle colour."""
    return tuple(int(v) for v in pixels[(r.y1 + r.y2) // 2, r.x1]) == core_plan._OBSTACLE_COLOR
