/* OWNER: P3
 * A fake Telechips NPU runtime: builds as libtcndnpu.so.1 so detector_npu.c can dlopen it off the board.
 * It exports the thirteen symbols detector_npu.c resolves, with the signatures topst-mini
 * grid-navigation/topst/phase1_worker.c:59-71 declares, and answers every inference with canned YOLOv8s
 * output. FAKE_NPU_SCENARIO picks the answer:
 *   mixed (default)  the boxes of tests/fixtures/wire/aig_boxes_mixed.json, classes 1, 3, 1, 62
 *   none             no boxes
 *   max              400 boxes, every other one class 1, the rest class 0 or 62
 *   run_fail         network_run_sync returns -1
 *   status_fail      network_run_sync returns 0 with a nonzero status
 *   post_fail        network_run_postprocess returns -1
 *   overflow         network_run_postprocess reports one box more than the result buffer holds
 *   open_fail        npu_open returns NULL
 *   bad_model        the model's input is 416x416
 * Boxes are in the detector's 640x640 input pixels, letterbox included, as the real postprocess reports them.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define SIDE 640
#define LETTERBOX 80
#define INPUT_BYTES (SIDE * SIDE * 3)
#define OUTPUT_BYTES (1 << 20)
#define RESULT_CAPACITY 131072 /* the result buffer topst-mini hands network_run_postprocess */
#define MAX_SCENARIO_BOXES 400

typedef struct {
    int elapsed_us, dma, comp, all;
} npu_perf_t;

/* The bundled Enlight detector's enlight_objs_t, as topst-mini phase1_worker.c:20-26 lays it out.
 * Defined here on its own, not shared with detector_npu.c, so a layout mismatch between the two shows. */
typedef struct {
    float x1, x2, y1, y2;
    int16_t cls;
    float score;
    int16_t w, h;
} enlight_objs_t;
_Static_assert(sizeof(enlight_objs_t) == 28, "enlight_objs_t is 28 bytes");

typedef struct {
    int count;
    enlight_objs_t boxes[];
} enlight_result_t;

typedef enum { MIXED, NONE, MAX, RUN_FAIL, STATUS_FAIL, POST_FAIL, OVERFLOW, OPEN_FAIL, BAD_MODEL } scenario_t;

static const char *const NAMES[] = {"mixed",     "none",      "max",      "run_fail", "status_fail",
                                    "post_fail", "overflow",  "open_fail", "bad_model"};

typedef struct {
    int size;
    unsigned char *data;
} buffer_t;

static struct {
    scenario_t scenario;
    int open_buffers;
} dev;
static int net; /* the one network handle; its address is the handle */

static int scenario_from_env(scenario_t *out) {
    const char *name = getenv("FAKE_NPU_SCENARIO");
    if (!name) {
        *out = MIXED;
        return 0;
    }
    for (size_t i = 0; i < sizeof(NAMES) / sizeof(NAMES[0]); i++)
        if (!strcmp(name, NAMES[i])) {
            *out = (scenario_t)i;
            return 0;
        }
    fprintf(stderr, "fake_npu: unknown FAKE_NPU_SCENARIO %s\n", name);
    return -1;
}

void *npu_open(int index) {
    if (index != 0 || scenario_from_env(&dev.scenario) != 0 || dev.scenario == OPEN_FAIL)
        return NULL;
    dev.open_buffers = 0;
    return &dev;
}

void *network_load_from_file(void *d, char *net_so, char *cmd_bin, char *weights_bin) {
    if (d != &dev || !net_so || !cmd_bin || !weights_bin)
        return NULL;
    return &net;
}

static int side(void *n) { return n == &net ? (dev.scenario == BAD_MODEL ? 416 : SIDE) : -1; }
int network_get_input_width(void *n) { return side(n); }
int network_get_input_height(void *n) { return side(n); }
int network_get_input_size(void *n) { return n == &net ? side(n) * side(n) * 3 : -1; }
int network_get_output_size(void *n) { return n == &net ? OUTPUT_BYTES : -1; }

