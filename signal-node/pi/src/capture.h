#ifndef CAPTURE_H
#define CAPTURE_H

#include <stdint.h>

typedef enum { CAP_FMT_YUYV = 0, CAP_FMT_MJPEG = 1 } capture_fmt_t;

typedef struct capture capture_t;

/* V4L2 웹캠을 연다. 실제 해상도는 카메라가 정하므로 capture_width/height 로 확인한다. */
capture_t *capture_open(const char *device, int width, int height, capture_fmt_t fmt);
int capture_width(const capture_t *c);
int capture_height(const capture_t *c);

/*
 * 가장 최근 프레임 하나를 RGB24 로 rgb 에 채운다 (크기 width*height*3).
 * 쌓여 있던 오래된 프레임은 버려서 지연을 줄인다.
 * 반환: 1 성공, 0 타임아웃, -1 오류
 */
int capture_grab(capture_t *c, uint8_t *rgb, int64_t *ts_ms, int timeout_ms);
void capture_close(capture_t *c);

#endif
