/*
 * 하드웨어 없이 돌리는 단위 테스트
 *   - sevenseg: 7-segment 숫자를 합성해 그려 0~99 판독 (꺼진 세그먼트도 어둡게 보이는 표시기 가정)
 *   - tracker : 신호 전환/점멸/남은 초 안정화
 */
#include "sevenseg.h"
#include "tracker.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int g_fail = 0;
#define CHECK(cond, ...) do { if (!(cond)) { g_fail++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

/* ---------- 합성 이미지 ---------- */
static const uint8_t SEGS[10] = { 0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F };

static unsigned g_rng = 12345;
static int rnd(int n) { g_rng = g_rng * 1103515245u + 12345u; return (int)((g_rng >> 16) % (unsigned)n); }

static void fill_rect(uint8_t *img, int W, int H, float x0, float y0, float x1, float y1, const uint8_t c[3])
{
    for (int y = (int)y0; y < (int)y1; y++)
        for (int x = (int)x0; x < (int)x1; x++) {
            if (x < 0 || y < 0 || x >= W || y >= H) continue;
            memcpy(img + ((size_t)y * W + x) * 3, c, 3);
        }
}

/* 자리 60x100 단위, 굵기 12, 자리 간격 20 */
static void draw_digit(uint8_t *img, int W, int H, float ox, float oy, float s, int pattern,
                       const uint8_t on[3], const uint8_t ghost[3])
{
    /* x0,y0,x1,y1 (자리 좌표) */
    static const float R[7][4] = {
        { 8, 0, 52, 12 },  /* a */
        { 48, 8, 60, 48 }, /* b */
        { 48, 52, 60, 92 },/* c */
        { 8, 88, 52, 100 },/* d */
        { 0, 52, 12, 92 }, /* e */
        { 0, 8, 12, 48 },  /* f */
        { 8, 44, 52, 56 }, /* g */
    };
    for (int i = 0; i < 7; i++) {
        const uint8_t *c = (pattern >> i) & 1 ? on : ghost;
        fill_rect(img, W, H, ox + R[i][0] * s, oy + R[i][1] * s, ox + R[i][2] * s, oy + R[i][3] * s, c);
    }
}

/*
 * LED 점 방식 (팀 시뮬레이터 Realistic 모드): 가장자리를 따라 점 한 줄로 세그먼트를 그린다.
 * 꺼진 점은 그리지 않는다. 높이 100 단위, 자리 폭 dw, 점 지름 dot, 점 간격 step.
 * '1' 은 자리 오른쪽(b,c) 한 줄이라 옆 숫자와의 틈이 좁다 (실제 화면의 "15").
 */
static void draw_digit_dots(uint8_t *img, int W, int H, float ox, float oy, float s, int pattern,
                            const uint8_t on[3], float dw, float dot_u, float step_u, const uint8_t *halo)
{
    /* 세그먼트 양 끝점 (자리 좌표) */
    const float L[7][4] = {
        { 0, 0, dw, 0 },     /* a */
        { dw, 0, dw, 50 },   /* b */
        { dw, 50, dw, 100 }, /* c */
        { 0, 100, dw, 100 }, /* d */
        { 0, 50, 0, 100 },   /* e */
        { 0, 0, 0, 50 },     /* f */
        { 0, 50, dw, 50 },   /* g */
    };
    const float dot = dot_u * s, step = step_u * s, hr = 2.5f * s;
    /* pass 0: 번짐(halo), pass 1: 점 중심 — 번짐이 이웃 점 중심을 덮지 않게 나눠 그린다 */
    for (int pass = halo ? 0 : 1; pass < 2; pass++)
        for (int i = 0; i < 7; i++) {
            if (!((pattern >> i) & 1)) continue;
            float dx = L[i][2] - L[i][0], dy = L[i][3] - L[i][1];
            float len = (dx > 0 ? dx : dy) * s;
            int n = (int)(len / step + 0.5f);
            for (int k = 0; k <= n; k++) {
                float t = n ? (float)k / (float)n : 0;
                float cx = ox + (L[i][0] + dx * t) * s, cy = oy + (L[i][1] + dy * t) * s;
                if (pass == 0) fill_rect(img, W, H, cx - hr, cy - hr, cx + dot + hr, cy + dot + hr, halo);
                else fill_rect(img, W, H, cx, cy, cx + dot, cy + dot, on);
            }
        }
}

