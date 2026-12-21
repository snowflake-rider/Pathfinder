/*
 * Pi 5 <-> AI-G 이더넷 TCP 프로토콜 (C/C++ 공용).
 *
 *   Pi  -> AI-G : aig_req_hdr_t + payload (RGB24, width*height*3 bytes)
 *   AI-G -> Pi  : aig_res_hdr_t + aig_det_t * num_det
 *
 * 두 보드 모두 little-endian(ARM) 이라 별도 바이트 순서 변환을 하지 않는다.
 * 박스 좌표는 원본 이미지 픽셀 좌표다.
 */
#ifndef AIG_PROTOCOL_H
#define AIG_PROTOCOL_H

#include <stdint.h>

#define AIG_REQ_MAGIC 0x31464753u /* "SGF1" */
#define AIG_RES_MAGIC 0x31444753u /* "SGD1" */
#define AIG_DEFAULT_PORT 9000
#define AIG_MAX_DETS 64
#define AIG_MAX_DIM 4096

enum { AIG_FMT_RGB24 = 1 };

/* Pi<->AI-G 프로토콜의 클래스 번호. 모델의 클래스 순서가 다르면 aig_server --class-map 으로 바꾼다. */
enum {
    AIG_CLS_RED_SIGNAL = 0,
    AIG_CLS_GREEN_SIGNAL = 1,
    AIG_CLS_DIGITS = 2
};

#pragma pack(push, 1)
typedef struct {
    uint32_t magic;       /* AIG_REQ_MAGIC */
    uint32_t seq;
    uint16_t width;
    uint16_t height;
    uint8_t  format;      /* AIG_FMT_RGB24 */
    uint8_t  reserved[3];
    uint32_t payload_len;
} aig_req_hdr_t;

typedef struct {
    uint32_t magic;       /* AIG_RES_MAGIC */
    uint32_t seq;         /* 요청 seq 그대로 */
    uint32_t num_det;     /* <= AIG_MAX_DETS */
    uint32_t infer_us;    /* AI-G 내부 추론 시간 */
} aig_res_hdr_t;

typedef struct {
    int32_t cls;
    float   conf;
    float   x1, y1, x2, y2;
} aig_det_t;
#pragma pack(pop)

#endif
