/*
 * 신호등 노드 (HH-CAM) - Raspberry Pi 5
 *
 *   웹캠 캡처 -> AI-G(이더넷) YOLO 추론 -> 숫자창 7-segment 판독 -> 안정화
 *   -> crosswalk.hh.<node_id>.state 발행 (프레임마다), hb.<node_id> 발행 (1초마다)
 */
#define _GNU_SOURCE
#include "aig_client.h"
#include "capture.h"
#include "image.h"
#include "publisher.h"
#include "sevenseg.h"
#include "tracker.h"
#include "util.h"

#include <getopt.h>
#include <nats/nats.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

typedef struct {
    const char *device;
    int width, height;
    capture_fmt_t fmt;
    const char *image;      /* 카메라 대신 정지 이미지(PPM) 반복 사용 */
    const char *aig;
    int aig_timeout_ms;
    const char *nats_url;
    const char *node_id;
    bool dry_run;
    int confirm_frames;
    int unknown_timeout_ms;
    int remaining_hold_ms;
    float min_signal_conf;
    float min_digits_conf;
    float max_fps;
    const char *save_dir;
    int save_every;
    int roi[4];             /* AI-G 로 보낼 영역 x,y,w,h. w=0 이면 전체 프레임 */
} config_t;

static volatile sig_atomic_t g_running = 1;
static atomic_int g_fps_x100 = 0;
static atomic_llong g_last_ok_ms = 0;

static void on_signal(int sig) { (void)sig; g_running = 0; }

static void usage(const char *prog)
{
    fprintf(stderr,
        "사용법: %s [옵션]\n"
        "  --device PATH          웹캠 (기본 /dev/video0)\n"
        "  --size WxH             캡처 해상도 (기본 640x480)\n"
        "  --fmt yuyv|mjpeg       캡처 형식 (기본 yuyv)\n"
        "  --image FILE.ppm       카메라 대신 정지 이미지로 시험\n"
        "  --aig HOST:PORT        AI-G 추론 서버 (기본 192.168.0.100:9000, Pi<->AI-G 랜선 직결 시 연결 IP)\n"
        "  --aig-timeout MS       AI-G 응답 대기 (기본 1000)\n"
        "  --aig-roi X,Y,W,H      AI-G 에는 이 영역만 잘라 보낸다 (고해상도 카메라에서 신호등 주변).\n"
        "                         숫자 판독은 원본 해상도로 한다\n"
        "  --nats URL             NATS 서버 (기본 nats://127.0.0.1:4222)\n"
        "  --node-id ID           노드 이름 (기본 hh-01)\n"
        "  --dry-run              NATS 대신 stdout 에 JSON 출력\n"
        "  --confirm N            신호 색 확정에 필요한 연속 프레임 (기본 2)\n"
        "  --unknown-timeout MS   이 시간 동안 색이 안 보이면 UNKNOWN (기본 1500)\n"
        "  --remaining-hold MS    숫자를 못 읽을 때 추정값 유지 시간 (기본 3000)\n"
        "  --min-signal-conf F    신호 검출 최소 신뢰도 (기본 0.4)\n"
        "  --min-digits-conf F    숫자창 검출 최소 신뢰도 (기본 0.3)\n"
        "  --max-fps F            처리 속도 상한, 0=무제한 (기본 10)\n"
        "  --save-dir DIR         프레임 저장 (학습 데이터 수집용)\n"
        "  --save-every N         N 프레임마다 저장 (기본 10)\n"
        "  -v, --verbose          프레임별 디버그 로그\n", prog);
}

