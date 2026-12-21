// 모델 없이 색만으로 신호를 찾는 백엔드.
//   - 학습 전에 Pi <-> AI-G <-> NATS 전체 흐름을 먼저 맞춰 볼 때
//   - 카메라와 TV 위치가 고정된 시연에서 YOLO 가 불안정할 때의 대안 (숫자창은 고정 좌표)
// 숫자창 박스 안의 픽셀은 신호 색 판정에서 뺀다 (숫자도 같은 색이므로).
// --mock-red / --mock-green 으로 램프 창을 따로 주면 빨강은 빨간 창, 초록은 초록 창 안에서만 센다.
// 웹캠은 램프 테두리를 연한 청록으로 찍기 때문에 함체 전체를 한 영역으로 잡으면 초록으로 오인한다.
#include <algorithm>
#include <cstdio>

#include "detector.h"

namespace {

constexpr int kStep = 2;           // 2픽셀 간격으로 샘플링
constexpr int kMinPixels = 60;     // 샘플 픽셀이 이보다 적으면 신호 없음

class MockDetector : public Detector {
public:
    explicit MockDetector(const DetectorConfig& cfg) : cfg_(cfg) {}

    bool load() override
    {
        if (!cfg_.has_mock_digits)
            std::fprintf(stderr, "[mock] --mock-digits 가 없어 숫자창은 내보내지 않습니다.\n");
        return true;
    }

    std::vector<Detection> detect(const uint8_t* rgb, int w, int h) override
    {
        struct Acc { int n = 0; int x1 = 1 << 30, y1 = 1 << 30, x2 = -1, y2 = -1; } red, green;
        const float* d = cfg_.mock_digits;
        const bool split = cfg_.has_mock_red && cfg_.has_mock_green;
        auto in = [](const float* r, int x, int y) { return x >= r[0] && x <= r[2] && y >= r[1] && y <= r[3]; };

        int sx0 = 0, sy0 = 0, sx1 = w - 1, sy1 = h - 1;
        if (split) {
            const float* a = cfg_.mock_red;
            const float* b = cfg_.mock_green;
            sx0 = static_cast<int>(std::min(a[0], b[0]));
            sy0 = static_cast<int>(std::min(a[1], b[1]));
            sx1 = static_cast<int>(std::max(a[2], b[2]));
            sy1 = static_cast<int>(std::max(a[3], b[3]));
        } else if (cfg_.has_mock_signal) {
            const float* s = cfg_.mock_signal;
            sx0 = static_cast<int>(s[0]);
            sy0 = static_cast<int>(s[1]);
            sx1 = static_cast<int>(s[2]);
            sy1 = static_cast<int>(s[3]);
        }
        sx0 = std::max(0, sx0);
        sy0 = std::max(0, sy0);
        sx1 = std::min(w - 1, sx1);
        sy1 = std::min(h - 1, sy1);

        for (int y = sy0; y <= sy1; y += kStep) {
            for (int x = sx0; x <= sx1; x += kStep) {
                if (cfg_.has_mock_digits && in(d, x, y)) continue;
                const uint8_t* p = rgb + (static_cast<size_t>(y) * w + x) * 3;
                int r = p[0], g = p[1], b = p[2];
                Acc* acc = nullptr;
                // 웹캠 실측: 빨강 LED (241,85,63), 초록 LED (0,166,125)~(0,170,193), 램프 테두리 (72,175,172)
                if (r > 150 && r - std::max(g, b) > 70) {
                    if (!split || in(cfg_.mock_red, x, y)) acc = &red;
                } else if (g > 150 && r < 60 && g - r > 100) {
                    if (!split || in(cfg_.mock_green, x, y)) acc = &green;
                }
                if (!acc) continue;
                acc->n++;
                acc->x1 = std::min(acc->x1, x);
                acc->y1 = std::min(acc->y1, y);
                acc->x2 = std::max(acc->x2, x);
                acc->y2 = std::max(acc->y2, y);
            }
        }
        std::vector<Detection> out;
        const Acc& best = red.n >= green.n ? red : green;
        if (best.n >= kMinPixels) {
            Detection det;
            det.cls = &best == &red ? 0 : 1;
            det.conf = std::min(1.f, best.n / 400.f);
            det.x1 = static_cast<float>(best.x1);
            det.y1 = static_cast<float>(best.y1);
            det.x2 = static_cast<float>(best.x2);
            det.y2 = static_cast<float>(best.y2);
            out.push_back(det);
        }
        if (cfg_.has_mock_digits) out.push_back(Detection{2, 1.f, d[0], d[1], d[2], d[3]});
        return out;
    }

    const char* name() const override { return "mock"; }

private:
    DetectorConfig cfg_;
};

}  // namespace

std::unique_ptr<Detector> make_mock_detector(const DetectorConfig& cfg)
{
    return std::make_unique<MockDetector>(cfg);
}

std::unique_ptr<Detector> make_detector(const std::string& backend, const DetectorConfig& cfg)
{
    if (backend == "npu") return make_npu_detector(cfg);
    if (backend == "onnx") return make_onnx_detector(cfg);
    if (backend == "mock") return make_mock_detector(cfg);
    std::fprintf(stderr, "알 수 없는 백엔드: %s (npu|onnx|mock)\n", backend.c_str());
    return nullptr;
}
