# OWNER: P4
"""Fake NATS publisher for replay: records each stdin frame io/nats writes, as the C child would read it."""

from __future__ import annotations

import asyncio
import struct
from collections.abc import Callable

from ..io.nats import LEN_BYTES, PUB_EXIT_OK


class RecordingPublisher:
    def __init__(self) -> None:
        self.stdin = bytearray()
        self.closed = False
        self.killed = False
        self._on_exit: Callable[[int], None] | None = None

    async def start(self, on_exit: Callable[[int], None]) -> None:
        self._on_exit = on_exit

    def write(self, data: bytes) -> None:
        assert not self.closed, "write after stdin closed"
        self.stdin.extend(data)

    async def close(self) -> int:
        self.closed = True
        return PUB_EXIT_OK

    def kill(self) -> None:
        self.killed = True

    def exit_on_its_own(self, status: int) -> None:
        """What the C child exiting with stdin still open looks like to the worker."""
        assert self._on_exit is not None
        asyncio.get_running_loop().call_soon(self._on_exit, status)

    @property
    def frames(self) -> list[bytes]:
        """The GridState bytes of each length-prefixed frame on stdin."""
        out, buf = [], bytes(self.stdin)
        while buf:
            (length,) = struct.unpack("!I", buf[:LEN_BYTES])
            out.append(buf[LEN_BYTES : LEN_BYTES + length])
            buf = buf[LEN_BYTES + length :]
        return out
