"""Run the D3-G worker: python -m boards.d3g, or the zipapp build_zipapp.py makes (its reference rides inside)."""

from __future__ import annotations

import argparse
from importlib import resources
from pathlib import Path

from topst_nav.core import protocol as P
from topst_nav.core.floor import FloorReference

from boards.d3g import worker

PI160_HOST = "192.168.0.50"  # topst-mini camera/aig_relay.py:13; the board port listens there
BUNDLED_REFERENCE = "floor-reference.bin"  # build_zipapp.py puts R here, next to this file, inside the zipapp


def bundled_reference() -> FloorReference | None:
    """R from inside the zipapp, or None when the archive carries none (every reply is then NO_REFERENCE)."""
    try:
        raw = resources.files("boards.d3g").joinpath(BUNDLED_REFERENCE).read_bytes()
    except (FileNotFoundError, NotADirectoryError):
        return None
    return FloorReference.from_bytes(raw)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="d3g", description=__doc__)
    parser.add_argument("--host", default=PI160_HOST)
    parser.add_argument("--port", type=int, default=P.BOARD_PORT)
    parser.add_argument("--reference", type=Path, help="R file; default: the one bundled in the zipapp")
    args = parser.parse_args(argv)
    ref = FloorReference.from_bytes(args.reference.read_bytes()) if args.reference else bundled_reference()
    worker.run(args.host, args.port, ref)


if __name__ == "__main__":
    main()
