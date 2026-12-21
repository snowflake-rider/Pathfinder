#define _GNU_SOURCE
#include "capture.h"
#include "util.h"

#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/select.h>
#include <unistd.h>

#ifdef HAVE_TURBOJPEG
#include <turbojpeg.h>
#endif

#define NBUF 4

struct capture {
    int fd;
    int width, height, stride;
    uint32_t pixfmt;
    struct { void *start; size_t len; } buf[NBUF];
    int nbuf;
    int streaming;
#ifdef HAVE_TURBOJPEG
    tjhandle tj;
#endif
};

static int xioctl(int fd, unsigned long req, void *arg)
{
    int r;
    do { r = ioctl(fd, req, arg); } while (r == -1 && errno == EINTR);
    return r;
}

static inline uint8_t clamp8(int v) { return (uint8_t)(v < 0 ? 0 : (v > 255 ? 255 : v)); }

static void yuyv_to_rgb(const uint8_t *src, int stride, int w, int h, uint8_t *dst)
{
    for (int y = 0; y < h; y++) {
        const uint8_t *s = src + (size_t)y * stride;
        uint8_t *d = dst + (size_t)y * w * 3;
        for (int x = 0; x + 1 < w; x += 2, s += 4, d += 6) {
            int c0 = s[0] - 16, u = s[1] - 128, c1 = s[2] - 16, v = s[3] - 128;
            int rv = 409 * v + 128, gv = -100 * u - 208 * v + 128, bv = 516 * u + 128;
            d[0] = clamp8((298 * c0 + rv) >> 8);
            d[1] = clamp8((298 * c0 + gv) >> 8);
            d[2] = clamp8((298 * c0 + bv) >> 8);
            d[3] = clamp8((298 * c1 + rv) >> 8);
            d[4] = clamp8((298 * c1 + gv) >> 8);
            d[5] = clamp8((298 * c1 + bv) >> 8);
        }
    }
}

capture_t *capture_open(const char *device, int width, int height, capture_fmt_t fmt)
{
#ifndef HAVE_TURBOJPEG
    if (fmt == CAP_FMT_MJPEG) {
        LOGE("MJPEG 는 libturbojpeg 와 함께 빌드해야 쓸 수 있습니다 (--fmt yuyv 사용)");
        return NULL;
    }
#endif
    capture_t *c = calloc(1, sizeof(*c));
    if (!c) return NULL;
    c->fd = open(device, O_RDWR | O_NONBLOCK);
    if (c->fd < 0) {
        LOGE("%s 열기 실패: %s", device, strerror(errno));
        free(c);
        return NULL;
    }

    struct v4l2_capability cap;
    memset(&cap, 0, sizeof(cap));
    if (xioctl(c->fd, VIDIOC_QUERYCAP, &cap) == -1 ||
        !(cap.capabilities & V4L2_CAP_VIDEO_CAPTURE) ||
        !(cap.capabilities & V4L2_CAP_STREAMING)) {
        LOGE("%s 는 스트리밍 캡처 장치가 아닙니다", device);
        goto fail;
    }

    struct v4l2_format f;
    memset(&f, 0, sizeof(f));
    f.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    f.fmt.pix.width = (uint32_t)width;
    f.fmt.pix.height = (uint32_t)height;
    f.fmt.pix.pixelformat = fmt == CAP_FMT_MJPEG ? V4L2_PIX_FMT_MJPEG : V4L2_PIX_FMT_YUYV;
    f.fmt.pix.field = V4L2_FIELD_ANY;
    if (xioctl(c->fd, VIDIOC_S_FMT, &f) == -1) {
        LOGE("VIDIOC_S_FMT 실패: %s", strerror(errno));
        goto fail;
    }
    if (f.fmt.pix.pixelformat != (fmt == CAP_FMT_MJPEG ? V4L2_PIX_FMT_MJPEG : V4L2_PIX_FMT_YUYV)) {
        LOGE("카메라가 요청한 픽셀 형식을 지원하지 않습니다 (--fmt 를 바꿔 보세요)");
        goto fail;
    }
    c->pixfmt = f.fmt.pix.pixelformat;
    c->width = (int)f.fmt.pix.width;
    c->height = (int)f.fmt.pix.height;
    c->stride = f.fmt.pix.bytesperline ? (int)f.fmt.pix.bytesperline : c->width * 2;
    if (c->width != width || c->height != height)
        LOGW("요청 %dx%d -> 카메라 %dx%d 로 설정됨", width, height, c->width, c->height);

    struct v4l2_requestbuffers req;
    memset(&req, 0, sizeof(req));
    req.count = NBUF;
    req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    req.memory = V4L2_MEMORY_MMAP;
    if (xioctl(c->fd, VIDIOC_REQBUFS, &req) == -1 || req.count < 2) {
        LOGE("VIDIOC_REQBUFS 실패");
        goto fail;
    }
    c->nbuf = req.count > NBUF ? NBUF : (int)req.count;
    for (int i = 0; i < c->nbuf; i++) {
        struct v4l2_buffer b;
        memset(&b, 0, sizeof(b));
        b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        b.memory = V4L2_MEMORY_MMAP;
        b.index = (uint32_t)i;
        if (xioctl(c->fd, VIDIOC_QUERYBUF, &b) == -1) goto fail;
        c->buf[i].len = b.length;
        c->buf[i].start = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, c->fd, b.m.offset);
        if (c->buf[i].start == MAP_FAILED) { c->buf[i].start = NULL; goto fail; }
        if (xioctl(c->fd, VIDIOC_QBUF, &b) == -1) goto fail;
    }
    enum v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    if (xioctl(c->fd, VIDIOC_STREAMON, &type) == -1) {
        LOGE("VIDIOC_STREAMON 실패: %s", strerror(errno));
        goto fail;
    }
    c->streaming = 1;
