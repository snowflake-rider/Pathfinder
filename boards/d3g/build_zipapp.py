"""Build the D3-G zipapp from core/, boards/d3g/ and R (design doc: Boards › Launch).

    uv run python -I boards/d3g/build_zipapp.py --out d3g.pyz [--reference floor-reference.bin]

The archive is deterministic: the same sources and R give the same bytes. Run it with `python3 d3g.pyz --host ...`.
"""

from __future__ import annotations

import argparse
import io
import zipfile
from pathlib import Path

from topst_nav.core.floor import FloorReference

REPO = Path(__file__).resolve().parents[2]
CORE = REPO / "src" / "topst_nav" / "core"
D3G = REPO / "boards" / "d3g"
WORKER_FILES = ("worker.py", "__main__.py")
REFERENCE_NAME = "boards/d3g/floor-reference.bin"  # __main__.BUNDLED_REFERENCE, beside __main__.py in the archive
ENTRY = b"from boards.d3g.__main__ import main\n\nmain()\n"
_STAMP = (2026, 1, 1, 0, 0, 0)


def entries(reference: bytes | None) -> list[tuple[str, bytes]]:
    """(archive name, bytes) in archive order. Packages get empty __init__.py files inside the archive only."""
    files = [("__main__.py", ENTRY), ("topst_nav/__init__.py", b""), ("boards/__init__.py", b""), ("boards/d3g/__init__.py", b"")]
    files += [(f"topst_nav/core/{p.name}", p.read_bytes()) for p in sorted(CORE.glob("*.py"))]
    files += [(f"boards/d3g/{name}", (D3G / name).read_bytes()) for name in WORKER_FILES]
    if reference is not None:
        files.append((REFERENCE_NAME, reference))
    return files


def build_bytes(reference: bytes | None) -> bytes:
    """The zipapp's bytes, for the worker to send over SSH stdin."""
    out = io.BytesIO()
    out.write(b"#!/usr/bin/env python3\n")  # before the archive, as zipapp does, so the offsets count it
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries(reference):
            info = zipfile.ZipInfo(name, _STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    return out.getvalue()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--reference", type=Path, help="R file (FloorReference.to_bytes); none: replies NO_REFERENCE")
    args = parser.parse_args(argv)
    reference = args.reference.read_bytes() if args.reference else None
    if reference is not None:
        FloorReference.from_bytes(reference)  # refuse a file the board would refuse at start
    args.out.write_bytes(build_bytes(reference))


if __name__ == "__main__":
    main()
