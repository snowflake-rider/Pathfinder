# OWNER: P0
"""Board wire constants and the Pi160 HTTP contract (design doc: Boards › Protocol module).

Every name in SHARED_WITH_C is also `#define TOPST_<name>` in protocol/topst_protocol.h with the same
value; tests/test_contracts.py checks the two files against each other, and nothing else defines them.
"""

# ---- Board request: 8-byte header, then the JPEG (topst-mini live/d3_worker.py:38, phase1_worker.c:95).
HEADER_FORMAT = "!II"  # seq (u32 BE), length (u32 BE)
HEADER_SIZE = 8
MAX_JPEG = 1 << 20  # 0 < length <= MAX_JPEG
MAX_SEQ = 0xFFFFFFFF  # seq is a u32 on the wire

# ---- Frame geometry: BEV-CAM JPEG scan coordinates.
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
FRAME_SHAPE = (FRAME_HEIGHT, FRAME_WIDTH, 3)  # BGR uint8, as cv2.imdecode with DECODE_FLAGS gives it

# ---- AI-G reply: one JSON line {"seq","crc","prep","npu","post","work","boxes":[[cls,score,x1,y1,x2,y2],...]}.
PERSON_CLASS = 1  # one-based COCO labels; the C worker keeps class 1 only
MAX_AIG_BOXES = 100
AIG_BOX_LEN = 6
AIG_REPLY_KEYS = ("seq", "crc", "prep", "npu", "post", "work", "boxes")

# ---- D3-G reply: one JSON line {"seq","crc","reject":null|code,"frame_regions":[[x1,y1,x2,y2]],"reference_regions":[...]}.
# Coordinates are inclusive ints inside FRAME_WIDTH x FRAME_HEIGHT. With a code, both lists are empty.
MAX_D3_REGIONS = 220  # per list
D3_RECT_LEN = 4
D3_REPLY_KEYS = ("seq", "crc", "reject", "frame_regions", "reference_regions")
D3_REJECT_NO_REFERENCE = "NO_REFERENCE"
D3_REJECT_CODES = frozenset({D3_REJECT_NO_REFERENCE})  # D3-G never sends EMPTY

# ---- JPEG decode flags, shared by Pi160 and D3-G: cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION (NAV-06).
DECODE_FLAGS = 1 | 128

# ---- Ports.
BOARD_PORT = 37482  # topst-mini camera/aig_relay.py:16; both boards connect back to it
HTTP_PORT = 8765  # Pi160 worker HTTP (GET /view, POST /command)
REPLAY_HTTP_PORT = 8766  # replay on the Server, since 8765 is Bun's there

# ---- Pi160 command: POST /command {"kind":"restart"} -> 200 {"result":"ok"};
# any other body -> 400 {"result":"rejected","reason":"BAD_COMMAND"} from io/http, never reaching step().
COMMAND_KIND_RESTART = "restart"
COMMAND_RESULT_OK = "ok"
COMMAND_RESULT_REJECTED = "rejected"
COMMAND_REJECT_BAD_COMMAND = "BAD_COMMAND"

# ---- Floor reference file on Pi160: the bytes of FloorReference.to_bytes(). Replay generates its own.
FLOOR_REFERENCE_PATH = "/var/lib/topst-nav/floor-reference.bin"

SHARED_WITH_C = (
    "HEADER_SIZE",
    "MAX_JPEG",
    "FRAME_WIDTH",
    "FRAME_HEIGHT",
    "PERSON_CLASS",
    "MAX_AIG_BOXES",
    "AIG_BOX_LEN",
    "MAX_D3_REGIONS",
    "D3_RECT_LEN",
    "D3_REJECT_NO_REFERENCE",
    "BOARD_PORT",
)
