#include "image.h"

#include <stdio.h>
#include <stdlib.h>

#ifdef HAVE_TURBOJPEG
#include <turbojpeg.h>
#endif

static int skip_ws_comments(FILE *f)
{
    int ch;
    for (;;) {
        ch = fgetc(f);
        if (ch == '#') {
            while (ch != '\n' && ch != EOF) ch = fgetc(f);
        } else if (ch != ' ' && ch != '\t' && ch != '\n' && ch != '\r') {
            break;
        }
    }
    if (ch == EOF) return -1;
    ungetc(ch, f);
    return 0;
}

uint8_t *image_load_ppm(const char *path, int *w, int *h)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    char magic[3] = {0};
    int maxval = 0;
    uint8_t *buf = NULL;
    if (fread(magic, 1, 2, f) != 2 || magic[0] != 'P' || magic[1] != '6') goto out;
    if (skip_ws_comments(f) || fscanf(f, "%d", w) != 1) goto out;
    if (skip_ws_comments(f) || fscanf(f, "%d", h) != 1) goto out;
    if (skip_ws_comments(f) || fscanf(f, "%d", &maxval) != 1 || maxval != 255) goto out;
    fgetc(f); /* 헤더 끝 공백 한 글자 */
    if (*w <= 0 || *h <= 0 || *w > 8192 || *h > 8192) goto out;
    size_t n = (size_t)*w * (size_t)*h * 3;
    buf = malloc(n);
    if (buf && fread(buf, 1, n, f) != n) { free(buf); buf = NULL; }
out:
    fclose(f);
    return buf;
}

int image_save_ppm(const char *path, const uint8_t *rgb, int w, int h)
{
    FILE *f = fopen(path, "wb");
    if (!f) return -1;
    fprintf(f, "P6\n%d %d\n255\n", w, h);
    size_t n = (size_t)w * h * 3;
    int ok = fwrite(rgb, 1, n, f) == n;
    fclose(f);
    return ok ? 0 : -1;
}

int image_save_frame(const char *dir, uint32_t seq, const uint8_t *rgb, int w, int h,
                     char *out_path, int out_len)
{
#ifdef HAVE_TURBOJPEG
    snprintf(out_path, (size_t)out_len, "%s/frame_%06u.jpg", dir, seq);
    tjhandle tj = tjInitCompress();
    if (!tj) return -1;
    unsigned char *jpg = NULL;
    unsigned long jpg_size = 0;
    int r = tjCompress2(tj, rgb, w, 0, h, TJPF_RGB, &jpg, &jpg_size, TJSAMP_420, 92, TJFLAG_FASTDCT);
    if (r == 0) {
        FILE *f = fopen(out_path, "wb");
        if (!f || fwrite(jpg, 1, jpg_size, f) != jpg_size) r = -1;
        if (f) fclose(f);
    }
    tjFree(jpg);
    tjDestroy(tj);
    return r == 0 ? 0 : -1;
#else
    snprintf(out_path, (size_t)out_len, "%s/frame_%06u.ppm", dir, seq);
    return image_save_ppm(out_path, rgb, w, h);
#endif
}
