/* test_publisher: runs nats/publisher/topst-publisher against the compose NATS (make services-up).
 * Pipes framed GridStates into its stdin, then reads them back from JetStream as admin: bytes
 * unchanged, Nats-Msg-Id = event_id, a repeated event_id stored once, everything acked before
 * the EOF exit, and every exit status in topst_nats.h. Each case uses its own node_id, and the
 * test purges only that node's subject, so it never touches other messages in CROSSWALK.
 *
 * usage: test_publisher <path to topst-publisher>
 * env:   TOPST_TEST_NATS_URL (the publisher login), TOPST_TEST_NATS_ADMIN_URL (read back, purge)
 */
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include <nats/nats.h>

#include "crosswalk.pb-c.h"
#include "topst_nats.h"

static const char *pub_bin;
static const char *pub_url = "nats://bev:bev-local@127.0.0.1:4222";
static const char *admin_url = "nats://admin:admin-local@127.0.0.1:4222";
static natsConnection *admin;
static jsCtx *js;
static int failures;

#define CHECK(cond)                                                           \
    do {                                                                      \
        if (!(cond)) {                                                        \
            fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #cond); \
            failures++;                                                       \
        }                                                                     \
    } while (0)

/* ---- input ---- */

typedef struct {
    uint8_t *buf;
    size_t len, cap;
} bytes;

static void put(bytes *b, const void *p, size_t n) {
    if (b->len + n > b->cap) {
        b->cap = (b->len + n) * 2;
        b->buf = realloc(b->buf, b->cap);
    }
    memcpy(b->buf + b->len, p, n);
    b->len += n;
}

static void put_len(bytes *b, uint32_t n) {
    uint8_t h[4] = {(uint8_t)(n >> 24), (uint8_t)(n >> 16), (uint8_t)(n >> 8), (uint8_t)n};
    put(b, h, 4);
}

/* Encodes one GridState; the caller frees *out. */
static size_t grid_state(const char *event_id, uint64_t seq, uint8_t **out) {
    Crosswalk__GridState gs = CROSSWALK__GRID_STATE__INIT;
    Crosswalk__GridPoint a = CROSSWALK__GRID_POINT__INIT, g = CROSSWALK__GRID_POINT__INIT;
    Crosswalk__GridPoint *pts[2] = {&a, &g};
    g.x = 8, g.y = 10;
    gs.event_id = (char *)event_id;
    gs.session_id = "0123456789abcdef0123456789abcdef";
    gs.frame_seq = seq;
    gs.captured_at_ms = 1766224800000 + (int64_t)seq;
    gs.person = CROSSWALK__PERSON_STATE__PERSON_NONE;
    gs.route = CROSSWALK__ROUTE_STATUS__ROUTE_READY;
    gs.obstacle_count_known_case = CROSSWALK__GRID_STATE__OBSTACLE_COUNT_KNOWN_OBSTACLE_COUNT;
    gs.obstacle_count = (uint32_t)seq;
    gs.n_route_points = 2;
    gs.route_points = pts;
    size_t n = crosswalk__grid_state__get_packed_size(&gs);
    *out = malloc(n);
    crosswalk__grid_state__pack(&gs, *out);
    return n;
}

static void put_frame(bytes *b, const uint8_t *data, size_t n) {
    put_len(b, (uint32_t)n);
    put(b, data, n);
}

/* ---- running the publisher ---- */

/* Runs the publisher with stdin = input, returns its exit status. url NULL leaves it unset. */
static int run_pub(const char *url, const char *node, const bytes *input, const char *extra_arg) {
    int fds[2];
    if (pipe(fds) != 0) abort();
    pid_t pid = fork();
    if (pid == 0) {
        dup2(fds[0], STDIN_FILENO);
        close(fds[0]);
        close(fds[1]);
        if (url) setenv(TOPST_NATS_ENV_URL, url, 1); else unsetenv(TOPST_NATS_ENV_URL);
        if (node) setenv(TOPST_NATS_ENV_NODE_ID, node, 1); else unsetenv(TOPST_NATS_ENV_NODE_ID);
        execl(pub_bin, pub_bin, extra_arg, (char *)NULL);
        _exit(127);
    }
    close(fds[0]);
    if (input && input->len) {
        size_t off = 0;
        while (off < input->len) {
            ssize_t w = write(fds[1], input->buf + off, input->len - off);
            if (w <= 0) break; /* the publisher exited early (a bad frame); the status tells */
            off += (size_t)w;
        }
    }
    close(fds[1]);
    int st = 0;
    waitpid(pid, &st, 0);
    return WIFEXITED(st) ? WEXITSTATUS(st) : 128 + WTERMSIG(st);
}

/* ---- reading back ---- */

