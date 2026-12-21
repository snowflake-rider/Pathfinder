#include "publisher.h"
#include "tracker.h"
#include "util.h"
#include "crosswalk.pb-c.h"

#include <nats/nats.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct publisher {
    natsConnection *conn;
    natsOptions *opts;
    bool dry_run;
    char node_id[64];
    char subj_state[128];
    char subj_hb[128];
    pthread_mutex_t lock;
};

static const char *signal_name(int s)
{
    return s == SIG_RED ? "RED" : s == SIG_GREEN ? "GREEN" : "UNKNOWN";
}

static void on_disconnected(natsConnection *nc, void *closure)
{
    (void)nc; (void)closure;
    LOGW("NATS 연결 끊김 (자동 재연결 시도 중)");
}

static void on_reconnected(natsConnection *nc, void *closure)
{
    (void)nc; (void)closure;
    LOGI("NATS 재연결됨");
}

static void on_connected(natsConnection *nc, void *closure)
{
    (void)nc; (void)closure;
    LOGI("NATS 연결됨");
}

publisher_t *publisher_open(const char *url, const char *node_id, bool dry_run)
{
    publisher_t *p = calloc(1, sizeof(*p));
    if (!p) return NULL;
    p->dry_run = dry_run;
    snprintf(p->node_id, sizeof(p->node_id), "%s", node_id);
    snprintf(p->subj_state, sizeof(p->subj_state), "crosswalk.hh.%s.state", node_id);
    snprintf(p->subj_hb, sizeof(p->subj_hb), "hb.%s", node_id);
    pthread_mutex_init(&p->lock, NULL);
    if (dry_run) {
        LOGI("dry-run: NATS 대신 stdout 으로 출력합니다");
        return p;
    }

    natsStatus s = natsOptions_Create(&p->opts);
    if (s == NATS_OK) s = natsOptions_SetURL(p->opts, url);
    if (s == NATS_OK) s = natsOptions_SetName(p->opts, p->node_id);
    if (s == NATS_OK) s = natsOptions_SetAllowReconnect(p->opts, true);
    if (s == NATS_OK) s = natsOptions_SetMaxReconnect(p->opts, -1);      /* 무한 재시도 */
    if (s == NATS_OK) s = natsOptions_SetReconnectWait(p->opts, 500);
    if (s == NATS_OK) s = natsOptions_SetDisconnectedCB(p->opts, on_disconnected, NULL);
    if (s == NATS_OK) s = natsOptions_SetReconnectedCB(p->opts, on_reconnected, NULL);
    /* 서버가 아직 안 떠 있어도 시작하고, 백그라운드에서 계속 연결을 시도한다 */
    if (s == NATS_OK) s = natsOptions_SetRetryOnFailedConnect(p->opts, true, on_connected, NULL);
    if (s != NATS_OK) {
        LOGE("NATS 옵션 설정 실패: %s", natsStatus_GetText(s));
        publisher_close(p);
        return NULL;
    }
    s = natsConnection_Connect(&p->conn, p->opts);
    if (s == NATS_NOT_YET_CONNECTED) {
        LOGW("NATS 서버(%s)에 아직 연결되지 않음, 백그라운드에서 재시도합니다", url);
    } else if (s != NATS_OK) {
        LOGE("NATS 연결 실패: %s", natsStatus_GetText(s));
        publisher_close(p);
        return NULL;
    }
    return p;
}

/* 연결이 끊긴 동안의 메시지는 버린다. 재연결 후 지난 신호가 한꺼번에 나가면 SERVER 판단이 꼬인다. */
static int publish(publisher_t *p, const char *subj, const uint8_t *buf, size_t len)
{
    if (!p->conn || natsConnection_Status(p->conn) != NATS_CONN_STATUS_CONNECTED) return -1;
    natsStatus s = natsConnection_Publish(p->conn, subj, buf, (int)len);
    if (s != NATS_OK) {
        LOGD("publish %s 실패: %s", subj, natsStatus_GetText(s));
        return -1;
    }
    return 0;
}

int publisher_send_state(publisher_t *p, const signal_state_t *st)
{
    if (p->dry_run) {
        pthread_mutex_lock(&p->lock);
        printf("{\"subject\":\"%s\",\"node_id\":\"%s\",\"ts_ms\":%lld,\"signal\":\"%s\",\"remaining_s\":%d,"
               "\"changed_at_ms\":%lld,\"signal_conf\":%.2f,\"frame_seq\":%u,\"infer_rtt_ms\":%d,\"latency_ms\":%d}\n",
               p->subj_state, p->node_id, (long long)st->ts_ms, signal_name(st->signal), st->remaining_s,
               (long long)st->changed_at_ms, st->signal_conf, st->frame_seq, st->infer_rtt_ms, st->latency_ms);
        fflush(stdout);
        pthread_mutex_unlock(&p->lock);
        return 0;
    }

    Crosswalk__SignalState msg = CROSSWALK__SIGNAL_STATE__INIT;
    msg.node_id = p->node_id;
    msg.ts_ms = st->ts_ms;
    msg.signal = (Crosswalk__Signal)st->signal;
    msg.remaining_s = st->remaining_s;
    msg.changed_at_ms = st->changed_at_ms;
    msg.signal_conf = st->signal_conf;
    msg.frame_seq = st->frame_seq;
    msg.infer_rtt_ms = st->infer_rtt_ms;
    msg.latency_ms = st->latency_ms;

    uint8_t buf[256];
    size_t len = crosswalk__signal_state__get_packed_size(&msg);
    if (len > sizeof(buf)) return -1;
    crosswalk__signal_state__pack(&msg, buf);
    return publish(p, p->subj_state, buf, len);
}

int publisher_send_heartbeat(publisher_t *p, bool online, float fps)
{
    int64_t ts = now_ms();
    if (p->dry_run) {
        pthread_mutex_lock(&p->lock);
        printf("{\"subject\":\"%s\",\"node_id\":\"%s\",\"ts_ms\":%lld,\"online\":%s,\"fps\":%.2f}\n",
               p->subj_hb, p->node_id, (long long)ts, online ? "true" : "false", fps);
        fflush(stdout);
        pthread_mutex_unlock(&p->lock);
        return 0;
    }
    Crosswalk__Heartbeat msg = CROSSWALK__HEARTBEAT__INIT;
    msg.node_id = p->node_id;
    msg.ts_ms = ts;
    msg.online = online;
    msg.fps = fps;
    uint8_t buf[128];
    size_t len = crosswalk__heartbeat__get_packed_size(&msg);
    if (len > sizeof(buf)) return -1;
    crosswalk__heartbeat__pack(&msg, buf);
    return publish(p, p->subj_hb, buf, len);
}

void publisher_close(publisher_t *p)
{
    if (!p) return;
    if (p->conn) {
        natsConnection_FlushTimeout(p->conn, 500);
        natsConnection_Destroy(p->conn);
    }
    if (p->opts) natsOptions_Destroy(p->opts);
    pthread_mutex_destroy(&p->lock);
    free(p);
}
