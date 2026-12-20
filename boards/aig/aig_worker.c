/* OWNER: P3
 * The AI-G worker (design doc: Boards › Exchange, Boards › Launch), ported from topst-mini
 * grid-navigation/topst/phase1_worker.c. Usage: aig_worker PI160_ADDRESS PORT.
 *
 * It connects back to Pi160 and, for each request {seq u32 BE, length u32 BE, JPEG}, writes one line:
 *   {"seq","crc","prep","npu","post","work","boxes":[[cls,score,x1,y1,x2,y2],...]}
 * with people (TOPST_PERSON_CLASS) only, at most TOPST_MAX_AIG_BOXES, in frame pixels.
 *
 * A JPEG libjpeg cannot decode cleanly to 640x480 gets {"seq","crc","error":"BAD_JPEG"}: no boxes key,
 * so parse_aig holds the frame (Reject SCHEMA) and AI-G is free for the next one. A broken stream
 * (short header, length 0 or over TOPST_MAX_JPEG, short JPEG) cannot be resynced: the worker exits 1.
 * EOF between requests exits 0.
 */
#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#include <jpeglib.h>
#include <zlib.h>

#include "detector.h"
#include "topst_protocol.h"

static unsigned char jpeg[TOPST_MAX_JPEG];
static unsigned char rgb[DETECTOR_INPUT_BYTES];

/* Static, so nothing libjpeg changes is lost across its longjmp. */
static struct jpeg_decompress_struct image;
static struct {
    struct jpeg_error_mgr mgr;
    jmp_buf jump;
} jpeg_error;

static void on_jpeg_error(j_common_ptr info) {
    (*info->err->output_message)(info);
    longjmp(jpeg_error.jump, 1);
}

/* Decodes jpeg[0, size) into the frame rows of rgb. 0 on success; -1 for an error, a warning (such as a
 * premature end) or a size other than the frame's. */
static int decode(unsigned size) {
    image.err = jpeg_std_error(&jpeg_error.mgr);
    jpeg_error.mgr.error_exit = on_jpeg_error;
    jpeg_create_decompress(&image);
    if (setjmp(jpeg_error.jump)) {
        jpeg_destroy_decompress(&image);
        return -1;
    }
    jpeg_mem_src(&image, jpeg, size);
    if (jpeg_read_header(&image, TRUE) != JPEG_HEADER_OK || image.image_width != TOPST_FRAME_WIDTH ||
        image.image_height != TOPST_FRAME_HEIGHT) {
        fprintf(stderr, "aig_worker: JPEG is not %dx%d\n", TOPST_FRAME_WIDTH, TOPST_FRAME_HEIGHT);
        jpeg_destroy_decompress(&image);
        return -1;
    }
    image.out_color_space = JCS_RGB;
    jpeg_start_decompress(&image);
    while (image.output_scanline < TOPST_FRAME_HEIGHT) {
        unsigned char *row = rgb + (DETECTOR_LETTERBOX + image.output_scanline) * DETECTOR_SIDE * 3;
        if (jpeg_read_scanlines(&image, &row, 1) != 1) {
            jpeg_destroy_decompress(&image);
            return -1;
        }
    }
    jpeg_finish_decompress(&image);
    int clean = image.err->num_warnings == 0;
    jpeg_destroy_decompress(&image);
    return clean ? 0 : -1;
}

/* The people of one detection, in the detector's order, at most TOPST_MAX_AIG_BOXES, in frame pixels. */
static int keep_people(const det_box_t *raw, int n, det_box_t people[TOPST_MAX_AIG_BOXES]) {
    int kept = 0;
    for (int i = 0; i < n && kept < TOPST_MAX_AIG_BOXES; i++) {
        if (raw[i].cls != TOPST_PERSON_CLASS)
            continue;
        people[kept] = raw[i];
        people[kept].y1 -= DETECTOR_LETTERBOX;
        people[kept].y2 -= DETECTOR_LETTERBOX;
        kept++;
    }
    return kept;
}

