// OpenCV DNN 으로 ONNX 모델을 CPU 에서 돌리는 백엔드.
// NPU 연동 전에 학습한 모델이 맞게 동작하는지, 그리고 전체 파이프라인을 확인하는 용도.
#include <cstdio>

#include "detector.h"
#include "yolo_post.h"

#ifdef HAVE_OPENCV
#include <opencv2/dnn.hpp>

namespace {

class OnnxDetector : public Detector {
public:
    explicit OnnxDetector(const DetectorConfig& cfg) : cfg_(cfg) {}

    bool load() override
    {
        try {
            net_ = cv::dnn::readNetFromONNX(cfg_.model_path);
        } catch (const cv::Exception& e) {
            std::fprintf(stderr, "[onnx] 모델 로드 실패: %s\n", e.what());
            return false;
        }
        net_.setPreferableBackend(cv::dnn::DNN_BACKEND_OPENCV);
        net_.setPreferableTarget(cv::dnn::DNN_TARGET_CPU);
        return !net_.empty();
    }

    std::vector<Detection> detect(const uint8_t* rgb, int width, int height) override
    {
        Letterbox lb = letterbox_chw_float(rgb, width, height, cfg_.input_size, input_);
        int sz[4] = {1, 3, cfg_.input_size, cfg_.input_size};
        cv::Mat blob(4, sz, CV_32F, input_.data());
        net_.setInput(blob);
        cv::Mat out = net_.forward();  // [1, 4+nc, N] 또는 [1, N, 4+nc]
        if (out.dims != 3) {
            std::fprintf(stderr, "[onnx] 예상하지 못한 출력 차원 %d\n", out.dims);
            return {};
        }
        int a = out.size[1], b = out.size[2];
        bool channels_first = a < b;
        int num_anchors = channels_first ? b : a;
        int nc = (channels_first ? a : b) - 4;
        if (!out.isContinuous()) out = out.clone();
        return decode_yolov8(out.ptr<float>(), nc, num_anchors, channels_first, cfg_.conf_thr, cfg_.nms_thr, lb,
                             width, height);
    }

    const char* name() const override { return "onnx"; }

private:
    DetectorConfig cfg_;
    cv::dnn::Net net_;
    std::vector<float> input_;
};

}  // namespace

std::unique_ptr<Detector> make_onnx_detector(const DetectorConfig& cfg)
{
    return std::make_unique<OnnxDetector>(cfg);
}

#else

std::unique_ptr<Detector> make_onnx_detector(const DetectorConfig&)
{
    std::fprintf(stderr, "[onnx] OpenCV(dnn) 없이 빌드되어 onnx 백엔드를 쓸 수 없습니다.\n");
    return nullptr;
}

#endif
