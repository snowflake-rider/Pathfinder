#ifndef IMAGE_H
#define IMAGE_H

#include <stdint.h>

/* P6 PPM 을 읽는다. 성공 시 malloc 한 RGB24 버퍼를 돌려준다 (free 필요). */
uint8_t *image_load_ppm(const char *path, int *w, int *h);
int image_save_ppm(const char *path, const uint8_t *rgb, int w, int h);
/* libturbojpeg 가 있으면 JPEG, 없으면 확장자를 .ppm 으로 바꿔 저장한다. 실제 저장한 경로를 out_path 에 쓴다. */
int image_save_frame(const char *dir, uint32_t seq, const uint8_t *rgb, int w, int h,
                     char *out_path, int out_len);

#endif
