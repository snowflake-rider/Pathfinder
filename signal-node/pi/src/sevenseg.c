/*
 * 7-segment 두 자리 숫자 판독 (학습 없음, 규칙 기반)
 *
 * 1. 박스를 조금 넓혀 잘라내고, 픽셀마다 '그 색으로 켜진 정도' 점수를 매긴다.
 *    빨강: R - max(G,B),  초록: G - R  -> 흰 반사광·회색 유령 세그먼트는 0 에 가깝다.
 * 2. Otsu 로 임계값을 잡아 켜진 픽셀 마스크를 만들고, 팽창(dilation)으로
 *    LED 점 사이 빈틈을 메운다 (점으로 된 표시기 대응).
 * 3. 행 투영으로 숫자의 위아래 범위, 열 투영으로 자리(덩어리)를 나눈다.
 * 4. 각 자리의 7개 세그먼트 영역에서, 세그먼트 방향으로 몇 % 가 이어져 켜져 있는지 보고
 *    켜짐/꺼짐을 정한다 (굵은 막대든 점 한 줄짜리 가는 선이든 같은 기준).
 *    폭이 좁은 덩어리는 '1' 로 본다.
 */
#include "sevenseg.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>
#ifdef SEVENSEG_DEBUG
#include <stdio.h>
int ss_debug = 0;
#endif

#define MIN_THRESHOLD 35     /* 이보다 약한 색 점수는 켜진 것으로 보지 않음 */
#define BOX_PAD_RATIO 0.06f  /* YOLO 박스가 숫자 끝을 자를 수 있어 여유를 둔다 */
#define PEAK_TOP      0.003f /* 이 비율의 가장 밝은 화소 밝기를 LED 최대 밝기로 본다 */
#define SEG_ON_RATIO  0.5f   /* 세그먼트 길이 방향으로 이 비율 이상 켜져 있으면 ON */
#define HALO_CUT      0.85f  /* 가장 밝은 점 밝기의 이 비율 미만은 번짐으로 본다 (웹캠 초록 LED 번짐 실측으로 0.6->0.85) */
#define SHEAR_MAX     0.35f  /* 찾아볼 글자 기울기 범위 (가로 이동 / 세로), 약 ±19도 */
#define SHEAR_STEP    0.01f
#define SHEAR_GAIN    1.03f  /* 바로 세웠을 때 집중도가 이만큼 좋아져야 보정한다 */
#define MAX_RUNS 256
#define SPLIT_RATIO   1.5f   /* 자리 사이 틈은 숫자 안 틈의 이 배수 이상 */
#define NOISE_GAP     0.15f  /* 숫자 높이 대비 이만큼 떨어진 작은 조각은 잡음 */
#define MIN_DIGIT_SPAN 0.6f  /* 한 자리는 숫자 높이의 이 비율 이상 위아래로 걸쳐 있다 */
#define LONE_GAP      0.02f  /* 자리 경계로 볼 최소 틈, 숫자 높이 대비 (실측: 숫자 안 ≤1.5%, 자리 사이 ≥2.3%) */

/* bit: a=0 b=1 c=2 d=3 e=4 f=5 g=6 */
static const uint8_t PATTERNS[10] = { 0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F };
/* 표시기마다 다른 변형: 꼬리 없는 6, 꼬리 있는 7, 꼬리 없는 9 */
static const struct { uint8_t pat; int digit; } ALT_PATTERNS[] = { { 0x7C, 6 }, { 0x27, 7 }, { 0x67, 9 } };

/* 세그먼트 샘플 영역 (자리 박스 기준 정규화 좌표 x0,x1,y0,y1) */
static const float SEG_RECT[7][4] = {
    { 0.25f, 0.75f, 0.00f, 0.16f }, /* a */
    { 0.72f, 1.00f, 0.14f, 0.40f }, /* b */
    { 0.72f, 1.00f, 0.60f, 0.86f }, /* c */
    { 0.25f, 0.75f, 0.84f, 1.00f }, /* d */
    { 0.00f, 0.28f, 0.60f, 0.86f }, /* e */
    { 0.00f, 0.28f, 0.14f, 0.40f }, /* f */
    { 0.25f, 0.75f, 0.42f, 0.58f }, /* g */
};

typedef struct { int x0, x1; int mass; } run_t;