void *buffer_alloc(void *d, int size) {
    if (d != &dev || size <= 0)
        return NULL;
    buffer_t *b = malloc(sizeof(*b));
    if (!b || !(b->data = calloc(1, (size_t)size))) {
        free(b);
        return NULL;
    }
    b->size = size;
    dev.open_buffers++;
    return b;
}

void *buffer_get_addr(void *b) { return b ? ((buffer_t *)b)->data : NULL; }

int buffer_close(void *b) {
    if (!b)
        return -1;
    free(((buffer_t *)b)->data);
    free(b);
    dev.open_buffers--;
    return 0;
}

/* The worker letterboxes the 640x480 frame with grey 114 rows above and below it. */
static int letterboxed(const buffer_t *in) {
    for (int i = 0; i < SIDE * LETTERBOX * 3; i++)
        if (in->data[i] != 114 || in->data[INPUT_BYTES - 1 - i] != 114)
            return 0;
    return 1;
}

int network_run_sync(void *n, void *in, void *out, unsigned *status, npu_perf_t *perf) {
    buffer_t *i = in, *o = out;
    if (n != &net || !i || !o || !status || !perf || i->size != INPUT_BYTES || o->size != OUTPUT_BYTES)
        return -1;
    if (!letterboxed(i)) {
        fprintf(stderr, "fake_npu: input is not a letterboxed 640x480 frame\n");
        return -1;
    }
    if (dev.scenario == RUN_FAIL)
        return -1;
    *status = dev.scenario == STATUS_FAIL ? 3 : 0;
    *perf = (npu_perf_t){.elapsed_us = 1000, .dma = 100, .comp = 800, .all = 1000};
    return 0;
}

static enlight_objs_t box(int cls, float score, float x1, float y1, float x2, float y2) {
    return (enlight_objs_t){.x1 = x1, .x2 = x2, .y1 = y1, .y2 = y2, .cls = (int16_t)cls, .score = score,
                            .w = (int16_t)(x2 - x1), .h = (int16_t)(y2 - y1)};
}

int network_run_postprocess(void *n, void *out, void *result) {
    enlight_result_t *r = result;
    if (n != &net || !out || !r || dev.scenario == POST_FAIL)
        return -1;
    switch (dev.scenario) {
    case MIXED: /* aig_boxes_mixed.json, moved down by the letterbox */
        r->boxes[0] = box(1, 0.875f, 100.0f, 120.0f + LETTERBOX, 180.0f, 300.0f + LETTERBOX);
        r->boxes[1] = box(3, 0.75f, 300.0f, 200.0f + LETTERBOX, 360.0f, 260.0f + LETTERBOX);
        r->boxes[2] = box(1, 0.625f, 400.5f, 60.0f + LETTERBOX, 452.0f, 210.5f + LETTERBOX);
        r->boxes[3] = box(62, 0.5f, 10.0f, 10.0f + LETTERBOX, 50.0f, 40.0f + LETTERBOX);
        r->count = 4;
        break;
    case MAX: /* people at even i, so the k-th person has x1 == 2k */
        for (int i = 0; i < MAX_SCENARIO_BOXES; i++)
            r->boxes[i] = box(i % 2 ? (i % 4 == 1 ? 0 : 62) : 1, 0.5f, (float)i, 1.0f + LETTERBOX, (float)i + 1,
                              2.0f + LETTERBOX);
        r->count = MAX_SCENARIO_BOXES;
        break;
    case OVERFLOW:
        r->count = RESULT_CAPACITY + 1;
        break;
    default:
        r->count = 0;
    }
    return 0;
}

int network_close(void *n) { return n == &net ? 0 : -1; }

int npu_close(void *d) {
    if (d != &dev)
        return -1;
    if (dev.open_buffers != 0) {
        fprintf(stderr, "fake_npu: npu_close with %d buffers open\n", dev.open_buffers);
        return -1;
    }
    return 0;
}
