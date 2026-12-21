#ifndef TRACKER_H
#define TRACKER_H

#include <stdint.h>

/* crosswalk.proto 의 Signal enum 값과 같다 */
enum { SIG_UNKNOWN = 0, SIG_RED = 1, SIG_GREEN = 2 };

/*
 * 프레임마다 흔들리는 검출 결과를 안정화한다.
 *  - 신호 색: 같은 새 색이 confirm_frames 프레임 연속 보여야 바꾼다.
 *             changed_at 은 그 새 색이 처음 보인 프레임 시각.
 *             unknown_timeout_ms 동안 아무 색도 안 보이면 UNKNOWN (초록 점멸은 이 시간보다 짧아야 함).
 *  - 남은 초: 지금 추정값과 ±1 이내면 바로 받고, 크게 다르면 2프레임 연속 같아야 받는다.
 *             잠깐 못 읽으면 마지막 값에서 경과 시간만큼 빼서 hold_ms 동안 추정값을 낸다.
 */
typedef struct {
    int confirm_frames;
    int64_t unknown_timeout_ms;
    int64_t remaining_hold_ms;

    int signal;
    float signal_conf;
    int64_t changed_at_ms;
    int64_t last_seen_ms;

    int cand;
    int cand_count;
    int64_t cand_first_ms;

    int rem_value;      /* -1: 없음 */
    int64_t rem_ts;
    int rem_cand;
    int rem_cand_count;
} tracker_t;

void tracker_init(tracker_t *t, int confirm_frames, int64_t unknown_timeout_ms, int64_t remaining_hold_ms);
/* obs_signal: SIG_*, obs_remaining: 이번 프레임에서 읽은 남은 초 (못 읽으면 -1) */
void tracker_update(tracker_t *t, int64_t ts_ms, int obs_signal, float obs_conf, int obs_remaining);
int tracker_remaining(const tracker_t *t, int64_t ts_ms);

#endif