static inline int color_score(const uint8_t *p, ss_color_t color)
{
    int r = p[0], g = p[1], b = p[2], s;
    switch (color) {
    case SS_COLOR_RED:   s = r - (g > b ? g : b); break;
    case SS_COLOR_GREEN: s = g - r; break;
    default: {
        int mx = r > g ? (r > b ? r : b) : (g > b ? g : b);
        int mn = r < g ? (r < b ? r : b) : (g < b ? g : b);
        s = (mx - mn) > 60 ? mx - mn : 0;
    }
    }
    return s < 0 ? 0 : s;
}

static int otsu(const int hist[256], int total)
{
    double sum = 0;
    for (int i = 0; i < 256; i++) sum += (double)i * hist[i];
    double sum_b = 0, best = -1;
    int w_b = 0, thr = 0;
    for (int t = 0; t < 256; t++) {
        w_b += hist[t];
        if (w_b == 0) continue;
        int w_f = total - w_b;
        if (w_f == 0) break;
        sum_b += (double)t * hist[t];
        double m_b = sum_b / w_b, m_f = (sum - sum_b) / w_f;
        double between = (double)w_b * w_f * (m_b - m_f) * (m_b - m_f);
        if (between > best) { best = between; thr = t; }
    }
    return thr + 1;
}

static int popcount7(unsigned x)
{
    int c = 0;
    for (; x; x >>= 1) c += (int)(x & 1u);
    return c;
}

static int match_pattern(uint8_t pat, float *conf)
{
    for (int i = 0; i < 10; i++)
        if (PATTERNS[i] == pat) { *conf = 1.0f; return i; }
    for (size_t i = 0; i < sizeof(ALT_PATTERNS) / sizeof(ALT_PATTERNS[0]); i++)
        if (ALT_PATTERNS[i].pat == pat) { *conf = 0.9f; return ALT_PATTERNS[i].digit; }
    /* 세그먼트 하나만 틀린 경우, 후보가 하나뿐이면 받아들인다 */
    int best = SS_DIGIT_UNKNOWN, best_d = 8, ties = 0;
    for (int i = 0; i < 10; i++) {
        int d = popcount7((unsigned)(PATTERNS[i] ^ pat));
        if (d < best_d) { best_d = d; best = i; ties = 0; }
        else if (d == best_d) ties++;
    }
    if (best_d == 1 && ties == 0) { *conf = 0.5f; return best; }
    *conf = 0.0f;
    return SS_DIGIT_UNKNOWN;
}

/*
 * 세그먼트 영역 (x0..x1, y0..y1) 의 길이 방향 커버율.
 * 가로 세그먼트(a,d,g): 영역 안에 켜진 픽셀이 하나라도 있는 열의 비율
 * 세로 세그먼트(b,c,e,f): 영역 안에 켜진 픽셀이 하나라도 있는 행의 비율
 * 세그먼트 굵기와 무관하게 '선이 이어져 있는가' 를 본다.
 */
static float seg_coverage(const uint8_t *mask, int stride, int x0, int x1, int y0, int y1, int horizontal)
{
    if (x1 < x0) x1 = x0;
    if (y1 < y0) y1 = y0;
    int hit = 0, n = 0;
    if (horizontal) {
        for (int x = x0; x <= x1; x++, n++)
            for (int y = y0; y <= y1; y++) if (mask[y * stride + x]) { hit++; break; }
    } else {
        for (int y = y0; y <= y1; y++, n++)
            for (int x = x0; x <= x1; x++) if (mask[y * stride + x]) { hit++; break; }
    }
    return n ? (float)hit / (float)n : 0.0f;
}

/* 정사각 커널 팽창 (가로, 세로 두 번에 나눠서) */
static void dilate(uint8_t *mask, uint8_t *tmp, int w, int h, int r)
{
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            uint8_t v = 0;
            for (int k = x - r; k <= x + r && !v; k++)
                if (k >= 0 && k < w) v = mask[y * w + k];
            tmp[y * w + x] = v;
        }
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            uint8_t v = 0;
            for (int k = y - r; k <= y + r && !v; k++)
                if (k >= 0 && k < h) v = tmp[k * w + x];
            mask[y * w + x] = v;
        }
}

