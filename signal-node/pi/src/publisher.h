#ifndef PUBLISHER_H
#define PUBLISHER_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    int64_t ts_ms;
    int signal;           /* SIG_* */
    int remaining_s;      /* -1 = 모름 */
    int64_t changed_at_ms;
    float signal_conf;
    uint32_t frame_seq;
    int32_t infer_rtt_ms;
    int32_t latency_ms;
} signal_state_t;

typedef struct publisher publisher_t;

/* dry_run 이면 NATS 에 연결하지 않고 stdout 에 한 줄씩 출력한다 */
publisher_t *publisher_open(const char *url, const char *node_id, bool dry_run);
/* crosswalk.hh.<node_id>.state */
int publisher_send_state(publisher_t *p, const signal_state_t *s);
/* hb.<node_id> (다른 스레드에서 호출해도 된다) */
int publisher_send_heartbeat(publisher_t *p, bool online, float fps);
void publisher_close(publisher_t *p);

#endif
