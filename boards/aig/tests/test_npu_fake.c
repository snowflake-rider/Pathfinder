/* OWNER: P3
 * The board worker (aig_worker.c + detector_npu.c, `make board`) over loopback against fake_npu/, which
 * stands in for libtcndnpu.so.1 (design doc: Boards › Exchange, Verification › Protocol and schema).
 * Each case starts the worker with one FAKE_NPU_SCENARIO and checks the reply line or the error path.
 * Usage: test_npu_fake WORKER FAKE_NPU_DIR aig_request.bin aig_reply_golden.jsonl
 */
#include <arpa/inet.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#include "topst_protocol.h"

static const char *worker, *lib_dir;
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

static char *slurp(const char *path, size_t *n) {
    FILE *f = fopen(path, "rb");
    if (!f) {
        perror(path);
        exit(2);
    }
    fseek(f, 0, SEEK_END);
    *n = (size_t)ftell(f);
    rewind(f);
    char *buf = malloc(*n + 1);
    if (!buf || fread(buf, 1, *n, f) != *n)
        exit(2);
    buf[*n] = 0;
    fclose(f);
    return buf;
}

typedef struct {
    pid_t pid;
    int fd, err;  /* fd is -1 when the worker exited before it connected */
    FILE *rx;
    char stderr_text[4096];
} run_t;

/* Starts the worker with the fake NPU on its library path and accepts its connection back, if it makes one. */
static run_t start(const char *scenario) {
    int lfd = socket(AF_INET, SOCK_STREAM, 0), errp[2];
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t len = sizeof(addr);
    if (lfd < 0 || bind(lfd, (struct sockaddr *)&addr, sizeof(addr)) != 0 || listen(lfd, 1) != 0 ||
        getsockname(lfd, (struct sockaddr *)&addr, &len) != 0 || pipe(errp) != 0) {
        perror("listen");
        exit(2);
    }
    char port[16];
    snprintf(port, sizeof(port), "%u", ntohs(addr.sin_port));
    pid_t pid = fork();
    if (pid == 0) {
        close(lfd);
        close(errp[0]);
        dup2(errp[1], STDERR_FILENO);
        setenv("FAKE_NPU_SCENARIO", scenario, 1);
        setenv("LD_LIBRARY_PATH", lib_dir, 1);
        setenv("DYLD_LIBRARY_PATH", lib_dir, 1);
        execl(worker, worker, "127.0.0.1", port, (char *)NULL);
        _exit(127);
    }
    close(errp[1]);
    if (pid < 0) {
        perror("fork");
        exit(2);
    }
    run_t r = {.pid = pid, .fd = -1, .err = errp[0]};
    /* Accept, unless the worker exits first (detector_open failed): its stderr pipe closes then. */
    struct pollfd fds[2] = {{.fd = lfd, .events = POLLIN}, {.fd = errp[0], .events = POLLIN}};
    size_t used = 0;
    while (poll(fds, 2, 10000) > 0) {
        if (fds[0].revents & POLLIN) {
            r.fd = accept(lfd, NULL, NULL);
            break;
        }
        ssize_t got = read(errp[0], r.stderr_text + used, sizeof(r.stderr_text) - 1 - used);
        if (got <= 0)
            break; /* EOF: the worker exited without connecting */
        used += (size_t)got;
    }
    close(lfd);
    if (r.fd >= 0)
        r.rx = fdopen(dup(r.fd), "r");
    return r;
}

static void send_request(run_t *r, const char *request, size_t n) {
    while (r->fd >= 0 && n > 0) {
        ssize_t w = write(r->fd, request, n);
        if (w <= 0)
            return; /* the worker is gone; its exit status tells the test */
        request += w;
        n -= (size_t)w;
    }
}

/* The next line, or "" at EOF. */
static const char *next_line(run_t *r) {
    static char line[1 << 16];
    return r->rx && fgets(line, sizeof(line), r->rx) ? line : "";
}

