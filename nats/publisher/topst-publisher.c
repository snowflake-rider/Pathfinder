/* topst-publisher: Pi160's GridState publisher (design doc › Mac mini › NATS path › Publisher and
 * transport). A child of the worker. The main thread reads frames from stdin into the queue; one
 * sender thread publishes them in order to JetStream and waits for each ack. At stdin EOF, or at
 * the first bad frame, it publishes what is queued and exits. Contracts: nats/include/topst_nats.h.
 */
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include <nats/nats.h>

#include "crosswalk.pb-c.h"
#include "publish_error.h"
#include "queue.h"
#include "topst_nats.h"

#define PUBLISH_WAIT_MS 2000
#define RETRY_SLEEP_US 200000
#define CONNECT_TIMEOUT_MS 2000
#define RECONNECT_WAIT_MS 500

static struct {
    pthread_mutex_t mu;
    pthread_cond_t cv;
    pub_queue q;
    bool input_done;
} S = {PTHREAD_MUTEX_INITIALIZER, PTHREAD_COND_INITIALIZER, {0}, false};

static jsCtx *js;
static char subject[256];
static uint64_t published, duplicates;
static volatile bool closing; /* set before the final destroy, so its disconnect is not logged */

static void logf_(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    fputs("topst-publisher: ", stderr);
    vfprintf(stderr, fmt, ap);
    fputc('\n', stderr);
    va_end(ap);
}

static void on_disconnected(natsConnection *nc, void *c) {
    (void)nc, (void)c;
    if (!closing) logf_("disconnected");
}
static void on_reconnected(natsConnection *nc, void *c) { (void)nc, (void)c, logf_("reconnected"); }
static void on_error(natsConnection *nc, natsSubscription *sub, natsStatus err, void *c) {
    (void)sub, (void)c;
    const char *text = NULL;
    natsConnection_GetLastError(nc, &text);
    logf_("async error: %s (%s)", natsStatus_GetText(err), text ? text : "");
}

