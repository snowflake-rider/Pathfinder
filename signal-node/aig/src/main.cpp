// AI-G 상시 추론 서버 (NFR-07: SCP+SSH 방식 대신 프로그램을 계속 띄워 두고 TCP 로 프레임을 받는다)
//
//   aig_server --backend npu --model /home/root/signal_quantized --port 9000
//   aig_server --backend onnx --model best.onnx
//   aig_server --backend mock --mock-digits 400,120,560,220
#include <arpa/inet.h>
#include <signal.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "aig_protocol.h"
#include "detector.h"

namespace {

volatile std::sig_atomic_t g_running = 1;

void on_signal(int) { g_running = 0; }

bool recv_all(int fd, void* buf, size_t len)
{
    auto* p = static_cast<uint8_t*>(buf);
    while (len > 0) {
        ssize_t n = recv(fd, p, len, 0);
        if (n == 0) return false;
        if (n < 0) {
            if (errno == EINTR && g_running) continue;
            return false;
        }
        p += n;
        len -= static_cast<size_t>(n);
    }
    return true;
}

bool send_all(int fd, const void* buf, size_t len)
{
    auto* p = static_cast<const uint8_t*>(buf);
    while (len > 0) {
        ssize_t n = send(fd, p, len, MSG_NOSIGNAL);
        if (n < 0) {
            if (errno == EINTR) continue;
            return false;
        }
        p += n;
        len -= static_cast<size_t>(n);
    }
    return true;
}

// 모델 클래스를 프로토콜 클래스로 바꾸고, 필요하면 신호 상자에서 숫자창을 만든다
void map_detections(std::vector<Detection>& dets, const DetectorConfig& cfg)
{
    if (!cfg.class_map.empty()) {
        std::vector<Detection> kept;
        for (Detection d : dets) {
            if (d.cls < 0 || d.cls >= static_cast<int>(cfg.class_map.size())) continue;
            d.cls = cfg.class_map[static_cast<size_t>(d.cls)];
            if (d.cls >= 0) kept.push_back(d);
        }
        dets.swap(kept);
    }
    if (cfg.digits_from_signal <= 0.f) return;
    const Detection* best = nullptr;
    for (const Detection& d : dets) {
        if (d.cls == AIG_CLS_DIGITS) return;  // 모델이 숫자창을 직접 냈으면 그걸 쓴다
        if ((d.cls == AIG_CLS_RED_SIGNAL || d.cls == AIG_CLS_GREEN_SIGNAL) && (!best || d.conf > best->conf)) best = &d;
    }
    if (!best) return;
    Detection dig = *best;
    dig.cls = AIG_CLS_DIGITS;
    dig.y1 = best->y2 - (best->y2 - best->y1) * cfg.digits_from_signal;
    dets.push_back(dig);
}

void serve_client(int fd, Detector& det, const DetectorConfig& cfg)
{
    std::vector<uint8_t> frame;
    double sum_ms = 0;
    int count = 0;
    while (g_running) {
        aig_req_hdr_t req;
        if (!recv_all(fd, &req, sizeof(req))) break;
        if (req.magic != AIG_REQ_MAGIC || req.format != AIG_FMT_RGB24 || req.width == 0 || req.height == 0 ||
            req.width > AIG_MAX_DIM || req.height > AIG_MAX_DIM ||
            req.payload_len != static_cast<uint32_t>(req.width) * req.height * 3u) {
            std::fprintf(stderr, "잘못된 요청 (magic=%08x %ux%u len=%u), 연결을 끊습니다\n", req.magic, req.width,
                         req.height, req.payload_len);
            break;
        }
        frame.resize(req.payload_len);
        if (!recv_all(fd, frame.data(), frame.size())) break;

        auto t0 = std::chrono::steady_clock::now();
        std::vector<Detection> dets = det.detect(frame.data(), req.width, req.height);
        map_detections(dets, cfg);
        auto us = std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now() - t0).count();

        std::sort(dets.begin(), dets.end(), [](const Detection& a, const Detection& b) { return a.conf > b.conf; });
        if (dets.size() > AIG_MAX_DETS) dets.resize(AIG_MAX_DETS);

        aig_res_hdr_t res;
        res.magic = AIG_RES_MAGIC;
        res.seq = req.seq;
        res.num_det = static_cast<uint32_t>(dets.size());
        res.infer_us = static_cast<uint32_t>(us);
        std::vector<aig_det_t> wire(dets.size());
        for (size_t i = 0; i < dets.size(); i++)
            wire[i] = aig_det_t{dets[i].cls, dets[i].conf, dets[i].x1, dets[i].y1, dets[i].x2, dets[i].y2};
        if (!send_all(fd, &res, sizeof(res))) break;
        if (!wire.empty() && !send_all(fd, wire.data(), wire.size() * sizeof(aig_det_t))) break;

        sum_ms += us / 1000.0;
        if (++count % 30 == 0) {
            std::fprintf(stderr, "[%s] 최근 30프레임 평균 추론 %.1f ms, 마지막 검출 %zu개\n", det.name(), sum_ms / 30,
                         dets.size());
            sum_ms = 0;
        }
    }
}

