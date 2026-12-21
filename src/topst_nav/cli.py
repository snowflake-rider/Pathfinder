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


def _launch_args(p: argparse.ArgumentParser) -> None:
    from .io import launch as L

    g = p.add_argument_group("board launch", "both board workers start over SSH at each start (Boards › Launch)")
    g.add_argument("--aig-ssh", default=L.AIG_TARGET, metavar="DEST", help="AI-G's SSH destination")
    g.add_argument("--d3-ssh", default=L.D3_TARGET, metavar="DEST", help="D3-G's SSH destination")
    g.add_argument("--pi160-addr", default=L.PI160_ADDRESS, help="the IPv4 address both boards dial back to")
    g.add_argument("--aig-worker", default=L.AIG_WORKER, help="the installed C worker's path on AI-G")
    g.add_argument("--reference", type=Path, default=Path(FLOOR_REFERENCE_PATH), help="R, bundled into the D3-G zipapp")
    g.add_argument("--ssh", default=L.SSH, help="the ssh executable")


def _launcher(args: argparse.Namespace):
    """Both SSH sessions; the zipapp is built now, with R as it is at this start."""
    from .io import launch as L

    return L.SshLauncher(
        [
            L.aig_launch(args.aig_ssh, args.pi160_addr, args.board_port, args.aig_worker),
            L.d3_launch(args.d3_ssh, args.pi160_addr, args.board_port, L.read_reference(args.reference)),
        ],
        ssh=args.ssh,
    )


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="topst", description="topst-rebuild Pi160 navigation worker")
    sub = p.add_subparsers(dest="command", required=True)

    live = sub.add_parser("run", help="the worker on Pi160: BEV-CAM, both boards, HTTP on 0.0.0.0")
    live.add_argument("--port", type=int, default=HTTP_PORT)
    live.add_argument("--aig-addr", required=True, help="AI-G's fixed address, the only one admitted as AI-G")
    live.add_argument("--d3-addr", required=True, help="D3-G's fixed address, the only one admitted as D3-G")
    live.add_argument("--board-port", type=int, default=BOARD_PORT)
    live.add_argument("--allow", action="append", default=[], help="a non-loopback source HTTP serves (the Server)")
    live.add_argument(
        "--nats", metavar="URL", help="start nats/publisher/ with this NATS URL (default: $TOPST_NATS_URL; dev only)"
    )
    _video_args(live)
    _launch_args(live)

    rep = sub.add_parser("replay", help="the worker on this Server with the fake camera and fake boards")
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
    from .io.nats import ENV_URL, ChildPublisher
    from .io.notify import Notifier
    from .io.runtime import Io, run

    # The unit's EnvironmentFile holds the URL, password included, so it never shows in the process list; the
    # publisher child gets it through its environment too. --nats is for dev, where the argv is no secret.
    nats_url = args.nats or os.environ.get(ENV_URL)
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
        publisher=ChildPublisher(nats_url) if nats_url else None,
        launcher=_launcher(args),
    )
    return run(io)


FIRST_FRAME_TIMEOUT_S = 5.0  # calibrate: FFmpeg start to the first BEV-CAM frame; later frames get frame_fresh_ms


class _CalibrateRefused(Exception):
    """Calibrate stops before core.floor.calibrate; reason is the name stderr shows."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason, self.detail = reason, detail


def _calibrate(out: Path) -> int:
    """30 BEV-CAM frames through io/capture and decode_strict into core.floor.calibrate; no AI-G check.

    Every refusal is exit 1 and one stderr line, `calibrate refused: <REASON>: <detail>`, with R left as it was:
    TIMEOUT (no first frame in FIRST_FRAME_TIMEOUT_S, or no next frame in frame_fresh_ms), CAPTURE (io/capture
    failed), TRUNCATED or JOINED (decode_strict rejected a frame), or a core.floor CalibrationRefusal.
    """
    from .core.budgets import DEFAULT_BUDGETS
    from .core.floor import CALIBRATION_FRAMES, Refused, calibrate
    from .core.frame import decode_strict
    from .core.ids import FrameKey
    from .core.replies import Reject
    from .io.capture import CaptureError, FfmpegCamera
    from .io.runtime import new_session

    async def grab() -> list[tuple[bytes, int]]:
        camera, frames = FfmpegCamera(), []
        stream = camera.jpegs()
        try:
            while len(frames) < CALIBRATION_FRAMES:
                fresh_ms = DEFAULT_BUDGETS.frame_fresh_ms
                if frames:
                    deadline, missed = fresh_ms / 1000, f"frame within {fresh_ms} ms after frame {len(frames) - 1}"
                else:
                    deadline, missed = FIRST_FRAME_TIMEOUT_S, f"first frame within {FIRST_FRAME_TIMEOUT_S:g} s"
                try:
                    async with asyncio.timeout(deadline):
                        frames.append(await anext(stream))
                except StopAsyncIteration:
                    break
                except TimeoutError:
                    raise _CalibrateRefused("TIMEOUT", f"no {missed}") from None
                except (CaptureError, OSError) as e:
                    raise _CalibrateRefused("CAPTURE", str(e)) from None
        finally:
            await stream.aclose()
            await camera.close()
        return frames

    try:
        session, images = new_session(), []
        for seq, (jpeg, captured_ns) in enumerate(asyncio.run(grab())):
            frame = decode_strict(jpeg, FrameKey(session, seq), captured_ns)
            if isinstance(frame, Reject):
                raise _CalibrateRefused(frame.reason.value, f"frame {seq}: {frame.detail}")
            images.append(frame.pixels)
        result = calibrate(tuple(images))
        if isinstance(result, Refused):
            raise _CalibrateRefused(result.reason.value, result.detail)
    except _CalibrateRefused as refused:
        print(f"calibrate refused: {refused.reason}: {refused.detail}", file=sys.stderr)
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
        from .io.runtime import EXIT_CRASH

        try:
            return _live(args)  # io/runtime maps its own crashes to EXIT_CRASH; this catches the ones before it
        except Exception:
            logging.getLogger(__name__).exception("worker crashed before the runtime started")
            return EXIT_CRASH
    return _calibrate(args.out)
