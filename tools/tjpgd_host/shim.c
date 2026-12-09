// Host build of the exact TJpgDec that CircuitPython's jpegio uses, so tests
// can ask "would the device decode this file?" and look at the pixels it would
// produce. Mirrors shared-module/jpegio: same config, same 3500-byte workspace,
// RGB565_SWAPPED output (the bundled tjpgd.c byte-swaps), downscale 1/2^scale.

// tjpgd.h supplies its own fixed-width types on Windows, so it must come
// before any header that pulls in <stdint.h>.
#include "tjpgd.h"
#include <string.h>

#define WORKSPACE_SIZE 3500

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

typedef struct {
    const uint8_t *data;
    size_t len;
    size_t pos;
    uint16_t *out;
    int out_w, out_h;
} ctx_t;

static size_t input(JDEC *jd, uint8_t *dest, size_t len) {
    ctx_t *c = (ctx_t *)jd->device;
    size_t n = c->len - c->pos;
    if (n > len) {
        n = len;
    }
    if (dest) {
        memcpy(dest, c->data + c->pos, n);
    }
    c->pos += n;
    return n;
}

static int output(JDEC *jd, void *bitmap, JRECT *rect) {
    ctx_t *c = (ctx_t *)jd->device;
    const uint16_t *src = (const uint16_t *)bitmap;
    int w = rect->right - rect->left + 1;
    for (int y = rect->top; y <= rect->bottom; y++) {
        for (int x = rect->left; x <= rect->right; x++) {
            uint16_t px = src[(y - rect->top) * w + (x - rect->left)];
            if (x < c->out_w && y < c->out_h) {
                c->out[y * c->out_w + x] = px;
            }
        }
    }
    return 1;
}

// Returns the JRESULT (0 = OK). width/height receive the full image size.
// With out == NULL only jd_prepare runs (the check jpegio.open() makes).
EXPORT int tj_decode(const uint8_t *data, size_t len, int scale,
    uint16_t *out, int out_w, int out_h, int *width, int *height) {
    static uint8_t workspace[WORKSPACE_SIZE];
    JDEC jd;
    ctx_t c = {data, len, 0, out, out_w, out_h};
    JRESULT r = jd_prepare(&jd, input, workspace, sizeof(workspace), &c);
    if (r != JDR_OK) {
        return r;
    }
    *width = jd.width;
    *height = jd.height;
    if (!out) {
        return JDR_OK;
    }
    return jd_decomp(&jd, output, (uint8_t)scale);
}