void usage(const char* prog)
{
    std::fprintf(stderr,
                 "사용법: %s [옵션]\n"
                 "  --backend npu|onnx|mock   (기본 npu)\n"
                 "  --model PATH              모델 파일\n"
                 "  --port N                  (기본 %d)\n"
                 "  --imgsz N                 모델 입력 크기 (기본 640)\n"
                 "  --classes N               클래스 수 (기본 3)\n"
                 "  --conf F                  (기본 0.35)\n"
                 "  --nms F                   (기본 0.45)\n"
                 "  --mock-digits x1,y1,x2,y2 mock 백엔드의 고정 숫자창 좌표\n"
                 "  --mock-signal x1,y1,x2,y2 mock 백엔드가 신호 램프를 찾을 영역 (기본 화면 전체)\n"
                 "  --mock-red x1,y1,x2,y2    mock: 빨간 램프 창 (--mock-green 과 함께, --mock-signal 대신)\n"
                 "  --mock-green x1,y1,x2,y2  mock: 초록 램프 창\n"
                 "  --npu-layout hwc|chw|rgba NPU 입력 배치 (기본 hwc)\n"
                 "  --npu-bgr                 NPU 입력을 BGR 순서로\n"
                 "  --npu-cluster 0|1         사용할 NPU (기본 0)\n"
                 "  --class-map a,b,...       모델 클래스 i 를 프로토콜 클래스로 (-1 은 버림). 예: -1,-1,0,1\n"
                 "  --digits-from-signal F    숫자창 검출이 없으면 신호 상자 아래쪽 F 비율을 숫자창으로 (예: 0.36)\n",
                 prog, AIG_DEFAULT_PORT);
}

}  // namespace

int main(int argc, char** argv)
{
    std::string backend = "npu";
    DetectorConfig cfg;
    int port = AIG_DEFAULT_PORT;

    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        auto next = [&]() -> const char* {
            if (i + 1 >= argc) { usage(argv[0]); std::exit(2); }
            return argv[++i];
        };
        if (a == "--backend") backend = next();
        else if (a == "--model") cfg.model_path = next();
        else if (a == "--port") port = std::atoi(next());
        else if (a == "--imgsz") cfg.input_size = std::atoi(next());
        else if (a == "--classes") cfg.num_classes = std::atoi(next());
        else if (a == "--conf") cfg.conf_thr = std::strtof(next(), nullptr);
        else if (a == "--nms") cfg.nms_thr = std::strtof(next(), nullptr);
        else if (a == "--mock-digits") {
            float* d = cfg.mock_digits;
            if (std::sscanf(next(), "%f,%f,%f,%f", &d[0], &d[1], &d[2], &d[3]) != 4) { usage(argv[0]); return 2; }
            cfg.has_mock_digits = true;
        } else if (a == "--mock-signal") {
            float* s = cfg.mock_signal;
            if (std::sscanf(next(), "%f,%f,%f,%f", &s[0], &s[1], &s[2], &s[3]) != 4) { usage(argv[0]); return 2; }
            cfg.has_mock_signal = true;
        } else if (a == "--mock-red" || a == "--mock-green") {
            const bool red = a == "--mock-red";
            float* r = red ? cfg.mock_red : cfg.mock_green;
            if (std::sscanf(next(), "%f,%f,%f,%f", &r[0], &r[1], &r[2], &r[3]) != 4) { usage(argv[0]); return 2; }
            (red ? cfg.has_mock_red : cfg.has_mock_green) = true;
        } else if (a == "--npu-layout") cfg.npu_layout = next();
        else if (a == "--npu-bgr") cfg.npu_bgr = true;
        else if (a == "--npu-cluster") cfg.npu_cluster = std::atoi(next());
        else if (a == "--class-map") {
            cfg.class_map.clear();
            std::string s = next();
            size_t pos = 0;
            while (pos <= s.size()) {
                size_t comma = s.find(',', pos);
                if (comma == std::string::npos) comma = s.size();
                cfg.class_map.push_back(std::atoi(s.substr(pos, comma - pos).c_str()));
                pos = comma + 1;
            }
            if (static_cast<int>(cfg.class_map.size()) > cfg.num_classes) cfg.num_classes = static_cast<int>(cfg.class_map.size());
        } else if (a == "--digits-from-signal") cfg.digits_from_signal = std::strtof(next(), nullptr);
        else { usage(argv[0]); return 2; }
    }

    // SA_RESTART 없이 등록해야 Ctrl+C 때 accept/recv 가 바로 빠져나온다
    struct sigaction sa{};
    sa.sa_handler = on_signal;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGINT, &sa, nullptr);
    sigaction(SIGTERM, &sa, nullptr);
    std::signal(SIGPIPE, SIG_IGN);

    auto det = make_detector(backend, cfg);
    if (!det || !det->load()) {
        std::fprintf(stderr, "검출기 초기화 실패 (backend=%s)\n", backend.c_str());
        return 1;
    }

    int ls = socket(AF_INET, SOCK_STREAM, 0);
    int one = 1;
    setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons(static_cast<uint16_t>(port));
    if (bind(ls, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0 || listen(ls, 1) != 0) {
        std::perror("bind/listen");
        return 1;
    }
    std::fprintf(stderr, "AI-G 추론 서버 대기 중 :%d (backend=%s)\n", port, det->name());

    while (g_running) {
        sockaddr_in peer{};
        socklen_t plen = sizeof(peer);
        int fd = accept(ls, reinterpret_cast<sockaddr*>(&peer), &plen);
        if (fd < 0) {
            if (errno == EINTR) continue;
            std::perror("accept");
            break;
        }
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
        char ip[INET_ADDRSTRLEN];
        inet_ntop(AF_INET, &peer.sin_addr, ip, sizeof(ip));
        std::fprintf(stderr, "클라이언트 연결: %s\n", ip);
        serve_client(fd, *det, cfg);
        close(fd);
        std::fprintf(stderr, "클라이언트 연결 종료: %s\n", ip);
    }
    close(ls);
    return 0;
}
