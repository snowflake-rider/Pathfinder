"""D3-G floor worker (design doc: Boards › D3-G worker, Boards › Exchange).

One connection to Pi160's board port. Each request is the !II header (seq, length) and the JPEG; each reply is
one JSON line. With no reference loaded every reply is reject=NO_REFERENCE with both lists empty.
"""

from __future__ import annotations

import json
import socket
import struct
import zlib
from typing import BinaryIO

import cv2
import numpy as np

from topst_nav.core import floor
from topst_nav.core import protocol as P
from topst_nav.core.replies import Rect


def reply(seq: int, jpeg: bytes, ref: floor.FloorReference | None) -> bytes:
    """The reply line for one request. Raises ValueError on a JPEG Pi160 would never send."""
    crc = zlib.crc32(jpeg)
    if ref is None:
        return _line(seq, crc, P.D3_REJECT_NO_REFERENCE, (), ())
    image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), P.DECODE_FLAGS)
    if image is None or image.shape != (P.FRAME_HEIGHT, P.FRAME_WIDTH, 3):
        raise ValueError(f"seq {seq}: JPEG does not decode to {P.FRAME_WIDTH}x{P.FRAME_HEIGHT} BGR")
    result = floor.observe_floor(image, ref)
    return _line(seq, crc, None, _capped(result.frame_regions), _capped(result.reference_regions))


def serve(stream: BinaryIO, send, ref: floor.FloorReference | None) -> None:
    """Answer requests until a clean EOF between requests. Raises ValueError on a bad header or a cut-off JPEG."""
    while header := stream.read(P.HEADER_SIZE):
        if len(header) != P.HEADER_SIZE:
            raise ValueError(f"header cut off after {len(header)} bytes")
        seq, length = struct.unpack(P.HEADER_FORMAT, header)
        if not 0 < length <= P.MAX_JPEG:
            raise ValueError(f"seq {seq}: length {length} outside 1..{P.MAX_JPEG}")
        jpeg = stream.read(length)
        if len(jpeg) != length:
            raise ValueError(f"seq {seq}: JPEG cut off at {len(jpeg)} of {length} bytes")
        send(reply(seq, jpeg, ref))


def run(host: str, port: int, ref: floor.FloorReference | None) -> None:
    """Connect back to Pi160 and serve until it closes the connection (Boards › Launch)."""
    cv2.setNumThreads(2)
    with socket.create_connection((host, port), timeout=5) as conn:
        conn.settimeout(None)
        with conn.makefile("rb") as stream:
            serve(stream, conn.sendall, ref)


def _capped(regions: tuple[Rect, ...]) -> list[list[int]]:
    """At most MAX_D3_REGIONS rects. Past the limit, one rect that covers them all: it only adds obstacle space."""
    rects = [[r.x1, r.y1, r.x2, r.y2] for r in regions]
    if len(rects) <= P.MAX_D3_REGIONS:
        return rects
    x1, y1, x2, y2 = zip(*rects)
    return [[min(x1), min(y1), max(x2), max(y2)]]


def _line(seq: int, crc: int, reject: str | None, frame_regions, reference_regions) -> bytes:
    body = dict(seq=seq, crc=crc, reject=reject, frame_regions=list(frame_regions), reference_regions=list(reference_regions))
    assert tuple(body) == P.D3_REPLY_KEYS
    return (json.dumps(body) + "\n").encode()