static void add_noise(uint8_t *img, int W, int H, int amp)
{
    for (int i = 0; i < W * H * 3; i++) {
        int v = img[i] + rnd(2 * amp + 1) - amp;
        img[i] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
    }
}

/* 카메라가 비스듬할 때처럼 글자를 기울인다: 행 y 를 sh*(y-cy) 만큼 가로로 민다 (선형 보간) */
static void shear_image(uint8_t *img, uint8_t *tmp, int W, int H, float sh, float cy)
{
    memcpy(tmp, img, (size_t)W * H * 3);
    for (int y = 0; y < H; y++) {
        float d = sh * ((float)y - cy);
        int di = (int)floorf(d);
        float f = d - (float)di;
        for (int x = 0; x < W; x++) {
            int sa = x - di, sb = x - di - 1; /* x 위치 = (1-f)*src[x-di] + f*src[x-di-1] */
            if (sa < 0) sa = 0;
            if (sa >= W) sa = W - 1;
            if (sb < 0) sb = 0;
            if (sb >= W) sb = W - 1;
            for (int c = 0; c < 3; c++) {
                float v = (1.0f - f) * tmp[((size_t)y * W + sa) * 3 + c] + f * tmp[((size_t)y * W + sb) * 3 + c];
                img[((size_t)y * W + x) * 3 + c] = (uint8_t)(v + 0.5f);
            }
        }
    }
}

