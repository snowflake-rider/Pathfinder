/* OWNER: P3
 * The Server test detector behind detector.h: no NPU, no model. Every inference answers with the boxes of
 * the JSON file named by AIG_STUB_BOXES (the shape of tests/fixtures/wire/aig_boxes_mixed.json, frame
 * pixels), moved down by DETECTOR_LETTERBOX as the real detector reports them. With AIG_STUB_BOXES unset
 * it finds nothing. Its clock stands still, so every timing in a reply prints as 0.0000.
 */
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "detector.h"

#define STUB_MAX_BOXES 4096

struct detector {
    int count;
    det_box_t boxes[STUB_MAX_BOXES];
};
static struct detector stub;

/* Reads the "boxes" array of [cls, score, x1, y1, x2, y2] lists. 0 on success. */
static int parse_boxes(const char *text) {
    const char *p = strstr(text, "\"boxes\"");
    if (!p || !(p = strchr(p, '[')))
        return -1;
    int depth = 0, k = 0;
    double v[TOPST_AIG_BOX_LEN];
    for (; *p; p++) {
        if (*p == '[') {
            if (++depth == 2)
                k = 0;
        } else if (*p == ']') {
            if (depth == 2) {
                if (k != TOPST_AIG_BOX_LEN || stub.count == STUB_MAX_BOXES)
                    return -1;
                stub.boxes[stub.count++] = (det_box_t){
                    .cls = (int)v[0],
                    .score = (float)v[1],
                    .x1 = (float)v[2],
                    .y1 = (float)v[3] + DETECTOR_LETTERBOX,
                    .x2 = (float)v[4],
                    .y2 = (float)v[5] + DETECTOR_LETTERBOX,
                };
            }
            if (--depth == 0)
                return 0;
        } else if (depth == 2 && (*p == '-' || isdigit((unsigned char)*p))) {
            if (k == TOPST_AIG_BOX_LEN)
                return -1;
            char *end;
            v[k++] = strtod(p, &end);
            p = end - 1;
        }
    }
    return -1;
}

detector_t *detector_open(void) {
    stub.count = 0;
    const char *path = getenv("AIG_STUB_BOXES");
    if (!path)
        return &stub;
    static char text[1 << 20];
    FILE *f = fopen(path, "r");
    size_t n = f ? fread(text, 1, sizeof(text) - 1, f) : 0;
    if (f)
        fclose(f);
    text[n] = '\0';
    if (!f || parse_boxes(text) != 0) {
        fprintf(stderr, "detector_stub: cannot read boxes from %s\n", path);
        return NULL;
    }
    return &stub;
}

int detector_infer(detector_t *d, const unsigned char *rgb) {
    (void)d;
    (void)rgb;
    return 0;
}

int detector_boxes(detector_t *d, const det_box_t **boxes) {
    *boxes = d->boxes;
    return d->count;
}

void detector_close(detector_t *d) { (void)d; }

double detector_clock_ms(void) { return 0.0; }
