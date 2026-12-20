# OWNER: P4
"""The board exchange on Pi160 (design doc: Boards › Exchange, Launch; Pi160 › Worker › The I/O shell).

Both boards connect back to BOARD_PORT and are admitted by fixed address. Each request is the 8-byte
header and the JPEG; each reply is one JSON line, turned into BoardReplied and nothing more: step()
parses it and decides timeouts on Tick. A board connection that closes is the crash path.
"""

from __future__ import annotations

import asyncio
import json
import struct
from collections.abc import Callable
from typing import Protocol

from ..core.protocol import BOARD_PORT, HEADER_FORMAT, HEADER_SIZE, MAX_JPEG, MAX_SEQ
from ..core.state import Board, BoardReplied

BOARDS: tuple[Board, Board] = ("aig", "d3")
MAX_REPLY_LINE = 1 << 20

OnReply = Callable[[BoardReplied], None]
OnLost = Callable[[str], None]


def encode_request(seq: int, jpeg: bytes) -> bytes:
    """The same bytes go to both boards: seq and length as u32 big-endian, then the JPEG unchanged."""
    if not 0 < len(jpeg) <= MAX_JPEG:
        raise ValueError(f"JPEG length {len(jpeg)} outside (0, {MAX_JPEG}]")
    if not 0 <= seq <= MAX_SEQ:
        raise ValueError(f"seq {seq} is not a u32")
    out = struct.pack(HEADER_FORMAT, seq, len(jpeg)) + jpeg
    assert len(out) == HEADER_SIZE + len(jpeg)
    return out


def reply_event(board: Board, line: bytes, last_sent: int | None) -> BoardReplied:
    """One reply line as read. Its seq comes from the line; a line with no readable u32 seq answers the one
    request this board has in flight, so step() parses it and rejects it (Boards: one request in flight)."""
    raw = line[:-1] if line.endswith(b"\n") else line
    seq: int | None = None
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict) and type(obj.get("seq")) is int and 0 <= obj["seq"] <= MAX_SEQ:
            seq = obj["seq"]
    except ValueError:
        pass
    if seq is None:
        seq = 0 if last_sent is None else last_sent
    return BoardReplied(board=board, seq=seq, raw=raw)


class Boards(Protocol):
    """The worker's side of both boards. replay/boards.py fakes it with no TCP."""

    async def open(self, on_reply: OnReply, on_lost: OnLost) -> None:
        """Start listening; replies and a lost board come back through the callbacks, on the loop."""

    async def connected(self) -> None:
        """Return once both boards are connected."""

    def send(self, seq: int, jpeg: bytes) -> None:
        """Send one frame to both boards; never blocks the loop."""

    async def close(self) -> None: ...


class TcpBoards:
    """Listens on BOARD_PORT; AI-G and D3-G are admitted only from their fixed addresses."""

    def __init__(self, addresses: dict[Board, str], host: str | list[str] = "0.0.0.0", port: int = BOARD_PORT) -> None:
        if set(addresses) != set(BOARDS):
            raise ValueError(f"need an address for each of {BOARDS}, got {sorted(addresses)}")
        self._by_addr = {addr: board for board, addr in addresses.items()}
        self._host, self._port = host, port
        self._writers: dict[Board, asyncio.StreamWriter] = {}
        self._last_sent: dict[Board, int | None] = {b: None for b in BOARDS}
        self._both = asyncio.Event()
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self._closing = False

    @property
    def port(self) -> int:
        assert self._server is not None
        return self._server.sockets[0].getsockname()[1]

    async def open(self, on_reply: OnReply, on_lost: OnLost) -> None:
        self._on_reply, self._on_lost = on_reply, on_lost
        self._server = await asyncio.start_server(self._admit, self._host, self._port, limit=MAX_REPLY_LINE)

    async def _admit(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")[0]
        board = self._by_addr.get(peer)
        if board is None or board in self._writers or self._closing:
            writer.close()  # not a board's fixed address, or that board is already connected
            return
        self._writers[board] = writer
        if len(self._writers) == len(BOARDS):
            self._both.set()
        task = asyncio.current_task()
        assert task is not None
        self._tasks.add(task)  # type: ignore[arg-type]
        try:
            while line := await reader.readline():
                self._on_reply(reply_event(board, line, self._last_sent[board]))
            reason = f"{board} closed its connection"
        except (ConnectionError, ValueError, asyncio.LimitOverrunError) as error:
            reason = f"{board} connection failed: {error!r}"
        except asyncio.CancelledError:
            return
        finally:
            self._tasks.discard(task)  # type: ignore[arg-type]
        if not self._closing:
            self._on_lost(reason)

    async def connected(self) -> None:
        await self._both.wait()

    def send(self, seq: int, jpeg: bytes) -> None:
        request = encode_request(seq, jpeg)
        for board in BOARDS:
            self._writers[board].write(request)
            self._last_sent[board] = seq

    async def close(self) -> None:
        self._closing = True
        for writer in self._writers.values():
            writer.close()
        if self._server is not None:
            self._server.close()
        for task in list(self._tasks):
            task.cancel()
