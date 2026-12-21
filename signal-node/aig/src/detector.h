#pragma once

#include <cstdint>
#include <memory>
#include <string>
#include <vector>

struct Detection {
    int cls;
    float conf;
    float x1, y1, x2, y2;  // 원본 이미지 픽셀 좌표
};

struct DetectorConfig {
    std::string model_path;
    int input_size = 640;       // YOLOv8 학습/내보내기 imgsz
    int num_classes = 3;        // red_signal, green_signal, digits
    float conf_thr = 0.35f;
    float nms_thr = 0.45f;

    // 모델 클래스 번호 -> 프로토콜 클래스 번호 (aig_protocol.h). -1 은 버린다. 비면 그대로 쓴다.
    //   팀 YOLOv5nu (0 person, 1 crosswalk, 2 pedestrian_red, 3 pedestrian_green): -1,-1,0,1
    std::vector<int> class_map;
    // 0 보다 크면, 숫자창 검출이 없을 때 가장 확실한 신호 상자의 아래쪽 이 비율을 숫자창으로 내보낸다
    // (신호등 전체를 감싸는 상자를 내는 모델용)
    float digits_from_signal = 0.f;

    // mock 백엔드 전용: 숫자창 위치를 고정 좌표로 준다 (x1,y1,x2,y2). 없으면 숫자창을 내보내지 않음
    bool has_mock_digits = false;
    float mock_digits[4] = {0, 0, 0, 0};
    // mock 백엔드 전용: 신호 램프를 찾을 영역 (x1,y1,x2,y2). 없으면 화면 전체
    bool has_mock_signal = false;
    float mock_signal[4] = {0, 0, 0, 0};
    // mock 백엔드 전용: 빨간/초록 램프 창 (함께 주면 --mock-signal 대신 쓴다)
    bool has_mock_red = false, has_mock_green = false;
    float mock_red[4] = {0, 0, 0, 0};
    float mock_green[4] = {0, 0, 0, 0};

    // npu 백엔드 전용 (model_path = tc-nn-toolkit 컴파일 결과 폴더)
    std::string npu_layout = "hwc";  // hwc | chw | rgba
    bool npu_bgr = false;
    int npu_cluster = 0;
};

class Detector {
public:
    virtual ~Detector() = default;
    virtual bool load() = 0;
    // rgb: width*height*3, RGB24
    virtual std::vector<Detection> detect(const uint8_t* rgb, int width, int height) = 0;
    virtual const char* name() const = 0;
};

// backend: "npu" | "onnx" | "mock"
std::unique_ptr<Detector> make_detector(const std::string& backend, const DetectorConfig& cfg);

std::unique_ptr<Detector> make_npu_detector(const DetectorConfig& cfg);
std::unique_ptr<Detector> make_onnx_detector(const DetectorConfig& cfg);
std::unique_ptr<Detector> make_mock_detector(const DetectorConfig& cfg);
