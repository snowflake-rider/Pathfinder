#!/usr/bin/env bash
# Board code on a Linux aarch64 host, run from this Server: bash tests/remote/boards_aarch64.sh
#
# It copies the board sources and fixtures to ~/pathfinder-boards/repo on BOARDS_HOST (default pi@pi0805), then:
#   1. builds boards/aig with gcc -Werror and runs `make test`: the filter test, the stub worker's golden bytes
#      and the board worker against fake_npu/;
#   2. runs tests/boards and the floor parity tests under the host's python3 (3.13), in ~/pathfinder-boards/.venv;
#   3. sends every floor parity fixture through the D3-G zipapp, as a process over loopback, and checks each
#      reply line is byte-for-byte the line this Server computes, and its frame_regions are topst-mini's.
# Fixture JPEGs only: nothing here opens a camera. Everything it writes on the host lives in ~/pathfinder-boards.
set -euo pipefail

HOST=${BOARDS_HOST:-pi@pi0805}
REMOTE=pathfinder-boards # under the remote home
REPO=$(cd "$(dirname "$0")/../.." && pwd)
JPEG_HEADERS=${JPEG_HEADERS:-/opt/homebrew/opt/jpeg-turbo/include}
WORK=$(mktemp -d)
trap 'rm -rf "${WORK:?}"' EXIT

cat >"$WORK/d3g_replies.py" <<'PY'
"""expect: the D3-G reply line for every floor parity fixture, in process (this Server).
check: the same fixtures through the zipapp as a process; each line must equal the expected one."""

import json
import socket
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

import cv2
import numpy as np

from boards.d3g import build_zipapp, worker
from topst_nav.core import floor
from topst_nav.core import protocol as P

HERE = Path("tests/parity/fixtures/floor")
EXPECTED = json.loads((HERE / "expected.json").read_text())


def cases():
    """(floor name, R, [(seq, jpeg, topst-mini frame_regions or None for the empty floor)])."""
    for name, empty in sorted(EXPECTED["floors"].items()):
        image = cv2.imdecode(np.frombuffer((HERE / empty).read_bytes(), np.uint8), P.DECODE_FLAGS)
        ref = floor.calibrate((image,) * floor.CALIBRATION_FRAMES)
        rows = [r for r in EXPECTED["layouts"] if r["floor"] == name]
        frames = [(r["jpeg"], r["frame_regions"]) for r in rows] + [(empty, [])]
        yield name, ref, [(seq, (HERE / j).read_bytes(), want) for seq, (j, want) in enumerate(frames)]


def expect():
    for name, ref, frames in cases():
        for seq, jpeg, _ in frames:
            sys.stdout.buffer.write(worker.reply(seq, jpeg, ref))


def check(path):
    want_lines = Path(path).read_bytes().splitlines(keepends=True)
    tmp = Path(tempfile.mkdtemp())
    n = 0
    for name, ref, frames in cases():
        app = tmp / f"{name}.pyz"
        app.write_bytes(build_zipapp.build_bytes(ref.to_bytes()))
        server = socket.create_server(("127.0.0.1", 0))
        server.settimeout(60)
        argv = [sys.executable, "-I", str(app), "--host", "127.0.0.1", "--port", str(server.getsockname()[1])]
        proc = subprocess.Popen(argv, cwd=tmp, stderr=subprocess.PIPE)
        conn, _ = server.accept()
        rx = conn.makefile("rb")
        for seq, jpeg, regions in frames:
            conn.sendall(struct.pack(P.HEADER_FORMAT, seq, len(jpeg)) + jpeg)
            line = rx.readline()
            reply = json.loads(line)
            assert line == want_lines[n], f"{name} seq {seq}\n pi:  {line!r}\n server: {want_lines[n]!r}"
            assert (reply["seq"], reply["crc"], reply["reject"]) == (seq, zlib.crc32(jpeg), None), (name, seq)
            assert reply["frame_regions"] == regions, (name, seq, reply["frame_regions"], regions)
            n += 1
        rx.close()
        conn.close()
        server.close()
        _, err = proc.communicate(timeout=60)
        assert proc.returncode == 0 and not err, (name, proc.returncode, err)
    assert n == len(want_lines), (n, len(want_lines))
    print(f"d3g zipapp: {n} replies equal the Server's, frame_regions equal topst-mini's")


if __name__ == "__main__":
    expect() if sys.argv[1] == "expect" else check(sys.argv[2])
PY

