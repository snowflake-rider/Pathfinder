"""The D3-G worker over loopback TCP, as Pi160's board port sees it (design doc: Boards › Exchange, Launch, D3-G worker;
Verification › Floor detection, Protocol and schema).

The worker runs as a real process, `python -m boards.d3g` or the zipapp, and connects back to a listener on an
ephemeral loopback port, the way it connects to BOARD_PORT on Pi160.
"""

import json
import socket
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import cv2
import numpy as np
import pytest

from boards.d3g import build_zipapp, worker
from tests.conftest import REPO, WIRE
from tests.fixtures.wire import make_wire
from topst_nav.core import protocol as P
from topst_nav.core.floor import FloorReference

REQUEST = (WIRE / "aig_request.bin").read_bytes()
TIMEOUT = 30


def wall_only_reference() -> FloorReference:
    """R for the golden frame: the same floor and wall, encoded the same way, without the 36x44 block.

    The frame detector finds the wall; the difference against this R finds only the block, as d3_reply_ok.jsonl says.
    """
    image = np.full((P.FRAME_HEIGHT, P.FRAME_WIDTH, 3), 150, np.uint8)
    x1, y1, x2, y2 = make_wire.WALL
    image[y1 : y2 + 1, x1 : x2 + 1] = 40
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert ok
    return FloorReference(cv2.cvtColor(cv2.imdecode(buf, P.DECODE_FLAGS), cv2.COLOR_BGR2GRAY))


