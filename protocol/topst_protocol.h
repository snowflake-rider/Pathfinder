/* OWNER: P0
 * Board wire constants (design doc: Boards › Protocol module).
 * Every TOPST_<name> equals <name> in src/topst_nav/core/protocol.py; tests/test_contracts.py
 * checks the two files against each other. Values stay plain decimal or string literals.
 */
#ifndef TOPST_PROTOCOL_H
#define TOPST_PROTOCOL_H

#include <stdint.h>

/* Request: 8-byte header {seq u32 BE, length u32 BE}, then length JPEG bytes, 0 < length <= MAX_JPEG. */
#define TOPST_HEADER_SIZE 8
#define TOPST_MAX_JPEG 1048576 /* 1 << 20 */

/* BEV-CAM JPEG scan coordinates. */
#define TOPST_FRAME_WIDTH 640
#define TOPST_FRAME_HEIGHT 480

/* AI-G reply: {"seq","crc","prep","npu","post","work","boxes":[[cls,score,x1,y1,x2,y2],...]}.
 * Classes are one-based; the worker keeps PERSON_CLASS only. */
#define TOPST_PERSON_CLASS 1
#define TOPST_MAX_AIG_BOXES 100
#define TOPST_AIG_BOX_LEN 6

/* D3-G reply: {"seq","crc","reject":null|code,"frame_regions":[[x1,y1,x2,y2]],"reference_regions":[...]},
 * inclusive int coordinates, at most MAX_D3_REGIONS per list. D3-G never sends EMPTY. */
#define TOPST_MAX_D3_REGIONS 220
#define TOPST_D3_RECT_LEN 4
#define TOPST_D3_REJECT_NO_REFERENCE "NO_REFERENCE"

/* Both boards connect back to this port on Pi160. */
#define TOPST_BOARD_PORT 37482

typedef struct {
    uint32_t seq_be;    /* network byte order */
    uint32_t length_be; /* network byte order */
} topst_header_t;

_Static_assert(sizeof(topst_header_t) == TOPST_HEADER_SIZE, "board header is 8 bytes");

#endif /* TOPST_PROTOCOL_H */