echo "== expected D3-G replies, on this Server"
(cd "$REPO" && PYTHONPATH=src:. uv run python "$WORK/d3g_replies.py" expect >"$WORK/d3g_expected.jsonl")
wc -l <"$WORK/d3g_expected.jsonl"

echo "== copy to $HOST:~/$REMOTE"
ssh "$HOST" "mkdir -p ~/$REMOTE/repo ~/$REMOTE/jpeg62/include ~/$REMOTE/jpeg62/lib"
(cd "$REPO" && rsync -a --delete --relative --exclude build/ --exclude __pycache__/ --exclude .pytest_cache/ \
    boards protocol pyproject.toml requirements.txt requirements-dev.txt \
    src/topst_nav/__init__.py src/topst_nav/core \
    tests/__init__.py tests/conftest.py tests/boards tests/fixtures/wire \
    tests/parity/__init__.py tests/parity/test_floor_parity.py tests/parity/fixtures/floor \
    "$HOST:$REMOTE/repo/")
rsync -a "$WORK/d3g_replies.py" "$WORK/d3g_expected.jsonl" "$HOST:$REMOTE/"
# Headers only, for a host without libjpeg-dev; jconfig.h is written there for the host's libjpeg.so.62.
rsync -a "$JPEG_HEADERS/jpeglib.h" "$JPEG_HEADERS/jmorecfg.h" "$JPEG_HEADERS/jerror.h" "$HOST:$REMOTE/jpeg62/include/"

ssh "$HOST" bash -s -- "$REMOTE" <<'REMOTE_SCRIPT'
set -euo pipefail
cd ~/"$1"
uname -sm
if [ -e /usr/include/jpeglib.h ]; then
    JPEG_PREFIX=/usr
else
    # Debian's libjpeg62-turbo without its -dev package: the libjpeg 6.2 ABI, so build against 6.2 headers.
    # jpeg_CreateDecompress checks the version and the struct size, so a mismatch fails test_golden, never passes.
    JPEG_PREFIX=$PWD/jpeg62
    LIB=$(ls /usr/lib/*-linux-gnu/libjpeg.so.62 | head -1)
    ln -sf "$LIB" jpeg62/lib/libjpeg.so
    cat >jpeg62/include/jconfig.h <<'H'
#define JPEG_LIB_VERSION 62
#define LIBJPEG_TURBO_VERSION 2.1.5
#define LIBJPEG_TURBO_VERSION_NUMBER 2001005
#define C_ARITH_CODING_SUPPORTED 1
#define D_ARITH_CODING_SUPPORTED 1
#define MEM_SRCDST_SUPPORTED 1
#define WITH_SIMD 1
#ifndef BITS_IN_JSAMPLE
#define BITS_IN_JSAMPLE 8
#endif
H
fi
echo "== make -C boards/aig test (gcc, JPEG_PREFIX=$JPEG_PREFIX)"
gcc --version | head -1
make -C repo/boards/aig clean >/dev/null
make -C repo/boards/aig CC=gcc JPEG_PREFIX="$JPEG_PREFIX" test 2>&1 | grep -E '^(gcc|test_|FAIL|make)|error|warning'

echo "== python venv"
UV=~/.local/bin/uv
[ -x .venv/bin/python ] || "$UV" venv -q --python /usr/bin/python3 .venv
# requirements-dev.txt is uv export of the whole lock, so it holds every pin once.
PINS=$(grep -hE '^(numpy|opencv-python-headless|pytest|hypothesis)==' repo/requirements-dev.txt)
# shellcheck disable=SC2086
"$UV" pip install -q --python .venv/bin/python --offline $PINS 2>/dev/null ||
    "$UV" pip install -q --python .venv/bin/python $PINS
.venv/bin/python -c 'import sys, cv2, numpy; print("python", sys.version.split()[0], "opencv", cv2.__version__, "numpy", numpy.__version__)'

echo "== pytest tests/boards tests/parity/test_floor_parity.py"
# src on PYTHONPATH stands in for the Server venv's editable install: `python -m boards.d3g` children import topst_nav.
(cd repo && PYTHONPATH=src ../.venv/bin/python -m pytest -q -p no:cacheprovider tests/boards tests/parity/test_floor_parity.py)

echo "== D3-G zipapp against the Server's replies"
(cd repo && PYTHONPATH=src:. ../.venv/bin/python ../d3g_replies.py check ../d3g_expected.jsonl)
echo "boards_aarch64: ok"
REMOTE_SCRIPT