static int decode_digit(const uint8_t *mask, int stride, int x0, int x1, int y0, int y1,
                        uint8_t *pat_out, float *conf)
{
    int w = x1 - x0 + 1, h = y1 - y0 + 1;
    if ((float)w < 0.2f * (float)h) { /* 좁은 덩어리 = 1 (숫자 폭이 높이의 0.4배 정도로 좁은 글꼴도 있음) */
        *pat_out = PATTERNS[1];
        *conf = 0.9f;
        return 1;
    }
    uint8_t pat = 0;
    for (int s = 0; s < 7; s++) {
        int rx0 = x0 + (int)lroundf(SEG_RECT[s][0] * (float)(w - 1));
        int rx1 = x0 + (int)lroundf(SEG_RECT[s][1] * (float)(w - 1));
        int ry0 = y0 + (int)lroundf(SEG_RECT[s][2] * (float)(h - 1));
        int ry1 = y0 + (int)lroundf(SEG_RECT[s][3] * (float)(h - 1));
        int horizontal = (s == 0 || s == 3 || s == 6); /* a, d, g */
        if (seg_coverage(mask, stride, rx0, rx1, ry0, ry1, horizontal) >= SEG_ON_RATIO) pat |= (uint8_t)(1u << s);
    }
    *pat_out = pat;
    return match_pattern(pat, conf);
}

/* 켜진 화소를 x' = x - s*y 로 옮겼을 때 열 투영의 제곱합이 가장 큰 s 를 고른다.
 * 세로획이 한 열에 모일수록 제곱합이 커진다. 차이가 작으면 0 을 유지한다. */
/* 열 xa..xb 에서 켜진 화소가 위아래로 걸친 길이 */
static int vspan(const uint8_t *m, int w, int y0, int y1, int xa, int xb)
{
    int ya = -1, yb = -1;
    for (int y = y0; y <= y1; y++)
        for (int x = xa; x <= xb; x++)
            if (m[y * w + x]) {
                if (ya < 0) ya = y;
                yb = y;
                break;
            }
    return ya < 0 ? 0 : yb - ya + 1;
}

static float estimate_shear(const uint8_t *m, int w, int h)
{
    const int extra = (int)ceilf(SHEAR_MAX * (float)h) + 1;
    const int W = w + 2 * extra;
    int *col = malloc(sizeof(int) * (size_t)W);
    if (!col) return 0.0f;
    double base = -1, best = -1;
    float best_s = 0.0f;
    const int steps = (int)lroundf(SHEAR_MAX / SHEAR_STEP);
    for (int k = -steps; k <= steps; k++) {
        float s = (float)k * SHEAR_STEP;
        memset(col, 0, sizeof(int) * (size_t)W);
        for (int y = 0; y < h; y++) {
            int dx = extra - (int)lroundf(s * (float)(y - h / 2));
            for (int x = 0; x < w; x++)
                if (m[y * w + x]) col[x + dx]++;
        }
        double e = 0;
        for (int x = 0; x < W; x++) e += (double)col[x] * col[x];
        if (k == 0) base = e;
        if (e > best) { best = e; best_s = s; }
    }
    free(col);
    if (base <= 0 || best < base * SHEAR_GAIN) return 0.0f;
    return best_s;
}