/* Reads exactly n bytes. Returns n, or fewer only at EOF. -1 on a read error. */
static ssize_t read_full(int fd, uint8_t *buf, size_t n) {
    size_t got = 0;
    while (got < n) {
        ssize_t r = read(fd, buf + got, n - got);
        if (r == 0) break;
        if (r < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        got += (size_t)r;
    }
    return (ssize_t)got;
}

static bool valid_msg_id(const char *id) {
    if (id == NULL || id[0] == '\0' || strlen(id) > 128) return false;
    for (const char *p = id; *p; p++)
        if (*p <= 0x20 || *p >= 0x7f) return false;
    return true;
}

static bool valid_node_id(const char *id) {
    if (id[0] == '\0' || strlen(id) > 64) return false;
    for (const char *p = id; *p; p++)
        if (*p <= 0x20 || *p >= 0x7f || *p == '.' || *p == '*' || *p == '>') return false;
    return true;
}

typedef enum { FRAME_OK, FRAME_EOF, FRAME_BAD } frame_result;

/* Reads one frame from stdin into *out. */
static frame_result read_frame(pub_item *out) {
    uint8_t hdr[TOPST_NATS_LEN_BYTES];
    ssize_t r = read_full(STDIN_FILENO, hdr, sizeof hdr);
    if (r == 0) return FRAME_EOF;
    if (r != (ssize_t)sizeof hdr) {
        logf_("bad frame: truncated length prefix");
        return FRAME_BAD;
    }
    uint32_t len = (uint32_t)hdr[0] << 24 | (uint32_t)hdr[1] << 16 | (uint32_t)hdr[2] << 8 | hdr[3];
    if (len == 0 || len > TOPST_NATS_MAX_FRAME) {
        logf_("bad frame: length %u outside 1..%d", len, TOPST_NATS_MAX_FRAME);
        return FRAME_BAD;
    }
    uint8_t *data = malloc(len);
    if (data == NULL) abort();
    if (read_full(STDIN_FILENO, data, len) != (ssize_t)len) {
        logf_("bad frame: truncated body, want %u bytes", len);
        free(data);
        return FRAME_BAD;
    }
    Crosswalk__GridState *gs = crosswalk__grid_state__unpack(NULL, len, data);
    if (gs == NULL) {
        logf_("bad frame: not a GridState (%u bytes)", len);
        free(data);
        return FRAME_BAD;
    }
    bool ok = valid_msg_id(gs->event_id);
    char *msg_id = ok ? strdup(gs->event_id) : NULL;
    crosswalk__grid_state__free_unpacked(gs, NULL);
    if (!ok) {
        logf_("bad frame: empty or unprintable event_id");
        free(data);
        return FRAME_BAD;
    }
    *out = (pub_item){.msg_id = msg_id, .data = data, .len = len};
    return FRAME_OK;
}

/* Publishes one item, retrying until JetStream acks it. A retry after a lost ack is safe:
 * JetStream drops the repeat by its Nats-Msg-Id. Exits TOPST_PUB_EXIT_NATS only on a refusal that
 * publish_failure_is_fatal names; no responders after a server restart is retried. */
static void publish_until_acked(const pub_item *it) {
    jsPubOptions po;
    jsPubOptions_Init(&po);
    po.MsgId = it->msg_id;
    po.ExpectStream = TOPST_NATS_STREAM;
    po.MaxWait = PUBLISH_WAIT_MS;
    for (unsigned attempt = 0;; attempt++) {
        jsPubAck *ack = NULL;
        jsErrCode jerr = 0;
        natsStatus s = js_Publish(&ack, js, subject, it->data, (int)it->len, &po, &jerr);
        if (s == NATS_OK) {
            published++;
            if (ack->Duplicate) duplicates++;
            jsPubAck_Destroy(ack);
            return;
        }
        if (publish_failure_is_fatal(s, jerr)) {
            logf_("JetStream refused %s on %s: %s (err_code %d)", it->msg_id, subject,
                  natsStatus_GetText(s), (int)jerr);
            exit(TOPST_PUB_EXIT_NATS);
        }
        if (attempt % 25 == 0) logf_("publish %s failed: %s; retrying", it->msg_id, natsStatus_GetText(s));
        usleep(RETRY_SLEEP_US);
    }
}

static void *sender(void *arg) {
    (void)arg;
    for (;;) {
        pub_item it;
        pthread_mutex_lock(&S.mu);
        while (S.q.count == 0 && !S.input_done) pthread_cond_wait(&S.cv, &S.mu);
        int have = pubq_pop(&S.q, &it);
        pthread_mutex_unlock(&S.mu);
        if (!have) return NULL; /* input done and queue empty */
        publish_until_acked(&it);
        pub_item_free(&it);
    }
}

static natsConnection *connect_nats(const char *url) {
    natsOptions *o = NULL;
    natsConnection *nc = NULL;
    if (natsOptions_Create(&o) != NATS_OK || natsOptions_SetURL(o, url) != NATS_OK) {
        logf_("bad %s", TOPST_NATS_ENV_URL);
        exit(TOPST_PUB_EXIT_USAGE);
    }
    natsOptions_SetName(o, "topst-publisher");
    natsOptions_SetTimeout(o, CONNECT_TIMEOUT_MS);
    natsOptions_SetMaxReconnect(o, -1);
    natsOptions_SetReconnectWait(o, RECONNECT_WAIT_MS);
    natsOptions_SetDisconnectedCB(o, on_disconnected, NULL);
    natsOptions_SetReconnectedCB(o, on_reconnected, NULL);
    natsOptions_SetErrorHandler(o, on_error, NULL);
    natsStatus s = natsConnection_Connect(&nc, o);
    natsOptions_Destroy(o);
    if (s != NATS_OK) {
        logf_("cannot connect: %s", natsStatus_GetText(s));
        exit(TOPST_PUB_EXIT_NATS);
    }
    return nc;
}

int main(int argc, char **argv) {
    (void)argv;
    signal(SIGPIPE, SIG_IGN);
    const char *url = getenv(TOPST_NATS_ENV_URL);
    const char *node = getenv(TOPST_NATS_ENV_NODE_ID);
    if (node == NULL) node = TOPST_NATS_BEV_NODE_ID;
    if (argc != 1 || url == NULL || url[0] == '\0' || !valid_node_id(node)) {
        logf_("usage: %s=nats://user:pass@host:%d [%s=node] topst-publisher < frames", TOPST_NATS_ENV_URL,
              TOPST_NATS_PORT, TOPST_NATS_ENV_NODE_ID);
        return TOPST_PUB_EXIT_USAGE;
    }
    snprintf(subject, sizeof subject, TOPST_NATS_GRID_SUBJECT_FMT, node);
    if (pubq_init(&S.q, TOPST_NATS_QUEUE_SIZE) != 0) abort();

    natsConnection *nc = connect_nats(url);
    if (natsConnection_JetStream(&js, nc, NULL) != NATS_OK) {
        logf_("no JetStream context");
        return TOPST_PUB_EXIT_NATS;
    }

    pthread_t th;
    if (pthread_create(&th, NULL, sender, NULL) != 0) abort();

    int status = TOPST_PUB_EXIT_OK;
    for (;;) {
        pub_item it;
        frame_result fr = read_frame(&it);
        if (fr != FRAME_OK) {
            if (fr == FRAME_BAD) status = TOPST_PUB_EXIT_FRAME;
            break;
        }
        pthread_mutex_lock(&S.mu);
        if (pubq_push(&S.q, it)) logf_("queue full: dropped the oldest (%llu so far)", (unsigned long long)S.q.dropped);
        pthread_cond_signal(&S.cv);
        pthread_mutex_unlock(&S.mu);
    }

    /* Drain: the sender publishes what is queued, then returns. */
    pthread_mutex_lock(&S.mu);
    S.input_done = true;
    pthread_cond_signal(&S.cv);
    pthread_mutex_unlock(&S.mu);
    pthread_join(th, NULL);

    logf_("exit %d: published %llu (%llu duplicates), dropped %llu", status, (unsigned long long)published,
          (unsigned long long)duplicates, (unsigned long long)S.q.dropped);
    pubq_free(&S.q);
    closing = true;
    jsCtx_Destroy(js);
    natsConnection_Destroy(nc);
    nats_Close();
    return status;
}