static int parse_args(int argc, char **argv, config_t *c)
{
    *c = (config_t){
        .device = "/dev/video0", .width = 640, .height = 480, .fmt = CAP_FMT_YUYV,
        /* 192.168.0.100: Pi<->AI-G 랜선 직결 시 두 기기 간 연결 IP (AI-G 쪽) */
        .aig = "192.168.0.100:9000", .aig_timeout_ms = 1000,
        .nats_url = "nats://127.0.0.1:4222", .node_id = "hh-01",
        .confirm_frames = 2, .unknown_timeout_ms = 1500, .remaining_hold_ms = 3000,
        .min_signal_conf = 0.4f, .min_digits_conf = 0.3f, .max_fps = 10.0f,
        .save_every = 10,
    };
    enum { O_SIZE = 1000, O_FMT, O_IMAGE, O_AIG, O_AIG_TO, O_NATS, O_NODE, O_DRY, O_CONFIRM,
           O_UNK, O_HOLD, O_MSC, O_MDC, O_FPS, O_SAVE, O_SAVE_N, O_ROI };
    static const struct option opts[] = {
        { "device", required_argument, 0, 'd' }, { "size", required_argument, 0, O_SIZE },
        { "fmt", required_argument, 0, O_FMT }, { "image", required_argument, 0, O_IMAGE },
        { "aig", required_argument, 0, O_AIG }, { "aig-timeout", required_argument, 0, O_AIG_TO },
        { "nats", required_argument, 0, O_NATS }, { "node-id", required_argument, 0, O_NODE },
        { "dry-run", no_argument, 0, O_DRY }, { "confirm", required_argument, 0, O_CONFIRM },
        { "unknown-timeout", required_argument, 0, O_UNK }, { "remaining-hold", required_argument, 0, O_HOLD },
        { "min-signal-conf", required_argument, 0, O_MSC }, { "min-digits-conf", required_argument, 0, O_MDC },
        { "max-fps", required_argument, 0, O_FPS }, { "save-dir", required_argument, 0, O_SAVE },
        { "save-every", required_argument, 0, O_SAVE_N }, { "aig-roi", required_argument, 0, O_ROI },
        { "verbose", no_argument, 0, 'v' },
        { "help", no_argument, 0, 'h' }, { 0, 0, 0, 0 },
    };
    int o;
    while ((o = getopt_long(argc, argv, "d:vh", opts, NULL)) != -1) {
        switch (o) {
        case 'd': c->device = optarg; break;
        case O_SIZE:
            if (sscanf(optarg, "%dx%d", &c->width, &c->height) != 2) return -1;
            break;
        case O_FMT:
            if (!strcmp(optarg, "yuyv")) c->fmt = CAP_FMT_YUYV;
            else if (!strcmp(optarg, "mjpeg")) c->fmt = CAP_FMT_MJPEG;
            else return -1;
            break;
        case O_IMAGE: c->image = optarg; break;
        case O_AIG: c->aig = optarg; break;
        case O_AIG_TO: c->aig_timeout_ms = atoi(optarg); break;
        case O_NATS: c->nats_url = optarg; break;
        case O_NODE: c->node_id = optarg; break;
        case O_DRY: c->dry_run = true; break;
        case O_CONFIRM: c->confirm_frames = atoi(optarg); break;
        case O_UNK: c->unknown_timeout_ms = atoi(optarg); break;
        case O_HOLD: c->remaining_hold_ms = atoi(optarg); break;
        case O_MSC: c->min_signal_conf = strtof(optarg, NULL); break;
        case O_MDC: c->min_digits_conf = strtof(optarg, NULL); break;
        case O_FPS: c->max_fps = strtof(optarg, NULL); break;
        case O_SAVE: c->save_dir = optarg; break;
        case O_SAVE_N: c->save_every = atoi(optarg); break;
        case O_ROI:
            if (sscanf(optarg, "%d,%d,%d,%d", &c->roi[0], &c->roi[1], &c->roi[2], &c->roi[3]) != 4 ||
                c->roi[0] < 0 || c->roi[1] < 0 || c->roi[2] < 16 || c->roi[3] < 16) return -1;
            break;
        case 'v': g_verbose = 1; break;
        default: return -1;
        }
    }
    return 0;
}

typedef struct {
    publisher_t *pub;
} hb_ctx_t;

/* FR-06: 1초마다 heartbeat. 추론 루프가 멈춰도 따로 돌아야 하므로 별도 스레드 */
static void *heartbeat_thread(void *arg)
{
    hb_ctx_t *ctx = arg;
    while (g_running) {
        int64_t last_ok = atomic_load(&g_last_ok_ms);
        bool online = last_ok > 0 && now_ms() - last_ok < 2000;
        float fps = online ? (float)atomic_load(&g_fps_x100) / 100.0f : 0.0f;
        publisher_send_heartbeat(ctx->pub, online, fps);
        for (int i = 0; i < 10 && g_running; i++) sleep_ms(100);
    }
    return NULL;
}

static const char *sig_str(int s) { return s == SIG_RED ? "RED" : s == SIG_GREEN ? "GREEN" : "----"; }

