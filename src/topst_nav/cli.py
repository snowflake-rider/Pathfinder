# OWNER: P4
"""`python -m topst_nav run | replay | calibrate` (design doc: Pi160 › Worker, Service; Floor detection)."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from .core.protocol import BOARD_PORT, FLOOR_REFERENCE_PATH, HTTP_PORT, REPLAY_HTTP_PORT
from .replay.scenarios import DEFAULT_SCENARIO, Scenario

DEFAULT_BROADCAST = "bev-01"  # the NATS node id; the viewer's TOPST_BROADCAST must match


def _video_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--video", metavar="URL", help="publish the MoQ video track to this relay URL")
    p.add_argument("--broadcast", default=DEFAULT_BROADCAST, help="MoQ broadcast name (viewer: TOPST_BROADCAST)")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="topst", description="topst-rebuild Pi160 navigation worker")
    sub = p.add_subparsers(dest="command", required=True)

    live = sub.add_parser("run", help="the worker on Pi160: BEV-CAM, both boards, HTTP on 0.0.0.0")
    live.add_argument("--port", type=int, default=HTTP_PORT)
    live.add_argument("--aig-addr", required=True, help="AI-G's fixed address, the only one admitted as AI-G")
    live.add_argument("--d3-addr", required=True, help="D3-G's fixed address, the only one admitted as D3-G")
    live.add_argument("--board-port", type=int, default=BOARD_PORT)
    live.add_argument("--allow", action="append", default=[], help="a non-loopback source HTTP serves (the Mac)")
    live.add_argument("--nats", metavar="URL", help="start nats/publisher/ with this NATS URL")
    _video_args(live)

    rep = sub.add_parser("replay", help="the worker on this Mac with the fake camera and fake boards")
    rep.add_argument("--port", type=int, default=REPLAY_HTTP_PORT)
    rep.add_argument("--scenario", choices=[s.value for s in Scenario], default=DEFAULT_SCENARIO.value)
    rep.add_argument("--nats", metavar="URL", help="start the real nats/publisher/ instead of the recording fake")
    _video_args(rep)

    cal = sub.add_parser("calibrate", help="write the empty-floor reference from BEV-CAM; run with the worker stopped")
    cal.add_argument("--out", type=Path, default=Path(FLOOR_REFERENCE_PATH))
    return p


def _live(args: argparse.Namespace) -> int:
    from .io.boards import TcpBoards
    from .io.capture import FfmpegCamera
    from .io.http import ViewServer
    from .io.nats import ChildPublisher
    from .io.notify import Notifier
    from .io.runtime import Io, run

    video = None
    if args.video:
        from .io.video import MoqVideo

        video = MoqVideo(args.video, args.broadcast)
    io = Io(
        camera=FfmpegCamera(),
        boards=TcpBoards({"aig": args.aig_addr, "d3": args.d3_addr}, port=args.board_port),
        http=ViewServer("0.0.0.0", args.port, allow=frozenset(args.allow)),
        notify=Notifier(),
        video=video,
        publisher=ChildPublisher(args.nats) if args.nats else None,
    )
    return run(io)


def _calibrate(out: Path) -> int:
    """30 BEV-CAM frames through io/capture into core.floor.calibrate; no AI-G check."""
    import cv2
    import numpy as np

    from .core.floor import CALIBRATION_FRAMES, Refused, calibrate
    from .core.protocol import DECODE_FLAGS
    from .io.capture import FfmpegCamera

    async def grab() -> list[bytes]:
        camera, jpegs = FfmpegCamera(), []
        try:
            async for jpeg, _ in camera.jpegs():
                jpegs.append(jpeg)
                if len(jpegs) == CALIBRATION_FRAMES:
                    break
        finally:
            await camera.close()
        return jpegs

    images = []
    for jpeg in asyncio.run(grab()):
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), DECODE_FLAGS)
        if image is not None:
            images.append(image)
    result = calibrate(tuple(images))
    if isinstance(result, Refused):
        print(f"calibrate refused: {result.reason.value}: {result.detail}", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_bytes(result.to_bytes())
    os.replace(tmp, out)
    print(f"wrote {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.command == "replay":
        from .replay.run import replay

        return replay(Scenario(args.scenario), args.port, nats=args.nats, video=args.video, broadcast=args.broadcast)
    if args.command == "run":
        return _live(args)
    return _calibrate(args.out)
