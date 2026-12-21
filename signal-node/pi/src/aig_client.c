#define _GNU_SOURCE
#include "aig_client.h"
#include "util.h"

#include <errno.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

#define RECONNECT_BACKOFF_MS 500

struct aig_client {
    char host[128];
    char port[16];
    int fd;
    int timeout_ms;
    uint32_t seq;
    int64_t last_fail_ms;
};

aig_client_t *aig_client_create(const char *hostport, int timeout_ms)
{
    aig_client_t *c = calloc(1, sizeof(*c));
    if (!c) return NULL;
    const char *colon = strrchr(hostport, ':');
    if (colon) {
        size_t n = (size_t)(colon - hostport);
        if (n >= sizeof(c->host)) n = sizeof(c->host) - 1;
        memcpy(c->host, hostport, n);
        snprintf(c->port, sizeof(c->port), "%s", colon + 1);
    } else {
        snprintf(c->host, sizeof(c->host), "%s", hostport);
        snprintf(c->port, sizeof(c->port), "%d", AIG_DEFAULT_PORT);
    }
    c->fd = -1;
    c->timeout_ms = timeout_ms;
    return c;
}

static void disconnect(aig_client_t *c)
{
    if (c->fd >= 0) close(c->fd);
    c->fd = -1;
    c->last_fail_ms = now_ms();
}

static int connect_aig(aig_client_t *c)
{
    if (now_ms() - c->last_fail_ms < RECONNECT_BACKOFF_MS) return -1;

    struct addrinfo hints, *res = NULL;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(c->host, c->port, &hints, &res) != 0 || !res) {
        LOGW("AI-G 주소 해석 실패: %s:%s", c->host, c->port);
        c->last_fail_ms = now_ms();
        return -1;
    }
    int fd = socket(res->ai_family, res->ai_socktype, res->ai_protocol);
    if (fd < 0) { freeaddrinfo(res); c->last_fail_ms = now_ms(); return -1; }

    struct timeval tv = { c->timeout_ms / 1000, (c->timeout_ms % 1000) * 1000 };
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv)); /* Linux 에서는 connect 타임아웃에도 적용 */
    int one = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));

    if (connect(fd, res->ai_addr, res->ai_addrlen) != 0) {
        LOGW("AI-G 연결 실패 %s:%s: %s", c->host, c->port, strerror(errno));
        close(fd);
        freeaddrinfo(res);
        c->last_fail_ms = now_ms();
        return -1;
    }
    freeaddrinfo(res);
    c->fd = fd;
    LOGI("AI-G 연결됨 %s:%s", c->host, c->port);
    return 0;
}

static int send_all(int fd, const void *buf, size_t len)
{
    const uint8_t *p = buf;
    while (len > 0) {
        ssize_t n = send(fd, p, len, MSG_NOSIGNAL);
        if (n < 0) { if (errno == EINTR) continue; return -1; }
        p += n;
        len -= (size_t)n;
    }
    return 0;
}

static int recv_all(int fd, void *buf, size_t len)
{
    uint8_t *p = buf;
    while (len > 0) {
        ssize_t n = recv(fd, p, len, 0);
        if (n == 0) return -1;
        if (n < 0) { if (errno == EINTR) continue; return -1; }
        p += n;
        len -= (size_t)n;
    }
    return 0;
}

int aig_client_infer(aig_client_t *c, const uint8_t *rgb, int w, int h,
                     aig_det_t *dets, int max_dets, uint32_t *infer_us)
{
    if (c->fd < 0 && connect_aig(c) != 0) return -1;

    aig_req_hdr_t req;
    memset(&req, 0, sizeof(req));
    req.magic = AIG_REQ_MAGIC;
    req.seq = ++c->seq;
    req.width = (uint16_t)w;
    req.height = (uint16_t)h;
    req.format = AIG_FMT_RGB24;
    req.payload_len = (uint32_t)w * (uint32_t)h * 3u;

    if (send_all(c->fd, &req, sizeof(req)) || send_all(c->fd, rgb, req.payload_len)) {
        LOGW("AI-G 전송 실패: %s", strerror(errno));
        disconnect(c);
        return -1;
    }

    aig_res_hdr_t res;
    if (recv_all(c->fd, &res, sizeof(res))) {
        LOGW("AI-G 응답 수신 실패(타임아웃 %dms?): %s", c->timeout_ms, strerror(errno));
        disconnect(c);
        return -1;
    }
    if (res.magic != AIG_RES_MAGIC || res.seq != req.seq || res.num_det > AIG_MAX_DETS) {
        LOGW("AI-G 응답 형식 오류 (magic=%08x seq=%u/%u n=%u)", res.magic, res.seq, req.seq, res.num_det);
        disconnect(c);
        return -1;
    }
    aig_det_t tmp[AIG_MAX_DETS];
    if (res.num_det && recv_all(c->fd, tmp, sizeof(aig_det_t) * res.num_det)) {
        disconnect(c);
        return -1;
    }
    int n = (int)res.num_det < max_dets ? (int)res.num_det : max_dets;
    memcpy(dets, tmp, sizeof(aig_det_t) * (size_t)n);
    if (infer_us) *infer_us = res.infer_us;
    return n;
}

void aig_client_destroy(aig_client_t *c)
{
    if (!c) return;
    if (c->fd >= 0) close(c->fd);
    free(c);
}
