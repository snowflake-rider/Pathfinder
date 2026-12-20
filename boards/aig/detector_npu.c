/* OWNER: P3
 * YOLOv8s on the AI-G's Telechips NPU behind detector.h, ported from topst-mini
 * grid-navigation/topst/phase1_worker.c (network_run_sync, the bundled quantized model).
 * Build it only on the AI-G: `make board`. The SDK library resolves there alone.
 */
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#include "detector.h"

#define MODEL "/usr/share/yolov8s_quantized/"
#define NPU_MAX_BOXES 131072

typedef struct {
    int elapsed_us, dma, comp, all;
} npu_perf_t;

/* Matches the bundled Enlight detector's enlight_objs_t layout. */
typedef struct {
    float x1, x2, y1, y2;
    int16_t cls;
    float score;
    int16_t w, h;
} npu_box_t;

static struct {
    int count;
    npu_box_t boxes[NPU_MAX_BOXES];
} result;
static det_box_t boxes[NPU_MAX_BOXES];

struct detector {
    void *lib, *dev, *net, *in, *out, *input;
    int (*network_run_sync)(void *, void *, void *, unsigned *, npu_perf_t *);
    int (*network_run_postprocess)(void *, void *, void *);
    int (*buffer_close)(void *);
    int (*network_close)(void *);
    int (*npu_close)(void *);
};
static struct detector npu;

static detector_t *fail(const char *what) {
    fprintf(stderr, "detector_npu: failed: %s\n", what);
    return NULL;
}

#define API(type, name, ...)                                                                                 \
    type (*name)(__VA_ARGS__) = dlsym(d->lib, #name);                                                        \
    if (!name)                                                                                               \
    return fail(#name)

detector_t *detector_open(void) {
    struct detector *d = &npu;
    d->lib = dlopen("libtcndnpu.so.1", RTLD_NOW | RTLD_GLOBAL);
    if (!d->lib)
        return fail(dlerror());
    API(void *, npu_open, int);
    API(void *, network_load_from_file, void *, char *, char *, char *);
    API(int, network_get_input_width, void *);
    API(int, network_get_input_height, void *);
    API(int, network_get_input_size, void *);
    API(int, network_get_output_size, void *);
    API(void *, buffer_alloc, void *, int);
    API(void *, buffer_get_addr, void *);
    API(int, network_run_sync, void *, void *, void *, unsigned *, npu_perf_t *);
    API(int, network_run_postprocess, void *, void *, void *);
    API(int, buffer_close, void *);
    API(int, network_close, void *);
    API(int, npu_close, void *);
    d->network_run_sync = network_run_sync;
    d->network_run_postprocess = network_run_postprocess;
    d->buffer_close = buffer_close;
    d->network_close = network_close;
    d->npu_close = npu_close;

    if (!(d->dev = npu_open(0)))
        return fail("npu_open");
    d->net = network_load_from_file(d->dev, MODEL "net.so", MODEL "npu_cmd.bin", MODEL "quantized_network.bin");
    if (!d->net || network_get_input_width(d->net) != DETECTOR_SIDE ||
        network_get_input_height(d->net) != DETECTOR_SIDE || network_get_input_size(d->net) != DETECTOR_INPUT_BYTES)
        return fail("network_load_from_file: not a 640x640 RGB model");
    int out_bytes = network_get_output_size(d->net);
    if (out_bytes <= 0)
        return fail("network_get_output_size");
    d->in = buffer_alloc(d->dev, DETECTOR_INPUT_BYTES);
    d->out = buffer_alloc(d->dev, out_bytes);
    if (!d->in || !d->out || !(d->input = buffer_get_addr(d->in)))
        return fail("buffer_alloc");
    return d;
}

int detector_infer(detector_t *d, const unsigned char *rgb) {
    memcpy(d->input, rgb, DETECTOR_INPUT_BYTES);
    unsigned status = 0;
    npu_perf_t perf = {0};
    return d->network_run_sync(d->net, d->in, d->out, &status, &perf) == 0 && status == 0 ? 0 : -1;
}

int detector_boxes(detector_t *d, const det_box_t **out) {
    result.count = 0;
    int rc = d->network_run_postprocess(d->net, d->out, &result);
    if (rc < 0 || result.count < 0 || result.count > NPU_MAX_BOXES)
        return -1;
    for (int i = 0; i < result.count; i++) {
        npu_box_t b = result.boxes[i];
        boxes[i] = (det_box_t){.cls = b.cls, .score = b.score, .x1 = b.x1, .y1 = b.y1, .x2 = b.x2, .y2 = b.y2};
    }
    *out = boxes;
    return result.count;
}

void detector_close(detector_t *d) {
    d->buffer_close(d->in);
    d->buffer_close(d->out);
    d->network_close(d->net);
    d->npu_close(d->dev);
    dlclose(d->lib);
}

double detector_clock_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000.0 + t.tv_nsec / 1e6;
}
