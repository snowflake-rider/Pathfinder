// TOPST AI-G NPU 백엔드
//
// 모델: tc-nn-toolkit 으로 YOLOv8 ONNX 를 변환/양자화/컴파일하고 build_network 로 net.so 를 만든 폴더
//   --model /home/root/signal_quantized   (net.so, npu_cmd.bin, quantized_network.bin)
// 후처리(DFL decode + NMS)는 net.so 안에서 CPU 가 돌린다. 여기서는 letterbox 입력을 넣고
// 돌려받은 상자를 원본 좌표로 되돌리기만 한다.
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <vector>

#include "detector.h"
#include "topst_npu.h"
#include "yolo_post.h"

namespace {

class NpuDetector : public Detector {
public:
    explicit NpuDetector(const DetectorConfig& cfg) : cfg_(cfg) {}

    bool load() override
    {
        if (cfg_.model_path.empty()) {
            std::fprintf(stderr, "[npu] --model 로 컴파일된 모델 폴더를 지정하세요\n");
            return false;
        }
        if (!npu_.open(cfg_.model_path, cfg_.npu_cluster)) return false;
        const int W = npu_.input_width(), H = npu_.input_height();
        const int bpp = cfg_.npu_layout == "rgba" ? 4 : 3;
        std::fprintf(stderr, "[npu] 모델 입력 %dx%d, 입력 버퍼 %d B, 배치 %s %s, type %d\n", W, H, npu_.input_size(),
                     cfg_.npu_layout.c_str(), cfg_.npu_bgr ? "BGR" : "RGB", npu_.net_type());
        if (W != H) {
            std::fprintf(stderr, "[npu] 정사각 입력 모델만 지원합니다 (%dx%d)\n", W, H);
            return false;
        }
        if (npu_.input_size() < W * H * bpp) {
            std::fprintf(stderr, "[npu] 입력 버퍼(%d B)가 %dx%dx%d 보다 작습니다. --npu-layout 을 확인하세요\n",
                         npu_.input_size(), W, H, bpp);
            return false;
        }
        if (npu_.net_type() != topst::kTypeDetector) {
            std::fprintf(stderr, "[npu] 검출 모델이 아닙니다 (type %d)\n", npu_.net_type());
            return false;
        }
        return true;
    }

    std::vector<Detection> detect(const uint8_t* rgb, int width, int height) override
    {
        const int S = npu_.input_width();
        Letterbox lb = letterbox_hwc_u8(rgb, width, height, S, lb_buf_);
        fill_input();

        std::vector<topst::NpuObject> objs;
        if (!npu_.run(objs)) return {};

        std::vector<Detection> dets;
        dets.reserve(objs.size());
        // 보드의 yolov8s 예제 모델로 확인한 결과 형식 (npu_probe)
        //   점수 0~1, 좌표는 letterbox 입력(SxS) 화소 좌표,
        //   클래스는 툴킷 yolo_detector.c 가 배경 자리로 +1 해서 돌려준다
        for (const auto& o : objs) {
            const int cls = o.cls - 1;
            if (o.score < cfg_.conf_thr) continue;
            if (cls < 0 || cls >= cfg_.num_classes) continue;
            auto unx = [&](float v) { return std::clamp((v - lb.pad_x) / lb.scale, 0.f, static_cast<float>(width)); };
            auto uny = [&](float v) { return std::clamp((v - lb.pad_y) / lb.scale, 0.f, static_cast<float>(height)); };
            Detection d{cls, o.score, unx(o.x_min), uny(o.y_min), unx(o.x_max), uny(o.y_max)};
            if (d.x2 > d.x1 && d.y2 > d.y1) dets.push_back(d);
        }
        return dets;
    }

    const char* name() const override { return "npu"; }

private:
    void fill_input()
    {
        uint8_t* in = npu_.input();
        const size_t plane = lb_buf_.size() / 3;
        const uint8_t* src = lb_buf_.data();
        const int r = cfg_.npu_bgr ? 2 : 0, b = cfg_.npu_bgr ? 0 : 2;
        if (cfg_.npu_layout == "chw") {
            for (size_t i = 0; i < plane; ++i) {
                in[i] = src[i * 3 + r];
                in[plane + i] = src[i * 3 + 1];
                in[2 * plane + i] = src[i * 3 + b];
            }
        } else if (cfg_.npu_layout == "rgba") {
            for (size_t i = 0; i < plane; ++i) {
                in[i * 4] = src[i * 3 + r];
                in[i * 4 + 1] = src[i * 3 + 1];
                in[i * 4 + 2] = src[i * 3 + b];
                in[i * 4 + 3] = 0;
            }
        } else if (cfg_.npu_bgr) {
            for (size_t i = 0; i < plane; ++i) {
                in[i * 3] = src[i * 3 + 2];
                in[i * 3 + 1] = src[i * 3 + 1];
                in[i * 3 + 2] = src[i * 3];
            }
        } else {
            std::memcpy(in, src, plane * 3);
        }
    }

    DetectorConfig cfg_;
    topst::Npu npu_;
    std::vector<uint8_t> lb_buf_;
};

}  // namespace

std::unique_ptr<Detector> make_npu_detector(const DetectorConfig& cfg)
{
    return std::make_unique<NpuDetector>(cfg);
}