static int test_sevenseg(void)
{
    const int W = 320, H = 200;
    uint8_t *img = malloc((size_t)W * H * 3);
    uint8_t *tmp = malloc((size_t)W * H * 3);
    const uint8_t red[3] = { 235, 40, 30 }, green[3] = { 20, 225, 120 }, ghost[3] = { 30, 30, 30 };
    const uint8_t bg[3] = { 5, 5, 5 };
    /* LED 번짐: 실측 색 점수 70~90 정도 */
    const uint8_t halo_r[3] = { 110, 25, 22 }, halo_g[3] = { 22, 108, 45 };
    int total = 0, ok = 0;
    float scales[] = { 0.5f, 0.8f, 1.2f };
    /* 실측: 비스듬한 카메라에서 숫자 높이 145px 당 약 15px 기울어짐 (0.1) */
    float shears[] = { 0.0f, 0.12f, -0.12f };

    /* 0: 굵은 막대 + 유령 세그먼트
     * 1: LED 점, 넓은 숫자 (폭 60, 자리 간격 20)
     * 2: LED 점 + 번짐, 팀 시뮬레이터 실측 (스크린샷 "15", 높이 165px 기준):
     *    숫자 폭 46, "1" 열과 옆 숫자 왼쪽 열 간격 9.7 (점 하나 빠진 자리), 점 4, 점 간격 4.85 */
    static const float DW[3] = { 60, 60, 46 }, GAP[3] = { 20, 20, 9.7f };
    static const float DOT[3] = { 0, 3.5f, 4.0f }, STEP[3] = { 0, 5.5f, 4.85f };
    static const char *STYLE_NAME[3] = { "bars", "dots", "sim" };
    for (int shi = 0; shi < 3; shi++)
    for (int style = 0; style < 3; style++)
    for (int si = 0; si < 3; si++)
        for (int color = 0; color < 2; color++)
            for (int lead = 0; lead < 2; lead++)
                for (int v = 0; v <= 99; v++) {
                    float s = scales[si];
                    /* 팀 시뮬레이터 글꼴은 "1" 과 옆 숫자 틈이 높이의 5.5% 라서 숫자 높이 50px 에서는
                       틈이 2~3px 로 점 사이 틈과 구분되지 않는다. 설치 조건(숫자 높이 80px 이상)만 검사. */
                    if (style == 2 && s < 0.8f) continue;
                    /* 숫자 높이 50px 을 기울이면 1~2px 점이 보간으로 뭉개져 정보가 사라진다.
                       기울기 보정은 설치 조건(80px 이상)에서만 검사한다. */
                    if (shears[shi] != 0.0f && s < 0.8f) continue;
                    fill_rect(img, W, H, 0, 0, (float)W, (float)H, bg);
                    float ox = 40, oy = 30;
                    int tens = v / 10, ones = v % 10;
                    const uint8_t *on = color ? green : red;
                    int pat0 = (tens == 0 && !lead) ? 0 : SEGS[tens];
                    if (style == 0) {
                        draw_digit(img, W, H, ox, oy, s, pat0, on, ghost);
                        draw_digit(img, W, H, ox + 80 * s, oy, s, SEGS[ones], on, ghost);
                    } else {
                        float dw = DW[style], pitch = DW[style] + GAP[style];
                        const uint8_t *halo = style == 2 ? (color ? halo_g : halo_r) : NULL;
                        draw_digit_dots(img, W, H, ox, oy, s, pat0, on, dw, DOT[style], STEP[style], halo);
                        draw_digit_dots(img, W, H, ox + pitch * s, oy, s, SEGS[ones], on, dw, DOT[style], STEP[style], halo);
                    }
                    float sh = shears[shi];
                    if (sh != 0.0f) shear_image(img, tmp, W, H, sh, oy + 50 * s);
                    add_noise(img, W, H, 12);

                    /* YOLO 박스 흉내: 표시창 전체 + 약간의 흔들림 */
                    float jx = (float)(rnd(7) - 3), jy = (float)(rnd(7) - 3);
                    float lean = fabsf(sh) * 50 * s; /* 기울어 삐져나온 폭 */
                    float bx1 = ox - 6 - lean + jx, by1 = oy - 6 + jy;
                    float bx2 = ox + (2 * DW[style] + GAP[style]) * s + 6 + lean + jx, by2 = oy + 100 * s + 6 + jy;

                    ss_result_t r;
                    sevenseg_read(img, W, H, bx1, by1, bx2, by2, color ? SS_COLOR_GREEN : SS_COLOR_RED, &r);
                    total++;
                    if (r.value == v) ok++;
#ifdef SEVENSEG_DEBUG
                    else if (getenv("SS_DEBUG") && atoi(getenv("SS_DEBUG")) == total) {
                        extern int ss_debug;
                        ss_debug = 1;
                        sevenseg_read(img, W, H, bx1, by1, bx2, by2, color ? SS_COLOR_GREEN : SS_COLOR_RED, &r);
                        ss_debug = 0;
                    }
#endif
                    else printf("  sevenseg 오답 #%d: %s scale=%.1f shear=%.2f %s lead=%d 정답=%02d 읽음=%d (digits %d,%d pat %02x,%02x est %.3f)\n",
                                total, STYLE_NAME[style], s, sh, color ? "green" : "red", lead, v, r.value,
                                r.digits[0], r.digits[1],
                                r.patterns[0], r.patterns[1], r.shear);
                }

    /* 숫자가 꺼져 있으면 실패해야 한다 */
    fill_rect(img, W, H, 0, 0, (float)W, (float)H, bg);
    draw_digit(img, W, H, 40, 30, 1, 0, red, ghost);
    draw_digit(img, W, H, 120, 30, 1, 0, red, ghost);
    ss_result_t r;
    CHECK(sevenseg_read(img, W, H, 34, 24, 186, 136, SS_COLOR_RED, &r) != 0, "빈 표시창인데 %d 로 읽음", r.value);

    /* 빨강 숫자를 초록 기준으로 읽으면 안 된다 */
    draw_digit(img, W, H, 40, 30, 1, SEGS[1], red, ghost);
    draw_digit(img, W, H, 120, 30, 1, SEGS[5], red, ghost);
    CHECK(sevenseg_read(img, W, H, 34, 24, 186, 136, SS_COLOR_GREEN, &r) != 0, "색이 다른데 %d 로 읽음", r.value);
    CHECK(sevenseg_read(img, W, H, 34, 24, 186, 136, SS_COLOR_RED, &r) == 0 && r.value == 15, "15 를 %d 로 읽음", r.value);

    printf("sevenseg: %d/%d 정답\n", ok, total);
    /* 기울기 보정을 넣은 뒤 숫자 높이 80~130px 에서 기울어진 한 자리 숫자("0","8" 등)를 두 자리로
       잘못 나누는 경우가 0.1% 미만 남는다. 오답은 위에 모두 출력하고, 0.1% 를 넘으면 실패로 본다.
       (실제 노드는 연속 프레임 확정으로 한두 프레임 오답을 걸러 낸다) */
    CHECK(ok * 1000 >= total * 999, "sevenseg 정답률 99.9%% 미달 (%d/%d)", ok, total);
    free(img);
    free(tmp);
    return 0;
}