int main(int argc, char **argv)
{
    config_t cfg;
    if (parse_args(argc, argv, &cfg) != 0) { usage(argv[0]); return 2; }

    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = on_signal; /* SA_RESTART 없이: 대기 중인 호출이 바로 깨어나게 */
    sigemptyset(&sa.sa_mask);
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    signal(SIGPIPE, SIG_IGN);

    /* 입력: 카메라 또는 정지 이미지 */
    capture_t *cap = NULL;
    uint8_t *still = NULL;
    int W, H;
    if (cfg.image) {
        still = image_load_ppm(cfg.image, &W, &H);
        if (!still) { LOGE("이미지 읽기 실패: %s (P6 PPM 만 지원)", cfg.image); return 1; }
        LOGI("정지 이미지 모드 %s %dx%d", cfg.image, W, H);
    } else {
        cap = capture_open(cfg.device, cfg.width, cfg.height, cfg.fmt);
        if (!cap) return 1;
        W = capture_width(cap);
        H = capture_height(cap);
    }
    if (cfg.save_dir) mkdir(cfg.save_dir, 0755);

    uint8_t *rgb = malloc((size_t)W * H * 3);
    /* AI-G 로 보낼 영역: 고해상도 프레임 전체를 보내면 신호등이 640 입력에서 너무 작아지고 전송도 느리다 */
    int rx = 0, ry = 0, rw = W, rh = H;
    uint8_t *roi_buf = NULL;
    if (cfg.roi[2] > 0) {
        rx = cfg.roi[0]; ry = cfg.roi[1]; rw = cfg.roi[2]; rh = cfg.roi[3];
        if (rx + rw > W) rw = W - rx;
        if (ry + rh > H) rh = H - ry;
        if (rw < 16 || rh < 16) { LOGE("--aig-roi 가 프레임(%dx%d) 밖입니다", W, H); return 1; }
        roi_buf = malloc((size_t)rw * rh * 3);
        if (!roi_buf) { LOGE("초기화 실패"); return 1; }
        LOGI("AI-G 로 보낼 영역 %d,%d %dx%d (프레임 %dx%d)", rx, ry, rw, rh, W, H);
    }
    aig_client_t *aig = aig_client_create(cfg.aig, cfg.aig_timeout_ms);
    publisher_t *pub = publisher_open(cfg.nats_url, cfg.node_id, cfg.dry_run);
    if (!rgb || !aig || !pub) { LOGE("초기화 실패"); return 1; }

    tracker_t trk;
    tracker_init(&trk, cfg.confirm_frames, cfg.unknown_timeout_ms, cfg.remaining_hold_ms);

    hb_ctx_t hb = { pub };
    pthread_t hb_tid;
    pthread_create(&hb_tid, NULL, heartbeat_thread, &hb);

    LOGI("시작: node=%s aig=%s nats=%s", cfg.node_id, cfg.aig, cfg.dry_run ? "(dry-run)" : cfg.nats_url);

    uint32_t seq = 0;
    float fps_ema = 0;
    int64_t prev_loop_us = 0;
    int64_t min_period_us = cfg.max_fps > 0 ? (int64_t)(1e6f / cfg.max_fps) : 0;

    while (g_running) {
        int64_t loop_start = mono_us();

        /* 1. 캡처 */
        int64_t cap_ts;
        if (still) {
            memcpy(rgb, still, (size_t)W * H * 3);
            cap_ts = now_ms();
        } else {
            int r = capture_grab(cap, rgb, &cap_ts, 1000);
            if (r < 0) { LOGE("캡처 오류, 1초 뒤 재시도"); sleep_ms(1000); continue; }
            if (r == 0) { LOGW("캡처 타임아웃"); continue; }
        }
        seq++;

        if (cfg.save_dir && cfg.save_every > 0 && seq % (uint32_t)cfg.save_every == 0) {
            char path[512];
            if (image_save_frame(cfg.save_dir, seq, rgb, W, H, path, sizeof(path)) == 0) LOGD("저장 %s", path);
        }

        /* 2. AI-G 추론 */
        aig_det_t dets[AIG_MAX_DETS];
        uint32_t infer_us = 0;
        int64_t t0 = mono_us();
        int n;
        if (roi_buf) {
            for (int y = 0; y < rh; y++)
                memcpy(roi_buf + (size_t)y * rw * 3, rgb + ((size_t)(ry + y) * W + rx) * 3, (size_t)rw * 3);
            n = aig_client_infer(aig, roi_buf, rw, rh, dets, AIG_MAX_DETS, &infer_us);
            for (int i = 0; i < n; i++) { /* 원본 프레임 좌표로 */
                dets[i].x1 += rx; dets[i].x2 += rx;
                dets[i].y1 += ry; dets[i].y2 += ry;
            }
        } else {
            n = aig_client_infer(aig, rgb, W, H, dets, AIG_MAX_DETS, &infer_us);
        }
        int rtt_ms = (int)((mono_us() - t0) / 1000);
        if (n < 0) {
            /* 추론 실패 시 상태를 발행하지 않는다 -> SERVER 가 메시지 끊김으로 감지 (FR-11) */
            sleep_ms(100);
            continue;
        }
        atomic_store(&g_last_ok_ms, now_ms());

        /* 3. 검출 해석: 가장 확실한 신호 박스 하나, 숫자창 박스 하나 */
        int best_sig = -1, best_dig = -1;
        for (int i = 0; i < n; i++) {
            if ((dets[i].cls == AIG_CLS_RED_SIGNAL || dets[i].cls == AIG_CLS_GREEN_SIGNAL) &&
                dets[i].conf >= cfg.min_signal_conf && (best_sig < 0 || dets[i].conf > dets[best_sig].conf))
                best_sig = i;
            if (dets[i].cls == AIG_CLS_DIGITS && dets[i].conf >= cfg.min_digits_conf &&
                (best_dig < 0 || dets[i].conf > dets[best_dig].conf))
                best_dig = i;
        }
        int obs_sig = SIG_UNKNOWN;
        float obs_conf = 0;
        if (best_sig >= 0) {
            obs_sig = dets[best_sig].cls == AIG_CLS_RED_SIGNAL ? SIG_RED : SIG_GREEN;
            obs_conf = dets[best_sig].conf;
        }

        /* 4. 숫자 판독: 숫자 색은 이번 프레임 신호 색, 없으면 안정화된 색 기준 */
        int obs_rem = -1;
        ss_result_t ss = { .value = -1 };
        if (best_dig >= 0) {
            int color_sig = obs_sig != SIG_UNKNOWN ? obs_sig : trk.signal;
            ss_color_t col = color_sig == SIG_RED ? SS_COLOR_RED : color_sig == SIG_GREEN ? SS_COLOR_GREEN : SS_COLOR_ANY;
            if (sevenseg_read(rgb, W, H, dets[best_dig].x1, dets[best_dig].y1, dets[best_dig].x2,
                              dets[best_dig].y2, col, &ss) == 0)
                obs_rem = ss.value;
        }

        /* 5. 안정화 */
        tracker_update(&trk, cap_ts, obs_sig, obs_conf, obs_rem);

        /* 6. 발행 (FR-04) */
        signal_state_t st = {
            .ts_ms = cap_ts,
            .signal = trk.signal,
            .remaining_s = tracker_remaining(&trk, cap_ts),
            .changed_at_ms = trk.changed_at_ms,
            .signal_conf = trk.signal_conf,
            .frame_seq = seq,
            .infer_rtt_ms = rtt_ms,
        };
        st.latency_ms = (int32_t)(now_ms() - cap_ts);
        publisher_send_state(pub, &st);

        /* FPS (지수 이동 평균) */
        int64_t now_us = mono_us();
        if (prev_loop_us) {
            float inst = 1e6f / (float)(now_us - prev_loop_us);
            fps_ema = fps_ema == 0 ? inst : fps_ema * 0.8f + inst * 0.2f;
            atomic_store(&g_fps_x100, (int)(fps_ema * 100));
        }
        prev_loop_us = now_us;

        LOGD("#%u obs=%s(%.2f) digits=%d[%d,%d pat=%02x,%02x thr=%d sh=%.2f] -> %s %ds | rtt=%dms npu=%.1fms lat=%dms fps=%.1f",
             seq, sig_str(obs_sig), obs_conf, ss.value, ss.digits[0], ss.digits[1], ss.patterns[0],
             ss.patterns[1], ss.threshold, ss.shear, sig_str(st.signal), st.remaining_s, rtt_ms, infer_us / 1000.0,
             st.latency_ms, fps_ema);

        /* 처리 속도 상한 */
        int64_t spent = mono_us() - loop_start;
        if (min_period_us > spent) sleep_ms((int)((min_period_us - spent) / 1000));
    }

    LOGI("종료 중...");
    pthread_join(hb_tid, NULL);
    publisher_close(pub);
    aig_client_destroy(aig);
    capture_close(cap);
    free(still);
    free(rgb);
    free(roi_buf);
    nats_Close();
    return 0;
}