/* Closes Pi160's side, collects the worker's stderr, and returns its exit status (-1 if a signal ended it). */
static int finish(run_t *r) {
    if (r->fd >= 0) {
        shutdown(r->fd, SHUT_WR);
        const char *rest = next_line(r);
        EXPECT(!*rest, "unexpected line after the last request: %s", rest);
        fclose(r->rx);
        close(r->fd);
    }
    size_t used = strlen(r->stderr_text);
    ssize_t got;
    while (used < sizeof(r->stderr_text) - 1 &&
           (got = read(r->err, r->stderr_text + used, sizeof(r->stderr_text) - 1 - used)) > 0)
        used += (size_t)got;
    r->stderr_text[used] = 0;
    close(r->err);
    int status;
    waitpid(r->pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

/* The line with each timing set to 0.0000, so it compares with the golden. "" if a timing is not d+.dddd. */
static const char *zero_timings(const char *line) {
    static char out[1 << 16];
    static const char *const keys[] = {"\"prep\":", "\"npu\":", "\"post\":", "\"work\":"};
    snprintf(out, sizeof(out), "%s", line);
    for (size_t k = 0; k < sizeof(keys) / sizeof(keys[0]); k++) {
        char *at = strstr(out, keys[k]);
        if (!at)
            return "";
        char *num = at + strlen(keys[k]), *end = num;
        while (*end >= '0' && *end <= '9')
            end++;
        if (end == num || *end != '.' || strspn(end + 1, "0123456789") != 4 || end[5] != ',')
            return "";
        memmove(num + 6, end + 5, strlen(end + 5) + 1);
        memcpy(num, "0.0000", 6);
    }
    return out;
}

/* The golden line up to and including "boxes":[, then the given boxes. */
static const char *golden_with_boxes(const char *golden, const char *boxes) {
    static char out[1 << 16];
    const char *open = strstr(golden, "\"boxes\":[") + strlen("\"boxes\":[");
    snprintf(out, sizeof(out), "%.*s%s]}\n", (int)(open - golden), golden, boxes);
    return out;
}

/* One request; the reply, timings zeroed, must equal want; then EOF exits 0 with nothing on stderr. */
static void replies(const char *scenario, const char *request, size_t n, const char *want) {
    run_t r = start(scenario);
    EXPECT(r.fd >= 0, "%s: worker never connected: %s", scenario, r.stderr_text);
    send_request(&r, request, n);
    const char *line = next_line(&r);
    EXPECT(!strcmp(zero_timings(line), want), "%s: reply\n got: %s want: %s", scenario, line, want);
    send_request(&r, request, n);
    line = next_line(&r);
    EXPECT(!strcmp(zero_timings(line), want), "%s: second reply\n got: %s", scenario, line);
    int status = finish(&r);
    EXPECT(status == 0, "%s: EOF exit %d, want 0", scenario, status);
    EXPECT(!r.stderr_text[0], "%s: stderr: %s", scenario, r.stderr_text);
}

/* The worker takes its error path: no reply, exit 1 (never a signal), and the reason on stderr. */
static void fails(const char *scenario, const char *request, size_t n, int connects, const char *reason) {
    run_t r = start(scenario);
    EXPECT((r.fd >= 0) == connects, "%s: connected %d, want %d", scenario, r.fd >= 0, connects);
    send_request(&r, request, n);
    const char *line = next_line(&r);
    EXPECT(!*line, "%s: replied %s", scenario, line);
    int status = finish(&r);
    EXPECT(status == 1, "%s: exit %d, want 1", scenario, status);
    EXPECT(strstr(r.stderr_text, reason) != NULL, "%s: stderr lacks \"%s\": %s", scenario, reason, r.stderr_text);
}

int main(int argc, char **argv) {
    if (argc != 5) {
        fprintf(stderr, "usage: %s WORKER FAKE_NPU_DIR aig_request.bin aig_reply_golden.jsonl\n", argv[0]);
        return 2;
    }
    worker = argv[1];
    lib_dir = argv[2];
    signal(SIGPIPE, SIG_IGN);
    alarm(60); /* a hung worker fails the test instead of the build */

    size_t request_n, golden_n;
    const char *request = slurp(argv[3], &request_n), *golden = slurp(argv[4], &golden_n);

    /* Classes 1, 3, 1, 62 from the NPU: the golden line, people only, in frame pixels. */
    replies("mixed", request, request_n, golden);
    replies("none", request, request_n, golden_with_boxes(golden, ""));

    /* 400 boxes, 200 of them people: the first TOPST_MAX_AIG_BOXES people, in the NPU's order. */
    static char boxes[1 << 15];
    size_t used = 0;
    for (int k = 0; k < TOPST_MAX_AIG_BOXES; k++)
        used += (size_t)snprintf(boxes + used, sizeof(boxes) - used, "%s[1,0.5000,%d.0,1.0,%d.0,2.0]", k ? "," : "",
                                 2 * k, 2 * k + 1);
    replies("max", request, request_n, golden_with_boxes(golden, boxes));

    fails("run_fail", request, request_n, 1, "inference failed");
    fails("status_fail", request, request_n, 1, "inference failed");
    fails("post_fail", request, request_n, 1, "postprocess failed");
    fails("overflow", request, request_n, 1, "postprocess failed");
    fails("open_fail", request, request_n, 0, "detector_npu: failed: npu_open");
    fails("bad_model", request, request_n, 0, "not a 640x640 RGB model");

    /* No runtime library on the path at all. */
    const char *real_dir = lib_dir;
    lib_dir = "/nonexistent";
    fails("mixed", request, request_n, 0, "libtcndnpu.so.1");
    lib_dir = real_dir;

    printf("test_npu_fake: %s\n", failures ? "FAILED" : "ok");
    return failures != 0;
}
