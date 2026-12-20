/* OWNER: P3
 * The people-only filter (design doc: Verification › Protocol and schema, Boards › Exchange › People only).
 * Usage: test_filter aig_boxes_mixed.json
 */
#define AIG_NO_MAIN
#include "../aig_worker.c"

static int failures;
#define EXPECT(cond, ...)                                                                                    \
    do {                                                                                                     \
        if (!(cond)) {                                                                                       \
            failures++;                                                                                      \
            fprintf(stderr, "FAIL %s:%d: ", __FILE__, __LINE__);                                             \
            fprintf(stderr, __VA_ARGS__);                                                                    \
            fputc('\n', stderr);                                                                             \
        }                                                                                                    \
    } while (0)

static int same(det_box_t a, det_box_t b) {
    return a.cls == b.cls && a.score == b.score && a.x1 == b.x1 && a.y1 == b.y1 && a.x2 == b.x2 && a.y2 == b.y2;
}

/* The mixed-class fixture, through the stub detector (which adds the letterbox), gives exactly its
 * class-1 boxes, in order, back in frame pixels. */
static void mixed_fixture(const char *path) {
    setenv("AIG_STUB_BOXES", path, 1);
    detector_t *det = detector_open();
    EXPECT(det != NULL, "stub cannot read %s", path);
    if (!det)
        return;
    const det_box_t *raw;
    EXPECT(detector_infer(det, rgb) == 0, "infer");
    int n = detector_boxes(det, &raw);
    EXPECT(n == 4, "fixture has 4 boxes, stub gave %d", n);
    int others = 0;
    for (int i = 0; i < n; i++)
        others += raw[i].cls != TOPST_PERSON_CLASS;
    EXPECT(others == 2, "fixture has 2 non-person boxes, got %d", others);

    det_box_t people[TOPST_MAX_AIG_BOXES];
    int kept = keep_people(raw, n, people);
    const det_box_t want[] = {
        {1, 0.875f, 100.0f, 120.0f, 180.0f, 300.0f},
        {1, 0.625f, 400.5f, 60.0f, 452.0f, 210.5f},
    };
    EXPECT(kept == 2, "kept %d boxes, want 2", kept);
    for (int i = 0; i < kept && i < 2; i++)
        EXPECT(same(people[i], want[i]), "box %d: [%d,%g,%g,%g,%g,%g]", i, people[i].cls, people[i].score,
               people[i].x1, people[i].y1, people[i].x2, people[i].y2);
    detector_close(det);
}

/* More people than TOPST_MAX_AIG_BOXES: the first TOPST_MAX_AIG_BOXES in the detector's order, people only;
 * class 0 (a zero-based person) is not a person. */
static void caps_at_max(void) {
    enum { N = 4 * TOPST_MAX_AIG_BOXES };
    static det_box_t raw[N];
    for (int i = 0; i < N; i++)
        raw[i] = (det_box_t){.cls = i % 2 ? (i % 4 == 1 ? 0 : 62) : TOPST_PERSON_CLASS,
                             .score = (float)i,
                             .x1 = 1,
                             .y1 = DETECTOR_LETTERBOX + 2,
                             .x2 = 3,
                             .y2 = DETECTOR_LETTERBOX + 4};
    det_box_t people[TOPST_MAX_AIG_BOXES];
    int kept = keep_people(raw, N, people);
    EXPECT(kept == TOPST_MAX_AIG_BOXES, "kept %d, want %d", kept, TOPST_MAX_AIG_BOXES);
    for (int i = 0; i < kept; i++) {
        EXPECT(people[i].cls == TOPST_PERSON_CLASS, "box %d has class %d", i, people[i].cls);
        EXPECT(people[i].score == (float)(2 * i), "box %d is detection %g, want %d", i, people[i].score, 2 * i);
        EXPECT(people[i].y1 == 2 && people[i].y2 == 4, "box %d not in frame pixels", i);
    }
}

static void no_people(void) {
    det_box_t raw[] = {{0, 0.9f, 1, 81, 2, 82}, {3, 0.8f, 1, 81, 2, 82}, {62, 0.7f, 1, 81, 2, 82}};
    det_box_t people[TOPST_MAX_AIG_BOXES];
    EXPECT(keep_people(raw, 3, people) == 0, "kept a non-person");
    EXPECT(keep_people(raw, 0, people) == 0, "kept from nothing");
}

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: %s aig_boxes_mixed.json\n", argv[0]);
        return 2;
    }
    mixed_fixture(argv[1]);
    caps_at_max();
    no_people();
    printf("test_filter: %s\n", failures ? "FAILED" : "ok");
    return failures != 0;
}
