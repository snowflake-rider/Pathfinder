# OWNER: P0
"""Shared test setup: fixture paths, the golden frame, and one Hypothesis profile for every property test."""

import struct
import zlib
from pathlib import Path

import cv2
import numpy as np
import pytest
from hypothesis import HealthCheck, settings

from topst_nav.core import protocol as P
from topst_nav.core.frame import Frame
from topst_nav.core.ids import FrameKey, SessionId, parse_session_id

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures"
WIRE = FIXTURES / "wire"
VIEW = FIXTURES / "view"

SESSION = parse_session_id("3f2a9c4e8b1d4f6a9e0c7b5d2a1f8e63")  # the session in tests/fixtures/view/*.json

settings.register_profile("topst", deadline=None, suppress_health_check=[HealthCheck.too_slow])
settings.load_profile("topst")


def split_request(raw: bytes) -> tuple[int, bytes]:
    """(seq, jpeg) from one board request; the length must match and fit MAX_JPEG."""
    seq, length = struct.unpack(P.HEADER_FORMAT, raw[: P.HEADER_SIZE])
    jpeg = raw[P.HEADER_SIZE :]
    assert 0 < length <= P.MAX_JPEG and len(jpeg) == length
    return seq, jpeg


def frame_from_jpeg(jpeg: bytes, key: FrameKey, captured_ns: int = 0) -> Frame:
    """A Frame decoded the way Pi160 decodes it, pixels read-only. No strict checks: that is decode_strict's job."""
    pixels = cv2.imdecode(np.frombuffer(jpeg, np.uint8), P.DECODE_FLAGS)
    pixels.setflags(write=False)
    return Frame(key=key, captured_ns=captured_ns, jpeg=jpeg, crc32=zlib.crc32(jpeg), pixels=pixels)


@pytest.fixture(scope="session")
def session_id() -> SessionId:
    return SESSION


@pytest.fixture(scope="session")
def golden_request() -> tuple[int, bytes]:
    """(seq, jpeg) of tests/fixtures/wire/aig_request.bin: the bytes both boards get."""
    return split_request((WIRE / "aig_request.bin").read_bytes())


@pytest.fixture(scope="session")
def golden_frame(golden_request) -> Frame:
    """The frame every wire reply fixture answers: its seq and crc match them."""
    seq, jpeg = golden_request
    return frame_from_jpeg(jpeg, FrameKey(SESSION, seq))