#ifdef HAVE_TURBOJPEG
    if (c->pixfmt == V4L2_PIX_FMT_MJPEG) c->tj = tjInitDecompress();
#endif
    LOGI("카메라 %s %dx%d %s", device, c->width, c->height,
         c->pixfmt == V4L2_PIX_FMT_MJPEG ? "MJPEG" : "YUYV");
    return c;

fail:
    capture_close(c);
    return NULL;
}

int capture_width(const capture_t *c) { return c->width; }
int capture_height(const capture_t *c) { return c->height; }

int capture_grab(capture_t *c, uint8_t *rgb, int64_t *ts_ms, int timeout_ms)
{
    fd_set fds;
    FD_ZERO(&fds);
    FD_SET(c->fd, &fds);
    struct timeval tv = { timeout_ms / 1000, (timeout_ms % 1000) * 1000 };
    int r = select(c->fd + 1, &fds, NULL, NULL, &tv);
    if (r == -1) return errno == EINTR ? 0 : -1;
    if (r == 0) return 0;

    /* 쌓인 프레임을 모두 꺼내고 마지막 것만 쓴다 */
    struct v4l2_buffer last;
    int got = 0;
    for (;;) {
        struct v4l2_buffer b;
        memset(&b, 0, sizeof(b));
        b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        b.memory = V4L2_MEMORY_MMAP;
        if (xioctl(c->fd, VIDIOC_DQBUF, &b) == -1) {
            if (errno == EAGAIN) break;
            LOGE("VIDIOC_DQBUF 실패: %s", strerror(errno));
            if (got) xioctl(c->fd, VIDIOC_QBUF, &last);
            return -1;
        }
        if (got) xioctl(c->fd, VIDIOC_QBUF, &last);
        last = b;
        got = 1;
    }
    if (!got) return 0;
    *ts_ms = now_ms();

    int ok = 1;
    const uint8_t *src = c->buf[last.index].start;
    if (c->pixfmt == V4L2_PIX_FMT_YUYV) {
        yuyv_to_rgb(src, c->stride, c->width, c->height, rgb);
    }
#ifdef HAVE_TURBOJPEG
    else if (tjDecompress2(c->tj, src, last.bytesused, rgb, c->width, 0, c->height,
                           TJPF_RGB, TJFLAG_FASTDCT) != 0) {
        LOGW("MJPEG 디코딩 실패: %s", tjGetErrorStr2(c->tj));
        ok = 0;
    }
#endif
    xioctl(c->fd, VIDIOC_QBUF, &last);
    return ok;
}

void capture_close(capture_t *c)
{
    if (!c) return;
    if (c->streaming) {
        enum v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        xioctl(c->fd, VIDIOC_STREAMOFF, &type);
    }
    for (int i = 0; i < c->nbuf; i++)
        if (c->buf[i].start) munmap(c->buf[i].start, c->buf[i].len);
#ifdef HAVE_TURBOJPEG
    if (c->tj) tjDestroy(c->tj);
#endif
    if (c->fd >= 0) close(c->fd);
    free(c);
}
