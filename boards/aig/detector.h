/* OWNER: P3
 * The seam between the AI-G worker and YOLOv8s (design doc: Boards).
 * detector_npu.c runs the model on the board's NPU; detector_stub.c stands in for it in the Server tests.
 */
#ifndef AIG_DETECTOR_H
#define AIG_DETECTOR_H

#include "topst_protocol.h"

/* The detector sees a square RGB image, DETECTOR_SIDE x DETECTOR_SIDE x 3 bytes: the 640x480 frame
 * letterboxed with DETECTOR_LETTERBOX rows of grey above and below it. */
#define DETECTOR_SIDE TOPST_FRAME_WIDTH
#define DETECTOR_LETTERBOX ((DETECTOR_SIDE - TOPST_FRAME_HEIGHT) / 2)
#define DETECTOR_INPUT_BYTES (DETECTOR_SIDE * DETECTOR_SIDE * 3)

/* One detection in the detector's input pixels, letterbox included. cls is one-based (TOPST_PERSON_CLASS). */
typedef struct {
    int cls;
    float score, x1, y1, x2, y2;
} det_box_t;

typedef struct detector detector_t;

/* NULL on failure, with the reason on stderr. */
detector_t *detector_open(void);
/* Runs the model on one input image. 0 on success, -1 on failure. */
int detector_infer(detector_t *d, const unsigned char *rgb);
/* Points *boxes at every detection of the last inference, every class, in the detector's order.
 * Returns their count, or -1 on failure. The boxes stay valid until the next detector_infer. */
int detector_boxes(detector_t *d, const det_box_t **boxes);
void detector_close(detector_t *d);

/* The clock the worker times each phase with, in ms. The stub's stands still, so its replies are byte-stable. */
double detector_clock_ms(void);

#endif /* AIG_DETECTOR_H */