static void subject_for(char *buf, size_t n, const char *node) { snprintf(buf, n, TOPST_NATS_GRID_SUBJECT_FMT, node); }

static void purge(const char *node) {
    char subj[128];
    subject_for(subj, sizeof subj, node);
    jsOptions o;
    jsOptions_Init(&o);
    o.Stream.Purge.Subject = subj;
    jsErrCode jerr = 0;
    natsStatus s = js_PurgeStream(js, TOPST_NATS_STREAM, &o, &jerr);
    if (s != NATS_OK) {
        fprintf(stderr, "purge %s: %s (%d); is `make services-up` running?\n", subj, natsStatus_GetText(s), (int)jerr);
        exit(2);
    }
}

typedef struct {
    char msg_id[160];
    uint8_t *data;
    int len;
} stored;

/* Reads every message stored on the node's subject, up to max. Returns the count. */
static int read_back(const char *node, stored *out, int max) {
    char subj[128];
    subject_for(subj, sizeof subj, node);
    jsSubOptions so;
    jsSubOptions_Init(&so);
    so.Ordered = true;
    natsSubscription *sub = NULL;
    jsErrCode jerr = 0;
    natsStatus s = js_SubscribeSync(&sub, js, subj, NULL, &so, &jerr);
    if (s != NATS_OK) {
        fprintf(stderr, "subscribe %s: %s (%d)\n", subj, natsStatus_GetText(s), (int)jerr);
        exit(2);
    }
    int n = 0;
    natsMsg *m = NULL;
    while (natsSubscription_NextMsg(&m, sub, 500) == NATS_OK) {
        if (n < max) {
            const char *id = "";
            natsMsgHeader_Get(m, TOPST_NATS_MSG_ID_HEADER, &id);
            snprintf(out[n].msg_id, sizeof out[n].msg_id, "%s", id);
            out[n].len = natsMsg_GetDataLength(m);
            out[n].data = malloc((size_t)out[n].len + 1);
            memcpy(out[n].data, natsMsg_GetData(m), (size_t)out[n].len);
        }
        n++;
        natsMsg_Destroy(m);
    }
    natsSubscription_Destroy(sub);
    return n;
}

static void free_stored(stored *s, int n) {
    for (int i = 0; i < n; i++) free(s[i].data);
}

static void node_name(char *buf, size_t n, const char *tag) { snprintf(buf, n, "test-%d-%s", (int)getpid(), tag); }

/* ---- cases ---- */

/* Five GridStates plus a repeat of the third: five stored, in order, bytes and Msg-Id intact,
 * all of them already stored when the publisher exits 0 at EOF. */
static void test_publish_dedupe_and_eof_drain(void) {
    char node[64];
    node_name(node, sizeof node, "ok");
    purge(node);
    bytes in = {0};
    uint8_t *enc[5];
    size_t enc_len[5];
    char ids[5][64];
    for (int i = 0; i < 5; i++) {
        snprintf(ids[i], sizeof ids[i], "evt-%d-%d", (int)getpid(), i);
        enc_len[i] = grid_state(ids[i], (uint64_t)i, &enc[i]);
        put_frame(&in, enc[i], enc_len[i]);
    }
    put_frame(&in, enc[2], enc_len[2]); /* a repeat: same event_id, same bytes */
    CHECK(run_pub(pub_url, node, &in, NULL) == TOPST_PUB_EXIT_OK);

    stored got[8];
    int n = read_back(node, got, 8);
    CHECK(n == 5);
    for (int i = 0; i < 5 && i < n; i++) {
        CHECK(strcmp(got[i].msg_id, ids[i]) == 0);
        CHECK(got[i].len == (int)enc_len[i] && memcmp(got[i].data, enc[i], enc_len[i]) == 0);
    }
    free_stored(got, n < 8 ? n : 8);
    for (int i = 0; i < 5; i++) free(enc[i]);
    free(in.buf);
    purge(node);
}

/* Empty stdin: exits 0 at once and stores nothing. */
static void test_empty_stdin(void) {
    char node[64];
    node_name(node, sizeof node, "empty");
    purge(node);
    CHECK(run_pub(pub_url, node, NULL, NULL) == TOPST_PUB_EXIT_OK);
    stored got[1];
    int n = read_back(node, got, 1);
    CHECK(n == 0);
    free_stored(got, n < 1 ? n : 1);
}

