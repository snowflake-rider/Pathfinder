"""io/capture: MJPEG split, numbering, and BEV-CAM only (Verification › BEV-CAM only)."""

import asyncio
import re
from pathlib import Path

import pytest

from topst_nav.core.protocol import MAX_JPEG
from topst_nav.io import capture
from topst_nav.io.capture import BEV_CAM_DEVICE, CaptureError, MjpegSplitter, capture_command, capture_events

SRC = Path(capture.__file__).resolve().parents[1]


def jpeg(body: bytes) -> bytes:
    return b"\xff\xd8" + body + b"\xff\xd9"


def test_split_across_chunks_keeps_bytes_unchanged():
    a, b = jpeg(b"\x01\x02" * 50), jpeg(b"\x03" * 77)
    stream = b"junk" + a + b + jpeg(b"tail")
    s = MjpegSplitter()
    out = []
    for i in range(0, len(stream), 7):
        out += s.feed(stream[i : i + 7])
    assert out == [a, b, jpeg(b"tail")]


def test_stray_end_is_skipped_and_partial_is_held():
    s = MjpegSplitter()
    assert s.feed(b"\x00\xff\xd9") == []
    assert s.feed(b"\xff\xd8abc") == []
    assert s.feed(b"\xff\xd9") == [jpeg(b"abc")]


def test_joined_jpeg_passes_through_for_decode_strict():
    # Two SOIs before one EOI: the bytes from the first SOI stay whole, so decode_strict can Reject(JOINED).
    joined = b"\xff\xd8AAA\xff\xd8BBB\xff\xd9"
    assert MjpegSplitter().feed(joined) == [joined]


def test_oversized_frame_ends_capture():
    with pytest.raises(CaptureError):
        MjpegSplitter().feed(b"\xff\xd8" + b"\x00" * MAX_JPEG + b"\xff\xd9")
    with pytest.raises(CaptureError):
        MjpegSplitter().feed(b"\xff\xd8" + b"\x00" * MAX_JPEG)


def test_capture_events_number_from_zero():
    class Two:
        async def jpegs(self):
            yield b"a", 10
            yield b"b", 20

        async def close(self):
            pass

    async def collect():
        return [e async for e in capture_events(Two())]

    events = asyncio.run(collect())
    assert [(e.seq, e.jpeg, e.captured_ns) for e in events] == [(0, b"a", 10), (1, b"b", 20)]


def test_capture_opens_bev_cam_only():
    cmd = capture_command()
    assert cmd[0] == "ffmpeg"
    assert cmd[cmd.index("-i") + 1] == BEV_CAM_DEVICE == "/dev/bev-cam"  # the udev link, never a /dev/videoN
    assert not [a for a in cmd if a.startswith("/dev/video")]
    assert cmd[cmd.index("-input_format") + 1] == "mjpeg" and "640x480" in cmd


def test_no_other_module_opens_a_camera():
    camera_words = re.compile(r"/dev/video|VideoCapture|\bv4l2\b|\"ffmpeg\"")
    openers = sorted(
        str(p.relative_to(SRC)) for p in SRC.rglob("*.py") if camera_words.search(p.read_text())
    )
    assert openers == ["io/capture.py"]


def test_no_flag_or_variable_picks_another_camera():
    text = Path(capture.__file__).read_text()
    assert "environ" not in text
    cli = (SRC / "cli.py").read_text()
    assert not re.search(r"--(device|camera|video-device)", cli)


class SpawnSpy:
    def __init__(self) -> None:
        self.argvs: list[tuple[str, ...]] = []

    async def __call__(self, *argv, **kw):
        self.argvs.append(argv)
        raise AssertionError("nothing may start without the BEV-CAM link")


def test_without_the_link_capture_does_not_start_and_opens_no_video_device(tmp_path, monkeypatch):
    spy = SpawnSpy()
    monkeypatch.setattr(capture.asyncio, "create_subprocess_exec", spy)
    monkeypatch.setattr(capture, "BEV_CAM_DEVICE", str(tmp_path / "bev-cam"))  # absent, whatever this machine has

    async def first():
        return await anext(capture.FfmpegCamera().jpegs())

    with pytest.raises(CaptureError, match="BEV-CAM link .* is missing"):
        asyncio.run(first())
    assert spy.argvs == []


def test_without_the_link_the_worker_ends_capture_and_logs_why(tmp_path, monkeypatch, caplog):
    from tests.io.helpers import CountingNotifier, FakeCore
    from topst_nav.core.state import CaptureEnded, CaptureStarted
    from topst_nav.io.http import ViewServer
    from topst_nav.io.runtime import Io, Runtime
    from topst_nav.replay.boards import FakeBoards
    from topst_nav.replay.scenarios import Scenario

    spy = SpawnSpy()
    monkeypatch.setattr(capture.asyncio, "create_subprocess_exec", spy)
    monkeypatch.setattr(capture, "BEV_CAM_DEVICE", str(tmp_path / "bev-cam"))
    core = FakeCore()
    io = Io(camera=capture.FfmpegCamera(), boards=FakeBoards(Scenario.CLEAR), http=ViewServer("127.0.0.1", 0),
            notify=CountingNotifier())
    status = asyncio.run(Runtime(io, reducer=core.reducer(), handle_signals=False).main())
    assert status == 1  # CaptureEnded, the exit of a camera that cannot capture
    assert core.of_type(CaptureEnded) and not core.of_type(CaptureStarted)
    assert spy.argvs == []
    assert any("BEV-CAM link" in r.getMessage() or (r.exc_info and "BEV-CAM link" in str(r.exc_info[1]))
               for r in caplog.records)
