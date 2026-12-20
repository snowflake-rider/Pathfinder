# OWNER: P0
"""Session and frame identity (design doc: Pi160 › Core › Types, Session)."""

from dataclasses import dataclass
from typing import NewType

from .protocol import MAX_SEQ

# Random 128-bit hex, minted by the worker's shell at each process start and nowhere else; never replayed.
SessionId = NewType("SessionId", str)
SESSION_ID_HEX_LEN = 32
_HEX = frozenset("0123456789abcdef")


def parse_session_id(raw: str) -> SessionId:
    """Accept exactly 32 lowercase hex digits (what secrets.token_hex(16) mints); raise ValueError otherwise."""
    if type(raw) is not str or len(raw) != SESSION_ID_HEX_LEN or not _HEX.issuperset(raw):
        raise ValueError(f"session id must be {SESSION_ID_HEX_LEN} lowercase hex digits, got {raw!r}")
    return SessionId(raw)


@dataclass(frozen=True)
class FrameKey:
    session: SessionId
    seq: int  # starts at 0 in each worker process and rises for its life; the board wire carries seq alone

    def __post_init__(self) -> None:
        if type(self.seq) is not int or not 0 <= self.seq <= MAX_SEQ:
            raise ValueError(f"seq must be an int in [0, {MAX_SEQ}], got {self.seq!r}")
