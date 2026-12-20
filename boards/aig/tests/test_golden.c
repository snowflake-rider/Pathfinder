/* OWNER: P3
 * The worker's bytes on the wire (design doc: Verification › Protocol and schema). It runs the stub-detector
 * worker as Pi160 would: listens on loopback, lets the worker connect back, sends requests, reads lines.
 * Usage: test_golden WORKER aig_request.bin aig_reply_golden.jsonl aig_boxes_mixed.json
 */
#include <arpa/inet.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#include <jpeglib.h>
#include <zlib.h>

#include "topst_protocol.h"

static const char *worker, *boxes_path;
static int failures;
#define EXPECT(cond, ...)                                                                                    \
    do {                                                                                                     \
        if (!(cond)) {                                                                                       \
            failures++;                                                                                      \
            fprintf(stderr, "FAIL %s:%d: ", __FILE__, __LINE__);                                             \
            fprintf(stderr, __VA_ARGS__);                                                                    \
            fputc('\n', stderr);                                                                             \
        }                                                                                                    \
    } while (0)

static unsigned char *slurp(const char *path, size_t *n) {
    FILE *f = fopen(path, "rb");
    if (!f) {
        perror(path);
        exit(2);
    }
    fseek(f, 0, SEEK_END);
    *n = (size_t)ftell(f);
    rewind(f);
    unsigned char *buf = malloc(*n + 1);
    if (!buf || fread(buf, 1, *n, f) != *n)
        exit(2);
    buf[*n] = 0;
    fclose(f);
    return buf;
}

typedef struct {
    pid_t pid;
    int fd;
    FILE *rx;
} run_t;

/* Starts the worker and accepts its connection back. */
static run_t start(void) {
    int lfd = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t len = sizeof(addr);
    if (lfd < 0 || bind(lfd, (struct sockaddr *)&addr, sizeof(addr)) != 0 || listen(lfd, 1) != 0 ||
        getsockname(lfd, (struct sockaddr *)&addr, &len) != 0) {
        perror("listen");
        exit(2);
    }
    char port[16];
    snprintf(port, sizeof(port), "%u", ntohs(addr.sin_port));
    pid_t pid = fork();
    if (pid == 0) {
        close(lfd);
        setenv("AIG_STUB_BOXES", boxes_path, 1);
        execl(worker, worker, "127.0.0.1", port, (char *)NULL);
        _exit(127);
    }
    int fd = accept(lfd, NULL, NULL);
    close(lfd);
    if (pid < 0 || fd < 0) {
        perror("start");
        exit(2);
    }
    return (run_t){pid, fd, fdopen(dup(fd), "r")};
}

static void send_bytes(run_t *r, const void *buf, size_t n) {
    const unsigned char *p = buf;
    while (n > 0) {
        ssize_t w = write(r->fd, p, n);
        if (w <= 0)
            return; /* the worker is gone; its exit status tells the test */
        p += w;
        n -= (size_t)w;
    }
}

static void send_frame(run_t *r, uint32_t seq, uint32_t length, const unsigned char *jpeg, size_t n) {
    topst_header_t h = {htonl(seq), htonl(length)};
    send_bytes(r, &h, sizeof(h));
    send_bytes(r, jpeg, n);
}

/* The next line, or "" at EOF. */
static const char *next_line(run_t *r) {
    static char line[1 << 16];
    return fgets(line, sizeof(line), r->rx) ? line : "";
}