static int read_exact(FILE *rx, void *buf, size_t n) { return fread(buf, 1, n, rx) == n; }

/* Answers requests from rx on tx until EOF. Returns the process exit status. */
int aig_serve(FILE *rx, FILE *tx, detector_t *det) {
    static det_box_t people[TOPST_MAX_AIG_BOXES];
    memset(rgb, 114, sizeof(rgb));
    for (;;) {
        topst_header_t header;
        size_t got = fread(&header, 1, sizeof(header), rx);
        if (got == 0 && feof(rx))
            return 0;
        if (got != sizeof(header)) {
            fprintf(stderr, "aig_worker: short header (%zu bytes)\n", got);
            return 1;
        }
        unsigned seq = ntohl(header.seq_be), size = ntohl(header.length_be);
        if (size == 0 || size > TOPST_MAX_JPEG) {
            fprintf(stderr, "aig_worker: seq %u: length %u outside 1..%d\n", seq, size, TOPST_MAX_JPEG);
            return 1;
        }
        if (!read_exact(rx, jpeg, size)) {
            fprintf(stderr, "aig_worker: seq %u: short JPEG\n", seq);
            return 1;
        }
        unsigned long crc = crc32(0L, jpeg, size);

        double t0 = detector_clock_ms();
        if (decode(size) != 0) {
            fprintf(tx, "{\"seq\":%u,\"crc\":%lu,\"error\":\"BAD_JPEG\"}\n", seq, crc);
            if (fflush(tx) != 0)
                return 1;
            continue;
        }
        double t1 = detector_clock_ms();
        if (detector_infer(det, rgb) != 0) {
            fprintf(stderr, "aig_worker: seq %u: inference failed\n", seq);
            return 1;
        }
        double t2 = detector_clock_ms();
        const det_box_t *raw;
        int n = detector_boxes(det, &raw);
        if (n < 0) {
            fprintf(stderr, "aig_worker: seq %u: postprocess failed\n", seq);
            return 1;
        }
        int kept = keep_people(raw, n, people);
        double t3 = detector_clock_ms();

        fprintf(tx,
                "{\"seq\":%u,\"crc\":%lu,\"prep\":%.4f,\"npu\":%.4f,"
                "\"post\":%.4f,\"work\":%.4f,\"boxes\":[",
                seq, crc, t1 - t0, t2 - t1, t3 - t2, t3 - t0);
        for (int i = 0; i < kept; i++) {
            det_box_t b = people[i];
            fprintf(tx, "%s[%d,%.4f,%.1f,%.1f,%.1f,%.1f]", i ? "," : "", b.cls, b.score, b.x1, b.y1, b.x2, b.y2);
        }
        fputs("]}\n", tx);
        if (fflush(tx) != 0)
            return 1;
    }
}

#ifndef AIG_NO_MAIN
int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: %s PI160_ADDRESS PORT\n", argv[0]);
        return 2;
    }
    char *end;
    long port = strtol(argv[2], &end, 10);
    struct sockaddr_in pi = {.sin_family = AF_INET, .sin_port = htons((uint16_t)port)};
    if (*end || port < 1 || port > 65535 || inet_pton(AF_INET, argv[1], &pi.sin_addr) != 1) {
        fprintf(stderr, "aig_worker: bad address %s:%s\n", argv[1], argv[2]);
        return 2;
    }
    signal(SIGPIPE, SIG_IGN); /* a closed connection fails fflush instead of killing the process */

    detector_t *det = detector_open();
    if (!det)
        return 1;
    int fd = socket(AF_INET, SOCK_STREAM, 0), one = 1;
    if (fd < 0 || connect(fd, (struct sockaddr *)&pi, sizeof(pi)) != 0) {
        perror("aig_worker: connect");
        detector_close(det);
        return 1;
    }
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    FILE *rx = fdopen(dup(fd), "rb"), *tx = fdopen(fd, "w");
    int status = rx && tx ? aig_serve(rx, tx, det) : 1;
    if (rx)
        fclose(rx);
    if (tx)
        fclose(tx);
    detector_close(det);
    return status;
}
#endif
