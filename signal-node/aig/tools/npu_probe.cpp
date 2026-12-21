// NPU 연동 확인용 도구 (AI-G 보드에서 실행)
//
//   npu_probe <모델폴더> <이미지.ppm> [hwc|chw|rgba] [rgb|bgr] [반복횟수]
//   npu_probe /usr/share/yolov8s_quantized dog.ppm hwc rgb 20
//
// 입력 크기/형식, NPU 실행 시간, 후처리가 돌려준 검출 결과(좌표·점수 원값)를 그대로 출력한다.
// 입력 배치(HWC/CHW, RGB/BGR)를 바꿔 가며 결과가 맞는 조합을 찾는 데 쓴다.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "topst_npu.h"

namespace {

bool load_ppm(const char* path, std::vector<uint8_t>& rgb, int& w, int& h)
{
    FILE* f = std::fopen(path, "rb");
    if (!f) return false;
    char magic[3] = {0};
    int maxv = 0;
    bool ok = std::fscanf(f, "%2s %d %d %d", magic, &w, &h, &maxv) == 4 && std::strcmp(magic, "P6") == 0 &&
              maxv == 255 && w > 0 && h > 0;
    if (ok) {
        std::fgetc(f);
        rgb.resize(static_cast<size_t>(w) * h * 3);
        ok = std::fread(rgb.data(), 1, rgb.size(), f) == rgb.size();
    }
    std::fclose(f);
    return ok;
}

}  // namespace

int main(int argc, char** argv)
{
    if (argc < 3) {
        std::fprintf(stderr, "사용법: %s <모델폴더> <이미지.ppm> [hwc|chw|rgba] [rgb|bgr] [반복]\n", argv[0]);
        return 2;
    }
    const std::string layout = argc > 3 ? argv[3] : "hwc";
    const bool bgr = argc > 4 && std::strcmp(argv[4], "bgr") == 0;
    const int repeat = argc > 5 ? std::atoi(argv[5]) : 1;

    std::vector<uint8_t> img;
    int iw = 0, ih = 0;
    if (!load_ppm(argv[2], img, iw, ih)) {
        std::fprintf(stderr, "PPM(P6) 을 읽을 수 없습니다: %s\n", argv[2]);
        return 1;
    }

    topst::Npu npu;
    if (!npu.open(argv[1])) return 1;
    const int W = npu.input_width(), H = npu.input_height();
    std::printf("모델 입력 %dx%d, 입력 버퍼 %d B (= W*H*%.2f), 출력 버퍼 %d B, type %d\n", W, H, npu.input_size(),
                static_cast<double>(npu.input_size()) / (W * H), npu.output_size(), npu.net_type());

    // letterbox (비율 유지, 회색 114), 최근접 보간이면 충분
    const float s = std::min(static_cast<float>(W) / iw, static_cast<float>(H) / ih);
    const int nw = static_cast<int>(iw * s + 0.5f), nh = static_cast<int>(ih * s + 0.5f);
    const int px = (W - nw) / 2, py = (H - nh) / 2;
    std::vector<uint8_t> lb(static_cast<size_t>(W) * H * 3, 114);
    for (int y = 0; y < nh; ++y) {
        const int sy = std::min(ih - 1, static_cast<int>(y / s));
        for (int x = 0; x < nw; ++x) {
            const int sx = std::min(iw - 1, static_cast<int>(x / s));
            std::memcpy(&lb[(static_cast<size_t>(y + py) * W + x + px) * 3], &img[(static_cast<size_t>(sy) * iw + sx) * 3], 3);
        }
    }

    uint8_t* in = npu.input();
    const size_t plane = static_cast<size_t>(W) * H;
    for (size_t i = 0; i < plane; ++i) {
        uint8_t c[3] = {lb[i * 3], lb[i * 3 + 1], lb[i * 3 + 2]};
        if (bgr) std::swap(c[0], c[2]);
        if (layout == "chw") {
            for (int k = 0; k < 3; ++k) in[k * plane + i] = c[k];
        } else if (layout == "rgba") {
            in[i * 4] = c[0];
            in[i * 4 + 1] = c[1];
            in[i * 4 + 2] = c[2];
            in[i * 4 + 3] = 0;
        } else {
            std::memcpy(&in[i * 3], c, 3);
        }
    }
    std::printf("letterbox: scale %.4f pad (%d,%d), 배치 %s %s\n", s, px, py, layout.c_str(), bgr ? "BGR" : "RGB");

    std::vector<topst::NpuObject> objs;
    double total_ms = 0;
    uint64_t npu_us = 0;
    for (int r = 0; r < repeat; ++r) {
        auto t0 = std::chrono::steady_clock::now();
        if (!npu.run(objs, &npu_us)) return 1;
        total_ms += std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
    }
    std::printf("실행 %d회 평균 %.1f ms (NPU 보고 %llu us)\n", repeat, total_ms / repeat,
                static_cast<unsigned long long>(npu_us));
    std::printf("검출 %zu개\n", objs.size());
    for (const auto& o : objs) {
        std::printf("  cls %3d score %8.3f  x %7.1f~%7.1f  y %7.1f~%7.1f  img %dx%d\n", o.cls, o.score, o.x_min,
                    o.x_max, o.y_min, o.y_max, o.img_w, o.img_h);
    }
    return 0;
}