static int test_tracker(void)
{
    tracker_t t;
    tracker_init(&t, 2, 1500, 3000);
    int64_t ts = 1000000;

    /* 첫 프레임만으로는 확정하지 않는다 */
    tracker_update(&t, ts, SIG_RED, 0.9f, 20);
    CHECK(t.signal == SIG_UNKNOWN, "1프레임만에 확정됨");
    tracker_update(&t, ts += 200, SIG_RED, 0.9f, 20);
    CHECK(t.signal == SIG_RED, "2프레임 뒤 RED 아님");
    CHECK(t.changed_at_ms == 1000000, "changed_at 이 첫 프레임 시각이 아님");

    /* 남은 초: 두 프레임 연속 같아야 처음 값을 받는다 */
    tracker_update(&t, ts += 200, SIG_RED, 0.9f, 20);
    CHECK(tracker_remaining(&t, ts) == 20, "remaining=%d (20 기대)", tracker_remaining(&t, ts));

    /* 한 프레임 오판독(80)은 무시 */
    tracker_update(&t, ts += 200, SIG_RED, 0.9f, 80);
    CHECK(tracker_remaining(&t, ts) == 20, "오판독 반영됨: %d", tracker_remaining(&t, ts));

    /* 숫자를 못 읽어도 시간이 지나면 추정값이 줄어든다 */
    tracker_update(&t, ts += 1100, SIG_RED, 0.9f, -1);
    CHECK(tracker_remaining(&t, ts) == 19, "추정값=%d (19 기대)", tracker_remaining(&t, ts));
    tracker_update(&t, ts += 3000, SIG_RED, 0.9f, -1);
    CHECK(tracker_remaining(&t, ts) == -1, "hold 시간이 지났는데 %d", tracker_remaining(&t, ts));

    /* 초록 전환: 중간에 미검출 프레임이 끼면 연속이 끊긴다 */
    tracker_update(&t, ts += 200, SIG_GREEN, 0.8f, 15);
    tracker_update(&t, ts += 200, SIG_UNKNOWN, 0, -1);
    tracker_update(&t, ts += 200, SIG_GREEN, 0.8f, 15);
    CHECK(t.signal == SIG_RED, "연속이 끊겼는데 전환됨");
    int64_t first_green = ts;
    tracker_update(&t, ts += 200, SIG_GREEN, 0.8f, 15);
    CHECK(t.signal == SIG_GREEN && t.changed_at_ms == first_green, "GREEN 전환/changed_at 오류");
    CHECK(tracker_remaining(&t, ts) == -1, "색이 바뀌었는데 이전 남은 초가 남음");

    /* 초록 점멸(0.5초 꺼짐)은 UNKNOWN 으로 바뀌지 않는다 */
    tracker_update(&t, ts += 500, SIG_UNKNOWN, 0, -1);
    CHECK(t.signal == SIG_GREEN, "점멸 중 UNKNOWN 으로 바뀜");
    tracker_update(&t, ts += 500, SIG_GREEN, 0.8f, 4);

    /* 신호가 1.5초 넘게 안 보이면 UNKNOWN */
    tracker_update(&t, ts += 1000, SIG_UNKNOWN, 0, -1);
    tracker_update(&t, ts += 600, SIG_UNKNOWN, 0, -1);
    CHECK(t.signal == SIG_UNKNOWN, "오래 안 보였는데 UNKNOWN 아님");

    /* 실측 오판독 1: 카운트다운 22 -> 21 에서 "1" 을 놓쳐 "2" 를 10fps 로 8프레임 연속 읽음 */
    tracker_init(&t, 2, 1500, 3000);
    ts = 2000000;
    for (int i = 0; i < 3; i++) tracker_update(&t, ts += 100, SIG_RED, 0.9f, 22);
    CHECK(tracker_remaining(&t, ts) == 22, "22 를 못 잡음: %d", tracker_remaining(&t, ts));
    for (int i = 0; i < 8; i++) tracker_update(&t, ts += 100, SIG_RED, 0.9f, 2);
    CHECK(tracker_remaining(&t, ts) >= 21, "0.8초 오판독 2 가 반영됨: %d", tracker_remaining(&t, ts));
    tracker_update(&t, ts += 100, SIG_RED, 0.9f, 21);
    tracker_update(&t, ts += 100, SIG_RED, 0.9f, 21); /* 1초 줄어든 값은 두 프레임 연속이어야 받는다 */
    CHECK(tracker_remaining(&t, ts) == 21, "21 로 돌아오지 않음: %d", tracker_remaining(&t, ts));

    /* 실측 오판독 2: 숫자가 바뀌는 순간 1초 올라간 값(17 -> 18)은 받지 않는다 */
    tracker_update(&t, ts += 100, SIG_RED, 0.9f, 22);
    tracker_update(&t, ts += 100, SIG_RED, 0.9f, 22);
    CHECK(tracker_remaining(&t, ts) == 21, "올라간 값이 반영됨: %d", tracker_remaining(&t, ts));

    /* 한 프레임만 1초 줄어든 오판독(6 사이에 낀 5)은 받지 않는다 */
    tracker_update(&t, ts += 100, SIG_RED, 0.9f, 20);
    tracker_update(&t, ts += 100, SIG_RED, 0.9f, 20);
    tracker_update(&t, ts += 100, SIG_RED, 0.9f, 19);
    tracker_update(&t, ts += 100, SIG_RED, 0.9f, 20);
    CHECK(tracker_remaining(&t, ts) == 20, "한 프레임 오판독 19 가 반영됨: %d", tracker_remaining(&t, ts));

    /* 정상 카운트다운은 그대로 따라간다 */
    for (int v = 20; v >= 15; v--)
        for (int i = 0; i < 10; i++) tracker_update(&t, ts += 100, SIG_RED, 0.9f, v);
    CHECK(tracker_remaining(&t, ts) == 15, "카운트다운을 못 따라감: %d", tracker_remaining(&t, ts));

    /* 오판독이 아니라 정말 값이 바뀐 경우(1.2초 넘게 계속)는 결국 받아들인다 */
    for (int i = 0; i < 13; i++) tracker_update(&t, ts += 100, SIG_RED, 0.9f, 40);
    CHECK(tracker_remaining(&t, ts) == 40, "계속된 새 값을 받지 않음: %d", tracker_remaining(&t, ts));

    printf("tracker: 완료\n");
    return 0;
}

int main(void)
{
    test_sevenseg();
    test_tracker();
    if (g_fail) { printf("\n실패 %d건\n", g_fail); return 1; }
    printf("\n모든 테스트 통과\n");
    return 0;
}
