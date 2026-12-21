#include "tracker.h"

#include <string.h>

void tracker_init(tracker_t *t, int confirm_frames, int64_t unknown_timeout_ms, int64_t remaining_hold_ms)
{
    memset(t, 0, sizeof(*t));
    t->confirm_frames = confirm_frames < 1 ? 1 : confirm_frames;
    t->unknown_timeout_ms = unknown_timeout_ms;
    t->remaining_hold_ms = remaining_hold_ms;
    t->signal = SIG_UNKNOWN;
    t->cand = SIG_UNKNOWN;
    t->rem_value = -1;
    t->rem_cand = -1;
}

#define REM_ACQUIRE_FRAMES 2   /* 남은 초를 처음 잡을 때 필요한 연속 프레임 */
#define REM_RELOCK_FRAMES  12  /* 추적 중 예상과 다른 값으로 바꿀 때 필요한 연속 프레임 (10fps 에서 1.2초) */

static void reset_remaining(tracker_t *t)
{
    t->rem_value = -1;
    t->rem_cand = -1;
    t->rem_cand_count = 0;
}

static void set_signal(tracker_t *t, int sig, int64_t changed_at, float conf)
{
    t->signal = sig;
    t->changed_at_ms = changed_at;
    t->signal_conf = conf;
    t->cand = SIG_UNKNOWN;
    t->cand_count = 0;
    reset_remaining(t);
}

int tracker_remaining(const tracker_t *t, int64_t ts_ms)
{
    if (t->signal == SIG_UNKNOWN || t->rem_value < 0) return -1;
    int64_t dt = ts_ms - t->rem_ts;
    if (dt > t->remaining_hold_ms) return -1;
    int v = t->rem_value - (int)(dt / 1000);
    return v < 0 ? 0 : v;
}

static void update_remaining(tracker_t *t, int64_t ts, int r)
{
    int est = tracker_remaining(t, ts);
    /* 추정 그대로인 값은 바로 받는다 */
    if (est >= 0 && r == est) {
        t->rem_value = r;
        t->rem_ts = ts;
        t->rem_cand_count = 0;
        return;
    }
    /* 1초 줄어든 값은 두 프레임 연속이면 받는다 (한 프레임 오판독 "6"->"5" 로 1초 앞서 가는 것을 막는다) */
    if (est >= 0 && r == est - 1) {
        if (t->rem_cand == r && t->rem_cand_count > 0) {
            t->rem_value = r;
            t->rem_ts = ts;
            t->rem_cand_count = 0;
        } else {
            t->rem_cand = r;
            t->rem_cand_count = 1;
        }
        return;
    }
    /* 추정과 다른 값: 연속으로 나와야 받는다 (같거나 1초 줄어든 값끼리 연속으로 친다).
     *   추적 중이면 REM_RELOCK_FRAMES, 추적 전이면 REM_ACQUIRE_FRAMES.
     *   같은 신호 안에서 카운트다운은 올라가거나 건너뛰지 않으므로 그런 값은 대개 오판독이다
     *   (실측: "21" 의 "1" 을 놓쳐 "2" 로 0.8초 연속 읽음, 숫자가 바뀌는 순간 1초 올라감) */
    if (t->rem_cand >= 0 && (r == t->rem_cand || r == t->rem_cand - 1)) t->rem_cand_count++;
    else t->rem_cand_count = 1;
    t->rem_cand = r;
    if (t->rem_cand_count >= (est >= 0 ? REM_RELOCK_FRAMES : REM_ACQUIRE_FRAMES)) {
        t->rem_value = r;
        t->rem_ts = ts;
        t->rem_cand_count = 0;
    }
}

void tracker_update(tracker_t *t, int64_t ts, int obs_signal, float obs_conf, int obs_remaining)
{
    if (obs_signal != SIG_UNKNOWN) {
        if (obs_signal == t->signal) {
            t->last_seen_ms = ts;
            t->signal_conf = obs_conf;
            t->cand_count = 0;
        } else {
            if (obs_signal == t->cand && t->cand_count > 0) {
                t->cand_count++;
            } else {
                t->cand = obs_signal;
                t->cand_count = 1;
                t->cand_first_ms = ts;
            }
            if (t->cand_count >= t->confirm_frames) {
                set_signal(t, obs_signal, t->cand_first_ms, obs_conf);
                t->last_seen_ms = ts;
            }
        }
    } else {
        t->cand_count = 0; /* 연속성이 끊김 */
        if (t->signal != SIG_UNKNOWN && ts - t->last_seen_ms > t->unknown_timeout_ms)
            set_signal(t, SIG_UNKNOWN, ts, 0.0f);
    }

    /* 남은 초는 안정화된 색과 이번 프레임 색이 같을 때만 반영 */
    if (t->signal != SIG_UNKNOWN && obs_signal == t->signal && obs_remaining >= 0 && obs_remaining <= 99)
        update_remaining(t, ts, obs_remaining);
}
