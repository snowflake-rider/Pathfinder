# OWNER: P4
"""The SSH launch of both board workers (design doc: Boards › Launch; Pi160 › Service › Children).

At each start the worker opens the board listener, then starts one SSH session per board as a long-lived child.
AI-G runs its installed C executable; D3-G gets the zipapp built here from core/, boards/d3g/ and R, sent down
SSH stdin, which is then closed. Both dial back to BOARD_PORT. An SSH session that exits on its own is the crash
path; on worker exit the board connections close first, so each board sees EOF and its session ends, and any
session still running is terminated.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import shlex
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..core.floor import FloorReference
from ..core.state import Board

log = logging.getLogger(__name__)

# topst-mini grid-navigation/live/boards.py: the SSH targets and options, ported as they were.
AIG_TARGET = "topst@topst-ai-g"
D3_TARGET = "topst@topst-d3-g"
SSH = "ssh"
SSH_OPTIONS = (
    "-T",
    "-oBatchMode=yes",
    "-oStrictHostKeyChecking=yes",
    "-oConnectTimeout=6",
    "-oServerAliveInterval=5",
    "-oServerAliveCountMax=2",
)
PI160_ADDRESS = "192.168.0.50"  # the address both boards dial; boards/d3g/__main__.PI160_HOST, topst-mini aig_relay.py
AIG_WORKER = "./aig_worker"  # `make -C boards/aig board`, installed in the SSH user's home (topst-mini: ./worker)
D3_PYTHON = "python3"
# topst-mini live/boards.py BOOT: Python cannot run a zip from stdin, so the zipapp is read to EOF into a private
# temporary .pyz, run from there, and removed when the worker returns.
D3_BOOT = """
import runpy, sys, tempfile
with tempfile.NamedTemporaryFile(suffix='.pyz') as app:
    app.write(sys.stdin.buffer.read())
    app.flush()
    runpy.run_path(app.name, run_name='__main__')
"""

# AI-G loads YOLOv8s in a few seconds. Under WatchdogSec=10, so a board that never dials back stops the worker
# with its own reason in the journal before the watchdog does.
BOARD_CONNECT_DEADLINE_S = 8.0
SSH_CLOSE_GRACE_S = 2.0  # after the board connections close, each board sees EOF and its session ends on its own
SSH_KILL_GRACE_S = 1.0  # after SIGTERM, before SIGKILL
STDERR_AFTER_EXIT_S = 1.0  # read what is left of a session's output after it exits

REPO = Path(__file__).resolve().parents[3]
BUILD_ZIPAPP = REPO / "boards" / "d3g" / "build_zipapp.py"

OnExit = Callable[[str], None]


@dataclass(frozen=True)
class BoardLaunch:
    """One board's SSH session: the remote command, and the bytes for its stdin (closed after), if any."""

    board: Board
    target: str
    remote: tuple[str, ...]
    payload: bytes | None = None

    def argv(self, ssh: str = SSH) -> list[str]:
        return [ssh, *SSH_OPTIONS, "--", self.target, "exec " + shlex.join(self.remote)]


def aig_launch(target: str, pi160: str, port: int, worker: str = AIG_WORKER) -> BoardLaunch:
    return BoardLaunch("aig", target, (worker, pi160, str(port)))


def d3_launch(target: str, pi160: str, port: int, reference: bytes | None, python: str = D3_PYTHON) -> BoardLaunch:
    remote = (python, "-I", "-c", D3_BOOT, "--host", pi160, "--port", str(port))
    return BoardLaunch("d3", target, remote, payload=build_zipapp(reference))