@pytest.fixture(scope="module")
def reference_file(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("ref") / "floor-reference.bin"
    path.write_bytes(wall_only_reference().to_bytes())
    return path


class Board:
    """A listener standing in for Pi160's board port, and the worker process connected to it."""

    def __init__(self, argv: list[str], cwd: Path):
        self.server = socket.create_server(("127.0.0.1", 0))
        self.server.settimeout(TIMEOUT)
        port = self.server.getsockname()[1]
        self.proc = subprocess.Popen(
            [*argv, "--host", "127.0.0.1", "--port", str(port)], cwd=cwd, stderr=subprocess.PIPE
        )
        self.conn, _ = self.server.accept()
        self.conn.settimeout(TIMEOUT)
        self.reader = self.conn.makefile("rb")

    def ask(self, raw: bytes) -> bytes:
        self.conn.sendall(raw)
        return self.reader.readline()

    def close(self) -> tuple[int, str]:
        """Close Pi160's side; the worker sees EOF and exits."""
        self.reader.close()
        self.conn.close()
        self.server.close()
        _, err = self.proc.communicate(timeout=TIMEOUT)
        return self.proc.returncode, err.decode()


def module(*extra: str) -> Board:
    return Board([sys.executable, "-m", "boards.d3g", *extra], cwd=REPO)


def request(seq: int, jpeg: bytes) -> bytes:
    return struct.pack(P.HEADER_FORMAT, seq, len(jpeg)) + jpeg


def test_golden_request_gets_the_golden_ok_reply(reference_file):
    board = module("--reference", str(reference_file))
    line = board.ask(REQUEST)
    assert line == (WIRE / "d3_reply_ok.jsonl").read_bytes()
    assert json.loads(line) == json.loads((WIRE / "d3_reply_ok.jsonl").read_bytes())
    assert board.close() == (0, "")


def test_no_reference_replies_no_reference_with_empty_lists():
    board = module()  # in the repo there is no bundled R
    assert board.ask(REQUEST) == (WIRE / "d3_reply_no_reference.jsonl").read_bytes()
    assert board.close() == (0, "")


def test_one_connection_answers_each_request_in_turn_with_its_seq_and_crc(reference_file):
    board = module("--reference", str(reference_file))
    jpeg = REQUEST[P.HEADER_SIZE :]
    other = cv2.imencode(".jpg", np.full((P.FRAME_HEIGHT, P.FRAME_WIDTH, 3), 150, np.uint8))[1].tobytes()
    for seq, body in ((0, jpeg), (1, other), (P.MAX_SEQ, jpeg)):
        reply = json.loads(board.ask(request(seq, body)))
        assert tuple(reply) == P.D3_REPLY_KEYS
        assert (reply["seq"], reply["crc"], reply["reject"]) == (seq, zlib.crc32(body), None)
    assert reply["frame_regions"] == [list(make_wire.WALL)]
    assert board.close() == (0, "")


@pytest.mark.parametrize("length", [0, P.MAX_JPEG + 1])
def test_a_length_outside_the_limit_gets_no_reply_and_the_worker_fails(reference_file, length):
    board = module("--reference", str(reference_file))
    assert board.ask(struct.pack(P.HEADER_FORMAT, 7, length)) == b""
    code, err = board.close()
    assert code != 0 and "length" in err


def test_a_reply_never_carries_more_than_the_region_limit():
    """Past MAX_D3_REGIONS, the list becomes one rect that covers every region: it only adds obstacle space."""
    image = np.full((P.FRAME_HEIGHT, P.FRAME_WIDTH, 3), 150, np.uint8)
    blobs = [(x, y) for y in range(0, P.FRAME_HEIGHT - 34, 44) for x in range(0, P.FRAME_WIDTH - 15, 25)]
    assert len(blobs) > P.MAX_D3_REGIONS
    for x, y in blobs:
        image[y : y + 34, x : x + 15] = 60
    jpeg = cv2.imencode(".png", image)[1].tobytes()  # lossless; cv2.imdecode reads PNG with the same flags
    reply = json.loads(worker.reply(3, jpeg, FloorReference(np.full((P.FRAME_HEIGHT, P.FRAME_WIDTH), 150, np.uint8))))
    xs, ys = zip(*blobs)
    assert reply["reference_regions"] == [[min(xs), min(ys), max(xs) + 14, max(ys) + 33]]


def test_zipapp_build_is_deterministic(reference_file):
    raw = reference_file.read_bytes()
    assert build_zipapp.build_bytes(raw) == build_zipapp.build_bytes(raw)
    assert build_zipapp.build_bytes(raw) != build_zipapp.build_bytes(None)


@pytest.mark.parametrize("bundled", [True, False])
def test_zipapp_runs_isolated_with_its_bundled_reference(tmp_path, reference_file, bundled):
    """The zipapp carries core/, boards/d3g/ and R; run with -I from an empty folder, it needs nothing else."""
    app = tmp_path / "d3g.pyz"
    argv = ["--out", str(app)] + (["--reference", str(reference_file)] if bundled else [])
    build_zipapp.main(argv)
    run = tmp_path / "run"
    run.mkdir()
    board = Board([sys.executable, "-I", str(app)], cwd=run)
    golden = "d3_reply_ok.jsonl" if bundled else "d3_reply_no_reference.jsonl"
    assert board.ask(REQUEST) == (WIRE / golden).read_bytes()
    assert board.close() == (0, "")


# Run the zipapp at sys.argv[1] with simplejpeg unimportable, as on D3-G, which has only OpenCV and NumPy.
WITHOUT_SIMPLEJPEG = """
import importlib.abc, runpy, sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name == "simplejpeg" or name.startswith("simplejpeg."):
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
sys.meta_path.insert(0, Block())
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def test_zipapp_needs_no_simplejpeg(tmp_path):
    app = tmp_path / "d3g.pyz"
    app.write_bytes(build_zipapp.build_bytes(None))
    board = Board([sys.executable, "-I", "-c", WITHOUT_SIMPLEJPEG, str(app)], cwd=tmp_path)
    assert board.ask(REQUEST) == (WIRE / "d3_reply_no_reference.jsonl").read_bytes()
    assert board.close() == (0, "")


def test_builder_refuses_a_reference_the_board_would_refuse(tmp_path):
    bad = tmp_path / "bad.bin"
    bad.write_bytes(b"not a reference")
    with pytest.raises(ValueError):
        build_zipapp.main(["--out", str(tmp_path / "d3g.pyz"), "--reference", str(bad)])
    assert not (tmp_path / "d3g.pyz").exists()