int sevenseg_read(const uint8_t *rgb, int img_w, int img_h,
                  float x1, float y1, float x2, float y2,
                  ss_color_t color, ss_result_t *out)
{
    memset(out, 0, sizeof(*out));
    out->value = -1;
    out->digits[0] = out->digits[1] = SS_DIGIT_UNKNOWN;

    float pw = (x2 - x1) * BOX_PAD_RATIO, ph = (y2 - y1) * BOX_PAD_RATIO;
    int bx0 = (int)floorf(x1 - pw), by0 = (int)floorf(y1 - ph);
    int bx1 = (int)ceilf(x2 + pw), by1 = (int)ceilf(y2 + ph);
    if (bx0 < 0) bx0 = 0;
    if (by0 < 0) by0 = 0;
    if (bx1 > img_w - 1) bx1 = img_w - 1;
    if (by1 > img_h - 1) by1 = img_h - 1;
    int cw = bx1 - bx0 + 1, ch = by1 - by0 + 1;
    if (cw < 8 || ch < 8) return -1;

    /* 1. 색 점수 + 2. Otsu 임계값 */
    uint8_t *score = malloc((size_t)cw * ch);
    uint8_t *mask = malloc((size_t)cw * ch);
    uint8_t *raw = malloc((size_t)cw * ch);
    int *rowcnt = calloc((size_t)ch, sizeof(int));
    int *colcnt = calloc((size_t)cw, sizeof(int));
    int ret = -1;
    if (!score || !mask || !raw || !rowcnt || !colcnt) goto done;

    int hist[256] = { 0 }, max_score = 0;
    for (int y = 0; y < ch; y++) {
        const uint8_t *p = rgb + ((size_t)(by0 + y) * img_w + bx0) * 3;
        for (int x = 0; x < cw; x++, p += 3) {
            int s = color_score(p, color);
            if (s > 255) s = 255;
            score[y * cw + x] = (uint8_t)s;
            hist[s]++;
            if (s > max_score) max_score = s;
        }
    }
    if (max_score < MIN_THRESHOLD) goto done; /* 켜진 숫자가 없음 */
    int thr = otsu(hist, cw * ch);
    if (thr < MIN_THRESHOLD) thr = MIN_THRESHOLD;
    /* LED 번짐(glow) 제거: 가장 밝은 점들(상위 0.3%) 밝기의 HALO_CUT 미만은 끈다.
       번짐이 "1" 과 옆 숫자 사이 좁은 틈을 메워 "15" 를 "6" 으로 읽는 것을 막는다. */
    {
        int top_n = (int)((float)cw * (float)ch * PEAK_TOP), acc = 0, peak = max_score;
        if (top_n < 10) top_n = 10;
        for (int v = 255; v >= 0; v--) {
            acc += hist[v];
            if (acc >= top_n) { peak = v; break; }
        }
        int halo_thr = (int)(HALO_CUT * (float)peak);
        if (thr < halo_thr) thr = halo_thr;
    }
    out->threshold = thr;
    for (int i = 0; i < cw * ch; i++) raw[i] = score[i] >= thr;

    /* 기울기 보정: 카메라가 비스듬하면 글자가 기울어 "1" 과 옆 숫자의 열이 겹친다.
       세로획이 가장 곧게 모이는 shear 를 찾아 마스크를 바로 세운다. */
    {
        float s = estimate_shear(raw, cw, ch);
        out->shear = s;
        if (s != 0.0f) {
            int extra = (int)ceilf(fabsf(s) * (float)ch) + 1;
            int cw2 = cw + extra;
            uint8_t *raw2 = calloc((size_t)cw2 * ch, 1);
            uint8_t *mask2 = malloc((size_t)cw2 * ch);
            uint8_t *score2 = malloc((size_t)cw2 * ch);
            int *colcnt2 = calloc((size_t)cw2, sizeof(int));
            if (!raw2 || !mask2 || !score2 || !colcnt2) {
                free(raw2); free(mask2); free(score2); free(colcnt2);
                goto done;
            }
            int off = s > 0 ? extra : 0;
            for (int y = 0; y < ch; y++) {
                int dx = off - (int)lroundf(s * (float)y);
                for (int x = 0; x < cw; x++)
                    if (raw[y * cw + x]) raw2[y * cw2 + x + dx] = 1;
            }
            free(raw); free(mask); free(score); free(colcnt);
            raw = raw2; mask = mask2; score = score2; colcnt = colcnt2;
            cw = cw2;
        }
    }
#ifdef SEVENSEG_DEBUG
    if (ss_debug) {
        fprintf(stderr, "[ss] crop %dx%d thr %d shear %.3f\n", cw, ch, thr, out->shear);
        for (int y = 0; y < ch; y += 2) {
            for (int x = 0; x < cw; x++) fputc(raw[y * cw + x] ? '#' : (raw[(y + 1 < ch ? y + 1 : y) * cw + x] ? '+' : ' '), stderr);
            fputc('\n', stderr);
        }
    }
#endif
    /* 자리 나누기는 팽창 전 원본(raw)으로 한다: 팽창하면 "1" 과 옆 숫자 사이 좁은 틈이 메워져
       "15" 가 "6" 으로 읽힌다 */
    memcpy(mask, raw, (size_t)cw * ch);
    /* LED 점 사이 빈틈 메우기 (score 버퍼는 더 안 쓰므로 임시 버퍼로 재사용) */
    dilate(mask, score, cw, ch, ch / 40 > 1 ? ch / 40 : 1);

    /* 3a. 행 투영 -> 가장 긴 연속 구간을 숫자 높이로 */
    for (int y = 0; y < ch; y++) {
        int c = 0;
        for (int x = 0; x < cw; x++) c += mask[y * cw + x];
        rowcnt[y] = c;
    }
    int row_gap = ch / 20 > 2 ? ch / 20 : 2;
    int best_y0 = -1, best_y1 = -1, cur_y0 = -1, last_on = -100;
    for (int y = 0; y < ch; y++) {
        if (rowcnt[y] < 2) continue;
        if (y - last_on > row_gap + 1) cur_y0 = y;
        last_on = y;
        if (best_y0 < 0 || y - cur_y0 > best_y1 - best_y0) { best_y0 = cur_y0; best_y1 = y; }
    }
    if (best_y0 < 0) goto done;
    int ty0 = best_y0, ty1 = best_y1, H = ty1 - ty0 + 1;
    if (H < 7) goto done;

    /* 3b. 열 투영(원본 마스크) -> 자리 덩어리
     *   팀 시뮬레이터 실측 (숫자 높이 165px): 숫자 안 LED 점 사이 빈 열 ~2px(1%),
     *   "1" 과 옆 숫자 사이 빈 열 9px(5.5%, 점 하나 빠진 자리).
     *   가는 가로선만 지나는 열(예: 7 의 윗줄)도 포함되도록 켜진 픽셀 1개부터 센다. */
    int col_min = 1;
    for (int x = 0; x < cw; x++) {
        int c = 0;
        for (int y = ty0; y <= ty1; y++) c += raw[y * cw + x];
        colcnt[x] = c;
    }
    /* 빈 열마다 일단 나눈다 (LED 점 글꼴이면 가로획이 점 단위로 잘게 나뉜다) */
    run_t seg[MAX_RUNS];
    int nseg = 0;
    for (int x = 0; x < cw; x++) {
        if (colcnt[x] < col_min) continue;
        if (nseg > 0 && x == seg[nseg - 1].x1 + 1) {
            seg[nseg - 1].x1 = x;
            seg[nseg - 1].mass += colcnt[x];
        } else if (nseg < MAX_RUNS) {
            seg[nseg].x0 = seg[nseg].x1 = x;
            seg[nseg].mass = colcnt[x];
            nseg++;
        }
    }
    /* 양 끝의 외딴 잡음 조각 제거 (테두리 반사 등).
     * 위아래로 길게 걸친 조각은 "1" 이므로 남긴다: 팀 글꼴의 "1" 은 칸 오른쪽 끝에 있어 "21" 의 "1" 이
     * "2" 와 숫자 높이의 절반쯤 떨어져 있고, 점 글꼴이라 화소 수도 적다. */
    {
        int far = (int)(NOISE_GAP * (float)H);
        int span_min = (int)(MIN_DIGIT_SPAN * (float)H);
        while (nseg >= 2 && seg[0].mass < H / 6 && seg[1].x0 - seg[0].x1 - 1 >= far &&
               vspan(raw, cw, ty0, ty1, seg[0].x0, seg[0].x1) < span_min) {
            memmove(&seg[0], &seg[1], sizeof(run_t) * (size_t)(nseg - 1));
            nseg--;
        }
        while (nseg >= 2 && seg[nseg - 1].mass < H / 6 && seg[nseg - 1].x0 - seg[nseg - 2].x1 - 1 >= far &&
               vspan(raw, cw, ty0, ty1, seg[nseg - 1].x0, seg[nseg - 1].x1) < span_min)
            nseg--;
    }
    /* 자리 경계: 조각 사이 틈 중 가장 넓은 것이 나머지 틈들보다 확연히 넓을 때만 나눈다.
     * 숫자 안 틈은 점 간격이라 고르고, 자리 사이 틈만 튄다. 글꼴·크기와 무관하게 동작한다.
     *   실측 시뮬레이터 글꼴, 숫자 높이 80px, 기울기 보정 후: 점 사이 1열, 자리 사이 2열 */
    int split_at = -1;
#ifdef SEVENSEG_DEBUG
    int gap2_dbg = 0;
#endif
    {
        int g1 = 0, g2 = 0, gi = -1;
        for (int i = 0; i + 1 < nseg; i++) {
            int g = seg[i + 1].x0 - seg[i].x1 - 1;
            if (g > g1) { g2 = g1; g1 = g; gi = i; }
            else if (g > g2) g2 = g;
        }
        /* 높이 대비 최소 크기(LONE_GAP)는 늘 요구하고, 다른 틈이 있으면 그보다 SPLIT_RATIO 배 넓어야 한다.
         *   같은 2열 틈이라도 숫자 높이 87px 에서는 자리 경계(2.3%), 130px 에서는 점 사이 틈(1.5%)이다. */
        int min_gap = (int)ceilf(LONE_GAP * (float)H);
        if (min_gap < 2) min_gap = 2;
        if (gi >= 0 && g1 >= min_gap && (float)g1 >= SPLIT_RATIO * (float)g2) {
            /* 나눈 양쪽이 모두 숫자처럼 위아래로 길어야 한다. "7" 의 가로획만 떨어져 나가는 경우를 막는다 */
            int span_min = (int)(MIN_DIGIT_SPAN * (float)H);
            int ok = vspan(raw, cw, ty0, ty1, seg[0].x0, seg[gi].x1) >= span_min &&
                     vspan(raw, cw, ty0, ty1, seg[gi + 1].x0, seg[nseg - 1].x1) >= span_min;
            if (ok) split_at = gi;
        }
#ifdef SEVENSEG_DEBUG
        gap2_dbg = g2;
#endif
    }
    run_t runs[2];
    int nruns = 0;
    for (int part = 0; part < 2 && nseg > 0; part++) {
        int i0 = part == 0 ? 0 : split_at + 1;
        int i1 = (part == 0 && split_at >= 0) ? split_at : nseg - 1;
        if (part == 1 && split_at < 0) break;
        run_t r = { seg[i0].x0, seg[i1].x1, 0 };
        for (int i = i0; i <= i1; i++) r.mass += seg[i].mass;
        /* 잡음처럼 작은 덩어리 제거 (점 한 줄짜리 '1' 도 높이의 절반 이상 픽셀은 있다) */
        if (r.mass >= H / 2) runs[nruns++] = r;
    }
    /* 한 덩어리가 너무 넓으면 두 자리가 붙은 것: 가운데 근처 가장 빈 열에서 나눈다 */
    if (nruns == 1 && (float)(runs[0].x1 - runs[0].x0 + 1) > 0.9f * (float)H) {
        int a = runs[0].x0, b = runs[0].x1, w = b - a + 1;
        int split = a + w / 2, min_c = 1 << 30;
        for (int x = a + w * 3 / 10; x <= a + w * 7 / 10; x++)
            if (colcnt[x] < min_c) { min_c = colcnt[x]; split = x; }
        runs[1].x0 = split + 1; runs[1].x1 = b; runs[1].mass = 0;
        runs[0].x1 = split - 1;
        nruns = 2;
    }
#ifdef SEVENSEG_DEBUG
    if (ss_debug) {
        fprintf(stderr, "[ss] rows %d..%d H %d gap2 %d split %d runs %d:", ty0, ty1, H, gap2_dbg, split_at, nruns);
        for (int i = 0; i < nruns; i++) fprintf(stderr, " [%d..%d m%d]", runs[i].x0, runs[i].x1, runs[i].mass);
        fprintf(stderr, "\ncols:");
        for (int x = 0; x < cw; x++) fprintf(stderr, "%c", colcnt[x] ? (colcnt[x] > 9 ? '#' : '0' + colcnt[x]) : '.');
        fprintf(stderr, "\n");
    }
#endif
    if (nruns == 0) goto done;

    /* 4. 자리별 판독 */
    float conf_min = 1.0f;
    int value = 0, failed = 0;
    for (int i = 0; i < nruns; i++) {
        float conf = 0;
        int d = decode_digit(mask, cw, runs[i].x0, runs[i].x1, ty0, ty1, &out->patterns[i], &conf);
        out->digits[i] = d;
        if (d < 0) failed = 1;
        else value = value * 10 + d;
        if (conf < conf_min) conf_min = conf;
    }
    out->num_digits = nruns;
    out->confidence = failed ? 0.0f : conf_min;
    if (!failed) {
        out->value = value;
        ret = 0;
    }

done:
    free(score);
    free(mask);
    free(raw);
    free(rowcnt);
    free(colcnt);
    return ret;
}
