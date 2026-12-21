#pragma once
// TOPST AI-G (Telechips TCC750x) NPU 런타임 래퍼
//
// 보드의 /usr/lib/libtcndnpu.so.1 에는 공개 헤더가 없다. 함수 형태는 보드의 tcnnapp(tc-nn-app 2.0.5)이
// 라이브러리를 부르는 방식에서 복원했다. 빌드 PC 에 라이브러리가 없어도 되도록 dlopen 으로 연다.
//
// 모델 폴더 = tc-nn-toolkit 컴파일 결과 (build_network 로 만든 net.so 포함)
//   <dir>/net.so                 후처리(YOLO decode + NMS) 가 들어 있는 네트워크 객체
//   <dir>/npu_cmd.bin            NPU 명령어
//   <dir>/quantized_network.bin  양자화 가중치
//
// 호출 순서 (tcnnapp 과 같음)
//   npu_open(0) -> network_load_from_file(npu, so, cmd, param)
//   -> buffer_alloc(npu, 입력크기), buffer_alloc(npu, network_get_output_size)
//   -> 입력 버퍼 virt 에 영상 복사 -> network_run(sync) -> network_run_postprocess -> enlight_objs_t
#include <cstdint>
#include <string>
#include <vector>

namespace topst {

constexpr int kTypeDetector = 2;  // ENLIGHT_POST_DETECTOR

// libtcndnpu 의 버퍼 객체 (buffer_alloc 디스어셈블로 확인한 배치)
struct NpuBuffer {
    int fd;
    int size;
    void* virt;
    uint64_t phys;
};

// tc-nn-toolkit build_network/enlight/enlight_data_type.h 의 enlight_obj_t 와 같은 배치
struct EnlightObj {
    float x_min, x_max, y_min, y_max;
    int16_t cls;
    float score;
    int16_t img_w, img_h;
};
static_assert(sizeof(EnlightObj) == 28, "enlight_obj_t 배치가 다릅니다");

struct NpuObject {
    int cls;
    float score;  // 라이브러리가 준 값 그대로
    float x_min, y_min, x_max, y_max;
    int img_w, img_h;
};

class Npu {
public:
    Npu() = default;
    ~Npu();
    Npu(const Npu&) = delete;
    Npu& operator=(const Npu&) = delete;

    // cluster: 0 또는 1 (/dev/npu0, /dev/npu1)
    bool open(const std::string& model_dir, int cluster = 0);
    void close();

    int input_width() const { return in_w_; }
    int input_height() const { return in_h_; }
    int input_size() const { return in_size_; }  // 바이트
    int output_size() const { return out_size_; }
    int net_type() const { return net_type_; }   // enlight_postproc_t: 1 분류, 2 검출, 3 사용자 정의
    uint8_t* input() const { return in_ ? static_cast<uint8_t*>(in_->virt) : nullptr; }

    // 입력 버퍼를 채운 뒤 호출. npu_us: NPU 가 보고한 실행 시간(us), 실패 시 false
    bool run(std::vector<NpuObject>& objs, uint64_t* npu_us = nullptr, int timeout_ms = 1000);

private:
    bool load_symbols();

    void* lib_ = nullptr;
    void* npu_ = nullptr;
    void* net_ = nullptr;
    NpuBuffer* in_ = nullptr;
    NpuBuffer* out_ = nullptr;
    int in_w_ = 0, in_h_ = 0, in_size_ = 0, out_size_ = 0, net_type_ = 0;
    std::vector<uint8_t> objs_buf_;
};

}  // namespace topst
