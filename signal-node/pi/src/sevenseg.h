#ifndef SEVENSEG_H
#define SEVENSEG_H

#include <stdint.h>

typedef enum {
    SS_COLOR_ANY = 0,   /* 색을 모를 때: 채도 높고 밝은 픽셀 */
    SS_COLOR_RED = 1,
    SS_COLOR_GREEN = 2
} ss_color_t;

#define SS_DIGIT_UNKNOWN (-2)

typedef struct {
    int value;          /* 읽은 값 0~99, 실패 -1 */
    int num_digits;     /* 찾은 자리 수 (0~2) */
    int digits[2];      /* 왼쪽부터. 못 읽은 자리는 SS_DIGIT_UNKNOWN */
    uint8_t patterns[2];/* 자리별 세그먼트 비트 (bit0=a ... bit6=g), 디버깅용 */
    float confidence;   /* 0~1 */
    int threshold;      /* 사용한 색 점수 임계값, 디버깅용 */
    float shear;        /* 바로잡은 글자 기울기 (가로 이동 / 세로), 디버깅용 */
} ss_result_t;

/*
 * rgb(img_w x img_h) 에서 박스 (x1,y1)-(x2,y2) 안의 두 자리 7-segment 숫자를 읽는다.
 * 박스는 YOLO 'digits' 검출 결과(꺼진 세그먼트까지 포함한 숫자 표시창 전체)를 그대로 넣으면 된다.
 * 반환: 0 성공(out->value >= 0), -1 실패
 */
int sevenseg_read(const uint8_t *rgb, int img_w, int img_h,
                  float x1, float y1, float x2, float y2,
                  ss_color_t color, ss_result_t *out);

#endif