/* Closes Pi160's side and returns the worker's exit status (-1 if a signal ended it). */
static int finish(run_t *r) {
    shutdown(r->fd, SHUT_WR);
    const char *rest = next_line(r);
    EXPECT(!*rest, "unexpected line after the last request: %s", rest);
    int status;
    waitpid(r->pid, &status, 0);
    fclose(r->rx);
    close(r->fd);
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

static const char *bad_jpeg_line(uint32_t seq, const unsigned char *jpeg, size_t n) {
    static char line[256];
    snprintf(line, sizeof(line), "{\"seq\":%u,\"crc\":%lu,\"error\":\"BAD_JPEG\"}\n", seq, crc32(0L, jpeg, (uInt)n));
    return line;
}

/* A clean JPEG of the wrong size. */
static unsigned char *small_jpeg(size_t *n) {
    struct jpeg_compress_struct c;
    struct jpeg_error_mgr err;
    c.err = jpeg_std_error(&err);
    jpeg_create_compress(&c);
    unsigned char *out = NULL;
    unsigned long size = 0;
    jpeg_mem_dest(&c, &out, &size);
    c.image_width = 320;
    c.image_height = 240;
    c.input_components = 3;
    c.in_color_space = JCS_RGB;
    jpeg_set_defaults(&c);
    jpeg_start_compress(&c, TRUE);
    static unsigned char row[320 * 3];
    memset(row, 150, sizeof(row));
    JSAMPROW rows[1] = {row};
    while (c.next_scanline < c.image_height)
        jpeg_write_scanlines(&c, rows, 1);
    jpeg_finish_compress(&c);
    jpeg_destroy_compress(&c);
    *n = size;
    return out;
}

int main(int argc, char **argv) {
    if (argc != 5) {
        fprintf(stderr, "usage: %s WORKER aig_request.bin aig_reply_golden.jsonl aig_boxes_mixed.json\n", argv[0]);
        return 2;
    }
    worker = argv[1];
    boxes_path = argv[4];
    signal(SIGPIPE, SIG_IGN);
    alarm(20); /* a hung worker fails the test instead of the build */

    size_t request_n, golden_n;
    unsigned char *request = slurp(argv[2], &request_n);
    const char *golden = (const char *)slurp(argv[3], &golden_n);
    const unsigned char *jpeg = request + TOPST_HEADER_SIZE;
    size_t jpeg_n = request_n - TOPST_HEADER_SIZE;
    unsigned char garbage[100];
    memset(garbage, 0x55, sizeof(garbage));
    size_t small_n;
    unsigned char *small = small_jpeg(&small_n);

    /* The golden line; bad JPEGs answered and survived; the golden line again; EOF exits 0. */
    run_t r = start();
    send_bytes(&r, request, request_n);
    const char *line = next_line(&r);
    EXPECT(!strcmp(line, golden), "reply differs from golden\n got: %s want: %s", line, golden);
    struct {
        uint32_t seq;
        const unsigned char *bytes;
        size_t n;
    } bad[] = {{8, garbage, sizeof(garbage)}, {9, jpeg, jpeg_n / 2}, {10, small, small_n}};
    for (size_t i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
        send_frame(&r, bad[i].seq, (uint32_t)bad[i].n, bad[i].bytes, bad[i].n);
        const char *want = bad_jpeg_line(bad[i].seq, bad[i].bytes, bad[i].n);
        line = next_line(&r);
        EXPECT(!strcmp(line, want), "bad JPEG seq %u\n got: %s want: %s", bad[i].seq, line, want);
    }
    send_bytes(&r, request, request_n);
    line = next_line(&r);
    EXPECT(!strcmp(line, golden), "reply after bad JPEGs differs from golden\n got: %s", line);
    int status = finish(&r);
    EXPECT(status == 0, "EOF between requests: exit %d, want 0", status);

    /* A broken stream: no reply, exit 1, never a signal. */
    r = start();
    send_frame(&r, 1, 0, NULL, 0);
    EXPECT((status = finish(&r)) == 1, "length 0: exit %d, want 1", status);

    r = start();
    send_frame(&r, 2, TOPST_MAX_JPEG + 1, jpeg, jpeg_n);
    EXPECT((status = finish(&r)) == 1, "length over MAX_JPEG: exit %d, want 1", status);

    r = start();
    send_bytes(&r, request, 3);
    EXPECT((status = finish(&r)) == 1, "short header: exit %d, want 1", status);

    r = start();
    send_frame(&r, 3, (uint32_t)jpeg_n, jpeg, jpeg_n / 2);
    EXPECT((status = finish(&r)) == 1, "short JPEG: exit %d, want 1", status);

    printf("test_golden: %s\n", failures ? "FAILED" : "ok");
    return failures != 0;
}
