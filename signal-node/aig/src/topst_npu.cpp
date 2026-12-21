#include "topst_npu.h"

#include <dlfcn.h>

#include <cstdio>
#include <cstring>

namespace topst {
namespace {

// 복원한 함수 형태 (aarch64 호출 규약으로 확인)
using fn_npu_open = void* (*)(int cluster);
using fn_npu_close = int (*)(void* npu);
using fn_network_load_from_file = void* (*)(void* npu, const char* so_path, const char* cmd_path,
                                            const char* param_path);
using fn_network_close = int (*)(void* net);
using fn_network_get_int = int (*)(void* net);
using fn_buffer_alloc = NpuBuffer* (*)(void* npu, int size);
using fn_buffer_close = int (*)(NpuBuffer* buf);
// times[0] = 실행 시간(us), times[1] = 미확인. async=0 이면 동기 실행
using fn_network_run = int (*)(void* net, NpuBuffer* in, NpuBuffer* out, uint64_t* reserved, int async,
                               uint64_t times[2], int timeout_ms);
using fn_network_run_postprocess = int (*)(void* net, NpuBuffer* out, void* objs);

struct Api {
    fn_npu_open npu_open;
    fn_npu_close npu_close;
    fn_network_load_from_file network_load_from_file;
    fn_network_close network_close;
    fn_network_get_int network_get_input_width;
    fn_network_get_int network_get_input_height;
    fn_network_get_int network_get_input_size;
    fn_network_get_int network_get_output_size;
    fn_network_get_int network_get_type;
    fn_buffer_alloc buffer_alloc;
    fn_buffer_close buffer_close;
    fn_network_run network_run;
    fn_network_run_postprocess network_run_postprocess;
} g_api;

// enlight_objs_t = { int cnt; enlight_obj_t obj[MAX_DETECT_BOX]; }
// 툴킷 기본값 MAX_DETECT_BOX = 131072. 후처리는 cnt 개만 쓰지만 넉넉히 잡는다.
constexpr size_t kMaxDetectBox = 131072;
constexpr size_t kObjsOffset = 4;  // int cnt 뒤, EnlightObj 는 4바이트 정렬

}  // namespace

Npu::~Npu() { close(); }

bool Npu::load_symbols()
{
    lib_ = dlopen("libtcndnpu.so.1", RTLD_NOW);
    if (!lib_) {
        std::fprintf(stderr, "[npu] libtcndnpu.so.1 을 열 수 없습니다: %s\n", dlerror());
        return false;
    }
    bool ok = true;
    auto sym = [&](const char* name) -> void* {
        void* p = dlsym(lib_, name);
        if (!p) {
            std::fprintf(stderr, "[npu] 심볼 없음: %s\n", name);
            ok = false;
        }
        return p;
    };
    g_api.npu_open = reinterpret_cast<fn_npu_open>(sym("npu_open"));
    g_api.npu_close = reinterpret_cast<fn_npu_close>(sym("npu_close"));
    g_api.network_load_from_file = reinterpret_cast<fn_network_load_from_file>(sym("network_load_from_file"));
    g_api.network_close = reinterpret_cast<fn_network_close>(sym("network_close"));
    g_api.network_get_input_width = reinterpret_cast<fn_network_get_int>(sym("network_get_input_width"));
    g_api.network_get_input_height = reinterpret_cast<fn_network_get_int>(sym("network_get_input_height"));
    g_api.network_get_input_size = reinterpret_cast<fn_network_get_int>(sym("network_get_input_size"));
    g_api.network_get_output_size = reinterpret_cast<fn_network_get_int>(sym("network_get_output_size"));
    g_api.network_get_type = reinterpret_cast<fn_network_get_int>(sym("network_get_type"));
    g_api.buffer_alloc = reinterpret_cast<fn_buffer_alloc>(sym("buffer_alloc"));
    g_api.buffer_close = reinterpret_cast<fn_buffer_close>(sym("buffer_close"));
    g_api.network_run = reinterpret_cast<fn_network_run>(sym("network_run"));
    g_api.network_run_postprocess = reinterpret_cast<fn_network_run_postprocess>(sym("network_run_postprocess"));
    return ok;
}

bool Npu::open(const std::string& model_dir, int cluster)
{
    close();
    if (!load_symbols()) return false;

    npu_ = g_api.npu_open(cluster);
    if (!npu_) {
        std::fprintf(stderr, "[npu] npu_open(%d) 실패 (/dev/npu%d)\n", cluster, cluster);
        return false;
    }
    std::string dir = model_dir;
    if (!dir.empty() && dir.back() == '/') dir.pop_back();
    const std::string so = dir + "/net.so", cmd = dir + "/npu_cmd.bin", param = dir + "/quantized_network.bin";
    net_ = g_api.network_load_from_file(npu_, so.c_str(), cmd.c_str(), param.c_str());
    if (!net_) {
        std::fprintf(stderr, "[npu] 모델 로드 실패: %s (net.so, npu_cmd.bin, quantized_network.bin 확인)\n",
                     dir.c_str());
        return false;
    }
    in_w_ = g_api.network_get_input_width(net_);
    in_h_ = g_api.network_get_input_height(net_);
    in_size_ = g_api.network_get_input_size(net_);
    out_size_ = g_api.network_get_output_size(net_);
    net_type_ = g_api.network_get_type(net_);
    if (in_w_ <= 0 || in_h_ <= 0 || in_size_ <= 0 || out_size_ <= 0) {
        std::fprintf(stderr, "[npu] 모델 정보 이상: in %dx%d size %d out %d\n", in_w_, in_h_, in_size_, out_size_);
        return false;
    }
    in_ = g_api.buffer_alloc(npu_, in_size_);
    out_ = g_api.buffer_alloc(npu_, out_size_);
    if (!in_ || !out_ || !in_->virt || !out_->virt) {
        std::fprintf(stderr, "[npu] DMA 버퍼 할당 실패\n");
        return false;
    }
    std::memset(in_->virt, 0, static_cast<size_t>(in_size_));
    objs_buf_.assign(kObjsOffset + kMaxDetectBox * sizeof(EnlightObj), 0);
    return true;
}

void Npu::close()
{
    if (in_) g_api.buffer_close(in_);
    if (out_) g_api.buffer_close(out_);
    if (net_) g_api.network_close(net_);
    if (npu_) g_api.npu_close(npu_);
    in_ = out_ = nullptr;
    net_ = npu_ = nullptr;
    if (lib_) dlclose(lib_);
    lib_ = nullptr;
}

bool Npu::run(std::vector<NpuObject>& objs, uint64_t* npu_us, int timeout_ms)
{
    objs.clear();
    if (!net_) return false;
    uint64_t times[2] = {0, 0};
    uint64_t reserved = 0;  // tcnnapp 도 스택 변수 주소를 넘긴다
    if (g_api.network_run(net_, in_, out_, &reserved, 0, times, timeout_ms) < 0) {
        std::fprintf(stderr, "[npu] network_run 실패\n");
        return false;
    }
    // tcnnapp 은 times[0] 의 하위 32비트를 us 로 읽는다
    if (npu_us) *npu_us = times[0] & 0xffffffffu;
    if (net_type_ != kTypeDetector) return true;  // 검출 모델이 아님

    int32_t cnt = 0;
    std::memcpy(objs_buf_.data(), &cnt, sizeof(cnt));
    if (g_api.network_run_postprocess(net_, out_, objs_buf_.data()) < 0) {
        std::fprintf(stderr, "[npu] network_run_postprocess 실패\n");
        return false;
    }
    std::memcpy(&cnt, objs_buf_.data(), sizeof(cnt));
    if (cnt < 0 || static_cast<size_t>(cnt) > kMaxDetectBox) {
        std::fprintf(stderr, "[npu] 검출 개수 이상: %d\n", cnt);
        return false;
    }
    objs.reserve(static_cast<size_t>(cnt));
    for (int i = 0; i < cnt; ++i) {
        EnlightObj o;
        std::memcpy(&o, objs_buf_.data() + kObjsOffset + static_cast<size_t>(i) * sizeof(EnlightObj), sizeof(o));
        objs.push_back({o.cls, o.score, o.x_min, o.y_min, o.x_max, o.y_max, o.img_w, o.img_h});
    }
    return true;
}

}  // namespace topst
