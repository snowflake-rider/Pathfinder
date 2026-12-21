#include "yolo_post.h"

#include <algorithm>
#include <cmath>

namespace {

constexpr uint8_t kPadValue = 114;  // ultralytics letterbox 회색

Letterbox make_letterbox(int w, int h, int size)
{
    Letterbox lb;
    lb.size = size;
    lb.scale = std::min(size / static_cast<float>(w), size / static_cast<float>(h));
    int nw = static_cast<int>(std::lround(w * lb.scale));
    int nh = static_cast<int>(std::lround(h * lb.scale));
    lb.pad_x = (size - nw) / 2;
    lb.pad_y = (size - nh) / 2;
    return lb;
}

// 쌍선형 보간으로 letterbox 영역을 채운다. put(dst_x, dst_y, r, g, b)
template <typename Put>
void resize_into(const uint8_t* rgb, int w, int h, const Letterbox& lb, Put put)
{
    int nw = static_cast<int>(std::lround(w * lb.scale));
    int nh = static_cast<int>(std::lround(h * lb.scale));
    const float inv = 1.f / lb.scale;
    for (int y = 0; y < nh; y++) {
        float sy = std::max(0.f, (y + 0.5f) * inv - 0.5f);
        int y0 = std::min(static_cast<int>(sy), h - 1), y1 = std::min(y0 + 1, h - 1);
        float fy = sy - y0;
        for (int x = 0; x < nw; x++) {
            float sx = std::max(0.f, (x + 0.5f) * inv - 0.5f);
            int x0 = std::min(static_cast<int>(sx), w - 1), x1 = std::min(x0 + 1, w - 1);
            float fx = sx - x0;
            const uint8_t* p00 = rgb + (static_cast<size_t>(y0) * w + x0) * 3;
            const uint8_t* p01 = rgb + (static_cast<size_t>(y0) * w + x1) * 3;
            const uint8_t* p10 = rgb + (static_cast<size_t>(y1) * w + x0) * 3;
            const uint8_t* p11 = rgb + (static_cast<size_t>(y1) * w + x1) * 3;
            float c[3];
            for (int k = 0; k < 3; k++) {
                float top = p00[k] + (p01[k] - p00[k]) * fx;
                float bot = p10[k] + (p11[k] - p10[k]) * fx;
                c[k] = top + (bot - top) * fy;
            }
            put(x + lb.pad_x, y + lb.pad_y, c[0], c[1], c[2]);
        }
    }
}

float iou(const Detection& a, const Detection& b)
{
    float ix1 = std::max(a.x1, b.x1), iy1 = std::max(a.y1, b.y1);
    float ix2 = std::min(a.x2, b.x2), iy2 = std::min(a.y2, b.y2);
    float iw = std::max(0.f, ix2 - ix1), ih = std::max(0.f, iy2 - iy1);
    float inter = iw * ih;
    float ua = (a.x2 - a.x1) * (a.y2 - a.y1) + (b.x2 - b.x1) * (b.y2 - b.y1) - inter;
    return ua > 0 ? inter / ua : 0.f;
}

}  // namespace

Letterbox letterbox_chw_float(const uint8_t* rgb, int w, int h, int size, std::vector<float>& out)
{
    Letterbox lb = make_letterbox(w, h, size);
    const size_t plane = static_cast<size_t>(size) * size;
    out.assign(plane * 3, kPadValue / 255.f);
    float* r = out.data();
    float* g = r + plane;
    float* b = g + plane;
    resize_into(rgb, w, h, lb, [&](int x, int y, float cr, float cg, float cb) {
        size_t i = static_cast<size_t>(y) * size + x;
        r[i] = cr / 255.f;
        g[i] = cg / 255.f;
        b[i] = cb / 255.f;
    });
    return lb;
}

Letterbox letterbox_hwc_u8(const uint8_t* rgb, int w, int h, int size, std::vector<uint8_t>& out)
{
    Letterbox lb = make_letterbox(w, h, size);
    out.assign(static_cast<size_t>(size) * size * 3, kPadValue);
    resize_into(rgb, w, h, lb, [&](int x, int y, float cr, float cg, float cb) {
        uint8_t* p = out.data() + (static_cast<size_t>(y) * size + x) * 3;
        p[0] = static_cast<uint8_t>(cr + 0.5f);
        p[1] = static_cast<uint8_t>(cg + 0.5f);
        p[2] = static_cast<uint8_t>(cb + 0.5f);
    });
    return lb;
}

std::vector<Detection> decode_yolov8(const float* out, int num_classes, int num_anchors, bool channels_first,
                                     float conf_thr, float nms_thr, const Letterbox& lb, int img_w, int img_h)
{
    const int stride = 4 + num_classes;
    auto at = [&](int ch, int i) {
        return channels_first ? out[static_cast<size_t>(ch) * num_anchors + i]
                              : out[static_cast<size_t>(i) * stride + ch];
    };

    std::vector<Detection> cand;
    for (int i = 0; i < num_anchors; i++) {
        int best = 0;
        float best_s = at(4, i);
        for (int c = 1; c < num_classes; c++) {
            float s = at(4 + c, i);
            if (s > best_s) { best_s = s; best = c; }
        }
        if (best_s < conf_thr) continue;
        float cx = at(0, i), cy = at(1, i), bw = at(2, i), bh = at(3, i);
        Detection d;
        d.cls = best;
        d.conf = best_s;
        d.x1 = std::clamp((cx - bw / 2 - lb.pad_x) / lb.scale, 0.f, img_w - 1.f);
        d.y1 = std::clamp((cy - bh / 2 - lb.pad_y) / lb.scale, 0.f, img_h - 1.f);
        d.x2 = std::clamp((cx + bw / 2 - lb.pad_x) / lb.scale, 0.f, img_w - 1.f);
        d.y2 = std::clamp((cy + bh / 2 - lb.pad_y) / lb.scale, 0.f, img_h - 1.f);
        if (d.x2 > d.x1 && d.y2 > d.y1) cand.push_back(d);
    }

    std::sort(cand.begin(), cand.end(), [](const Detection& a, const Detection& b) { return a.conf > b.conf; });
    std::vector<Detection> keep;
    std::vector<bool> removed(cand.size(), false);
    for (size_t i = 0; i < cand.size(); i++) {
        if (removed[i]) continue;
        keep.push_back(cand[i]);
        for (size_t j = i + 1; j < cand.size(); j++)
            if (!removed[j] && cand[j].cls == cand[i].cls && iou(cand[i], cand[j]) > nms_thr) removed[j] = true;
    }
    return keep;
}
