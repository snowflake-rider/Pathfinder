# OWNER: P0
"""Write the board wire golden bytes in this folder. Rerun: uv run python -I tests/fixtures/wire/make_wire.py

aig_request.bin           the request both boards get: !II header (seq, length), then the JPEG
aig_boxes_mixed.json      a mixed-class detector result in frame pixels, the C filter test's input
aig_reply_golden.jsonl    the AI-G C worker's line for it: class 1 only, timings zeroed, phase1_worker.c printf
d3_reply_ok.jsonl         a valid D3-G line with both lists
d3_reply_no_reference.jsonl  reject=NO_REFERENCE, both lists empty
d3_reply_bad_schema.jsonl one schema-breaking D3-G line per row (BAD_SCHEMA_CASES order); each must be Reject(SCHEMA)
"""

import json
import struct
import zlib
from pathlib import Path

import cv2
import numpy as np

from topst_nav.core import protocol as P

HERE = Path(__file__).resolve().parent

SEQ = 7
WALL = (0, 300, 639, 345)  # a dark wall band across the frame, inclusive
BLOCK = (500, 100, 535, 143)  # a 36x44 dark box only the reference finds
MIXED = [  # [cls, score, x1, y1, x2, y2]; scores and coords exact in %.4f / %.1f
    [1, 0.875, 100.0, 120.0, 180.0, 300.0],
    [3, 0.75, 300.0, 200.0, 360.0, 260.0],
    [1, 0.625, 400.5, 60.0, 452.0, 210.5],
    [62, 0.5, 10.0, 10.0, 50.0, 40.0],
]
BAD_SCHEMA_CASES = (
    "code_with_regions",
    "wire_empty",
    "unknown_code",
    "missing_key",
    "short_rect",
    "float_coord",
    "out_of_frame",
    "unordered_rect",
    "too_many_regions",
)


def frame_jpeg() -> bytes:
    image = np.full((P.FRAME_HEIGHT, P.FRAME_WIDTH, 3), 150, np.uint8)
    x1, y1, x2, y2 = WALL
    image[y1 : y2 + 1, x1 : x2 + 1] = 40
    x1, y1, x2, y2 = BLOCK
    image[y1 : y2 + 1, x1 : x2 + 1] = 90
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert ok
    return buf.tobytes()


def aig_line(seq: int, crc: int, boxes: list) -> bytes:
    head = f'{{"seq":{seq},"crc":{crc},"prep":{0:.4f},"npu":{0:.4f},"post":{0:.4f},"work":{0:.4f},"boxes":['
    body = ",".join(f"[{c:d},{s:.4f},{a:.1f},{b:.1f},{d:.1f},{e:.1f}]" for c, s, a, b, d, e in boxes)
    return (head + body + "]}\n").encode()


def d3_line(**reply) -> bytes:
    return (json.dumps(reply) + "\n").encode()


def main() -> None:
    jpeg = frame_jpeg()
    assert 0 < len(jpeg) <= P.MAX_JPEG
    crc = zlib.crc32(jpeg)
    (HERE / "aig_request.bin").write_bytes(struct.pack(P.HEADER_FORMAT, SEQ, len(jpeg)) + jpeg)
    (HERE / "aig_boxes_mixed.json").write_text(json.dumps({"seq": SEQ, "crc": crc, "boxes": MIXED}, indent=1) + "\n")
    people = [b for b in MIXED if b[0] == P.PERSON_CLASS]
    (HERE / "aig_reply_golden.jsonl").write_bytes(aig_line(SEQ, crc, people))

    ok = dict(seq=SEQ, crc=crc, reject=None, frame_regions=[list(WALL)], reference_regions=[list(BLOCK)])
    (HERE / "d3_reply_ok.jsonl").write_bytes(d3_line(**ok))
    none = dict(seq=SEQ, crc=crc, reject=P.D3_REJECT_NO_REFERENCE, frame_regions=[], reference_regions=[])
    (HERE / "d3_reply_no_reference.jsonl").write_bytes(d3_line(**none))

    bad = {
        "code_with_regions": {**none, "frame_regions": [list(WALL)]},
        "wire_empty": {**none, "reject": "EMPTY"},
        "unknown_code": {**none, "reject": "NO_FLOOR"},
        "missing_key": {k: v for k, v in ok.items() if k != "reference_regions"},
        "short_rect": {**ok, "frame_regions": [[0, 300, 639]]},
        "float_coord": {**ok, "frame_regions": [[0.0, 300, 639, 345]]},
        "out_of_frame": {**ok, "frame_regions": [[0, 300, P.FRAME_WIDTH, 345]]},
        "unordered_rect": {**ok, "frame_regions": [[639, 300, 0, 345]]},
        "too_many_regions": {**ok, "frame_regions": [list(WALL)] * (P.MAX_D3_REGIONS + 1)},
    }
    assert tuple(bad) == BAD_SCHEMA_CASES
    (HERE / "d3_reply_bad_schema.jsonl").write_bytes(b"".join(d3_line(**r) for r in bad.values()))


if __name__ == "__main__":
    main()
