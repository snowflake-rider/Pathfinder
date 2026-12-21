#pragma once

#include <cstdint>
#include <vector>

#include "detector.h"

// YOLOv8 전처리/후처리 (백엔드 공용, OpenCV 불필요)

struct Letterbox {
    float scale = 1.f;
    int pad_x = 0, pad_y = 0;
    int size = 640;
};

// RGB24 -> 정사각 letterbox, float CHW, 0~1 정규화 (ONNX/FP 모델 입력)
Letterbox letterbox_chw_float(const uint8_t* rgb, int w, int h, int size, std::vector<float>& out);

// RGB24 -> 정사각 letterbox, uint8 HWC (INT8 양자화 NPU 모델이 흔히 받는 입력)
Letterbox letterbox_hwc_u8(const uint8_t* rgb, int w, int h, int size, std::vector<uint8_t>& out);

// YOLOv8 검출 헤드 출력 해석 + 클래스별 NMS
//   out: float 텐서. channels_first=true 이면 [4+nc, N] (ultralytics 기본 [1,4+nc,8400]),
//        false 이면 [N, 4+nc]
//   좌표는 letterbox 를 되돌려 원본 이미지 좌표로 돌려준다.
std::vector<Detection> decode_yolov8(const float* out, int num_classes, int num_anchors, bool channels_first,
                                     float conf_thr, float nms_thr, const Letterbox& lb, int img_w, int img_h);