def build_zipapp(reference: bytes | None) -> bytes:
    """boards/d3g/build_zipapp.build_bytes, loaded by path: `boards` is not on sys.path under `python -I -m`."""
    spec = importlib.util.spec_from_file_location("topst_d3g_build_zipapp", BUILD_ZIPAPP)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(f"no D3-G zipapp builder at {BUILD_ZIPAPP}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.build_bytes(reference)


def read_reference(path: Path) -> bytes | None:
    """R for the zipapp. No file, or one the board would refuse: none, so every D3-G reply is NO_REFERENCE."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        log.warning("no floor reference at %s: every D3-G reply is NO_REFERENCE", path)
        return None
    try:
        FloorReference.from_bytes(raw)
    except ValueError as error:
        log.error("floor reference %s refused (%s): every D3-G reply is NO_REFERENCE", path, error)
        return None
    return raw


@dataclass
class _Child:
    launch: BoardLaunch
    proc: asyncio.subprocess.Process
    tasks: tuple[asyncio.Task[None], ...] = ()


class SshLauncher:
    """Starts one SSH session per BoardLaunch and watches it until close()."""

    def __init__(self, launches: Sequence[BoardLaunch], ssh: str = SSH) -> None:
        self.launches, self.ssh = tuple(launches), ssh
        self._children: list[_Child] = []
        self._closing = False

    @property
    def pids(self) -> dict[Board, int]:
        return {c.launch.board: c.proc.pid for c in self._children}

    @property
    def statuses(self) -> dict[Board, int | None]:
        return {c.launch.board: c.proc.returncode for c in self._children}

    async def start(self, on_exit: OnExit) -> None:
        """Start every session; one that cannot start, or later exits on its own, calls on_exit once."""
        for launch in self.launches:
            try:
                proc = await asyncio.create_subprocess_exec(
                    *launch.argv(self.ssh),
                    stdin=asyncio.subprocess.PIPE if launch.payload is not None else asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
            except OSError as error:
                on_exit(f"{launch.board} ssh did not start: {error}")
                return
            child = _Child(launch, proc)
            child.tasks = (asyncio.create_task(self._watch(child, on_exit)),)
            if launch.payload is not None:
                child.tasks += (asyncio.create_task(self._send(proc, launch.payload)),)
            self._children.append(child)
            log.info("%s: ssh %s started, pid %d", launch.board, launch.target, proc.pid)

    @staticmethod
    async def _send(proc: asyncio.subprocess.Process, payload: bytes) -> None:
        assert proc.stdin is not None
        try:
            proc.stdin.write(payload)
            await proc.stdin.drain()
            proc.stdin.close()
        except (BrokenPipeError, ConnectionResetError):
            pass  # the session ended first; _watch reports it

    async def _watch(self, child: _Child, on_exit: OnExit) -> None:
        board, proc = child.launch.board, child.proc
        output = asyncio.create_task(self._log_output(board, proc))
        status = await proc.wait()
        try:
            await asyncio.wait_for(asyncio.shield(output), STDERR_AFTER_EXIT_S)
        except TimeoutError:
            output.cancel()
        if not self._closing:
            on_exit(f"{board} ssh exited {status}")

    @staticmethod
    async def _log_output(board: Board, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout is not None
        while line := await proc.stdout.readline():
            log.info("%s: %s", board, line.decode(errors="replace").rstrip())

    async def close(self) -> None:
        """Call after the board connections close. Waits for each session to end, then terminates the rest."""
        self._closing = True
        left = await _wait([c.proc for c in self._children], SSH_CLOSE_GRACE_S)
        if left:
            log.warning("ssh pids %s still running after the board connections closed: SIGTERM", [p.pid for p in left])
            for p in left:
                _signal(p.terminate)
            left = await _wait(left, SSH_KILL_GRACE_S)
        for p in left:
            _signal(p.kill)
        await _wait(left, None)
        for child in self._children:
            for task in child.tasks:
                if not task.done():
                    task.cancel()
        await asyncio.gather(*(t for c in self._children for t in c.tasks), return_exceptions=True)


async def _wait(procs: list[asyncio.subprocess.Process], grace: float | None) -> list[asyncio.subprocess.Process]:
    """Wait up to grace seconds for procs to exit; return those still running."""
    running = [p for p in procs if p.returncode is None]
    if running:
        try:
            await asyncio.wait_for(asyncio.gather(*(p.wait() for p in running)), grace)
        except TimeoutError:
            pass
    return [p for p in running if p.returncode is None]


def _signal(send: Callable[[], None]) -> None:
    try:
        send()
    except ProcessLookupError:
        pass  # exited between the check and the signal