/* A bad frame after two good ones: exits FRAME, and the two good ones are still stored. */
static void test_bad_frame_drains_first(void) {
    char node[64];
    node_name(node, sizeof node, "badtail");
    purge(node);
    bytes in = {0};
    for (int i = 0; i < 2; i++) {
        char id[64];
        snprintf(id, sizeof id, "evt-%d-tail-%d", (int)getpid(), i);
        uint8_t *e;
        size_t n = grid_state(id, (uint64_t)i, &e);
        put_frame(&in, e, n);
        free(e);
    }
    put_len(&in, 0);
    CHECK(run_pub(pub_url, node, &in, NULL) == TOPST_PUB_EXIT_FRAME);
    stored got[4];
    int n = read_back(node, got, 4);
    CHECK(n == 2);
    free_stored(got, n < 4 ? n : 4);
    purge(node);
}

/* Every kind of bad frame exits FRAME and stores nothing. */
static void test_bad_frames(void) {
    char node[64];
    node_name(node, sizeof node, "bad");
    purge(node);
    uint8_t *e;
    size_t n;
    struct {
        const char *what;
        bytes in;
    } cases[7] = {{"length 0", {0}},        {"length > MAX_FRAME", {0}}, {"truncated prefix", {0}},
                  {"truncated body", {0}},  {"not a GridState", {0}},    {"empty event_id", {0}},
                  {"unprintable event_id", {0}}};
    put_len(&cases[0].in, 0);
    put_len(&cases[1].in, TOPST_NATS_MAX_FRAME + 1);
    put(&cases[2].in, "\0\0", 2);
    n = grid_state("evt-truncated", 1, &e);
    put_len(&cases[3].in, (uint32_t)n);
    put(&cases[3].in, e, n - 1);
    free(e);
    put_len(&cases[4].in, 3);
    put(&cases[4].in, "\xff\xff\xff", 3);
    n = grid_state("", 1, &e);
    put_frame(&cases[5].in, e, n);
    free(e);
    n = grid_state("evt with space", 1, &e);
    put_frame(&cases[6].in, e, n);
    free(e);
    for (int i = 0; i < 7; i++) {
        int st = run_pub(pub_url, node, &cases[i].in, NULL);
        if (st != TOPST_PUB_EXIT_FRAME) fprintf(stderr, "bad frame '%s': exit %d\n", cases[i].what, st);
        CHECK(st == TOPST_PUB_EXIT_FRAME);
        free(cases[i].in.buf);
    }
    stored got[1];
    int k = read_back(node, got, 1);
    CHECK(k == 0);
    free_stored(got, k < 1 ? k : 1);
}

static void test_usage(void) {
    CHECK(run_pub(NULL, "bev-01", NULL, NULL) == TOPST_PUB_EXIT_USAGE);
    CHECK(run_pub("", "bev-01", NULL, NULL) == TOPST_PUB_EXIT_USAGE);
    CHECK(run_pub(pub_url, "a.b", NULL, NULL) == TOPST_PUB_EXIT_USAGE);
    CHECK(run_pub(pub_url, "a*", NULL, NULL) == TOPST_PUB_EXIT_USAGE);
    CHECK(run_pub(pub_url, "", NULL, NULL) == TOPST_PUB_EXIT_USAGE);
    CHECK(run_pub(pub_url, "bev-01", NULL, "--extra") == TOPST_PUB_EXIT_USAGE);
}

static void test_cannot_connect(void) {
    CHECK(run_pub("nats://127.0.0.1:1", "bev-01", NULL, NULL) == TOPST_PUB_EXIT_NATS);
    CHECK(run_pub("nats://bev:wrong@127.0.0.1:4222", "bev-01", NULL, NULL) == TOPST_PUB_EXIT_NATS);
}

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: test_publisher <topst-publisher>\n");
        return 2;
    }
    signal(SIGPIPE, SIG_IGN);
    pub_bin = argv[1];
    if (getenv("TOPST_TEST_NATS_URL")) pub_url = getenv("TOPST_TEST_NATS_URL");
    if (getenv("TOPST_TEST_NATS_ADMIN_URL")) admin_url = getenv("TOPST_TEST_NATS_ADMIN_URL");
    natsStatus s = natsConnection_ConnectTo(&admin, admin_url);
    if (s != NATS_OK) {
        fprintf(stderr, "test_publisher: cannot reach NATS at %s (%s); run `make services-up`\n", admin_url,
                natsStatus_GetText(s));
        return 2;
    }
    if (natsConnection_JetStream(&js, admin, NULL) != NATS_OK) return 2;

    test_usage();
    test_cannot_connect();
    test_empty_stdin();
    test_publish_dedupe_and_eof_drain();
    test_bad_frame_drains_first();
    test_bad_frames();

    jsCtx_Destroy(js);
    natsConnection_Destroy(admin);
    nats_Close();
    if (failures) {
        fprintf(stderr, "test_publisher: %d failures\n", failures);
        return 1;
    }
    printf("test_publisher: ok\n");
    return 0;
}
