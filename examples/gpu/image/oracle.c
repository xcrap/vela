// An independent calculation of every operation in pixels.vel. It works on
// unpacked channels and padded images in double precision, where all of these
// integers are exact, and shares no code or formula layout with the module.
//
//   oracle check FILE CASE...     compares what image_probe.vel stored
//   oracle pipeline WIDTH HEIGHT  prints the lines of main.vel
//   oracle stretch WIDTH HEIGHT   prints the lines of histogram.vel
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { double c[4]; } Color; // red, green, blue, alpha

static Color unpack(uint32_t p) {
    Color k;
    for (int n = 0; n < 4; n++) k.c[n] = (double)((p >> (8 * n)) % 256);
    return k;
}

static uint32_t pack(Color k) {
    uint32_t p = 0;
    for (int n = 3; n >= 0; n--) p = p * 256 + (uint32_t)k.c[n];
    return p;
}

static int ascending(const void *a, const void *b) { return *(const uint8_t *)a - *(const uint8_t *)b; }
static double nearest(double x) { return floor(x + 0.5); }
static double byte(double x) { return x < 0 ? 0 : x > 255 ? 255 : x; }
static double gray(Color k) { return nearest((77 * k.c[0] + 150 * k.c[1] + 29 * k.c[2]) / 256); }

static uint32_t premultiplied(uint32_t p) {
    Color k = unpack(p);
    for (int n = 0; n < 3; n++) k.c[n] = nearest(k.c[n] * k.c[3] / 255);
    return pack(k);
}

static uint32_t grayed(uint32_t p) {
    Color k = unpack(p);
    k.c[0] = k.c[1] = k.c[2] = gray(k);
    return pack(k);
}

static uint32_t adjusted(uint32_t p, double brightness, double contrast) {
    Color k = unpack(p);
    for (int n = 0; n < 3; n++) k.c[n] = byte(trunc((k.c[n] - 128) * contrast / 256) + 128 + brightness);
    return pack(k);
}

static uint32_t stacked(uint32_t top, uint32_t bottom) {
    Color t = unpack(top), b = unpack(bottom);
    double clear = 255 - t.c[3];
    for (int n = 0; n < 4; n++) t.c[n] = byte(t.c[n] + nearest(b.c[n] * clear / 255));
    return pack(t);
}

// The image with its edges repeated `pad` times on every side.
static Color *padded(const uint32_t *in, long w, long h, long pad) {
    Color *grid = malloc(sizeof(Color) * (size_t)((w + 2 * pad) * (h + 2 * pad) + 1));
    for (long y = -pad; y < h + pad; y++)
        for (long x = -pad; x < w + pad; x++) {
            long sy = y < 0 ? 0 : y > h - 1 ? h - 1 : y, sx = x < 0 ? 0 : x > w - 1 ? w - 1 : x;
            grid[(y + pad) * (w + 2 * pad) + x + pad] = unpack(in[sy * w + sx]);
        }
    return grid;
}

static void weights_for(int binomial, int radius, double *w) {
    int count = 2 * radius + 1;
    if (!binomial) {
        for (int k = 0; k < count; k++) w[k] = floor(65536.0 / count);
        w[radius] = 65536 - (count - 1) * floor(65536.0 / count);
        return;
    }
    // Repeated averaging of neighbors gives the binomial row.
    memset(w, 0, sizeof(double) * (size_t)count);
    w[0] = 65536;
    for (int step = 1; step < count; step++)
        for (int k = step; k >= 0; k--) w[k] = (w[k] + (k ? w[k - 1] : 0)) / 2;
}

static void blurred(const uint32_t *in, uint32_t *out, long w, long h, int down, int binomial, int radius) {
    if (!w || !h) return;
    double weight[257];
    weights_for(binomial, radius, weight);
    Color *grid = padded(in, w, h, radius);
    long wide = w + 2 * radius;
    for (long y = 0; y < h; y++)
        for (long x = 0; x < w; x++) {
            Color sum = {{0}};
            for (int d = -radius; d <= radius; d++) {
                Color k = grid[(y + radius + (down ? d : 0)) * wide + x + radius + (down ? 0 : d)];
                for (int n = 0; n < 4; n++) sum.c[n] += k.c[n] * weight[d + radius];
            }
            for (int n = 0; n < 4; n++) sum.c[n] = nearest(sum.c[n] / 65536);
            out[y * w + x] = pack(sum);
        }
    free(grid);
}

static void convolved(const uint32_t *in, uint32_t *out, long w, long h, const int32_t *weight,
                      double divisor, double offset) {
    if (!w || !h) return;
    Color *grid = padded(in, w, h, 2);
    for (long y = 0; y < h; y++)
        for (long x = 0; x < w; x++) {
            Color sum = {{0}};
            for (int k = 0; k < 25; k++)
                for (int n = 0; n < 3; n++)
                    sum.c[n] += weight[k] * grid[(y + k / 5) * (w + 4) + x + k % 5].c[n];
            for (int n = 0; n < 3; n++) sum.c[n] = byte(trunc(sum.c[n] / divisor) + offset);
            sum.c[3] = grid[(y + 2) * (w + 4) + x + 2].c[3];
            out[y * w + x] = pack(sum);
        }
    free(grid);
}

static void edges(const uint32_t *in, uint32_t *out, long w, long h) {
    static const int gx[3][3] = {{-1, 0, 1}, {-2, 0, 2}, {-1, 0, 1}};
    if (!w || !h) return;
    Color *grid = padded(in, w, h, 1);
    for (long y = 0; y < h; y++)
        for (long x = 0; x < w; x++) {
            double a = 0, b = 0;
            for (int j = 0; j < 3; j++)
                for (int i = 0; i < 3; i++) {
                    double v = grid[(y + j) * (w + 2) + x + i].c[0];
                    a += gx[j][i] * v;
                    b += gx[i][j] * v;
                }
            out[y * w + x] = (uint32_t)byte(fabs(a) + fabs(b));
        }
    free(grid);
}

// Binary32 arithmetic through doubles. Rounding a double sum, difference or
// product of two floats again to float gives the correctly rounded result.
static double f(double x) { return (double)(float)x; }

static void fractal(uint32_t *out, long w, long h, double cx, double cy, double scale, long limit) {
    double left = f(cx - f(f(w * 0.5) * scale)), top = f(cy - f(f(h * 0.5) * scale));
    for (long n = 0; n < w * h; n++) {
        double a = f(left + f(f((double)(n % w)) * scale)), b = f(top + f(f((double)(n / w)) * scale));
        double x = 0, y = 0;
        long steps = 0;
        for (; steps < limit; steps++) {
            double xx = f(x * x), yy = f(y * y);
            if (f(xx + yy) > 4) break;
            y = f(f(f(2 * x) * y) + b);
            x = f(f(xx - yy) + a);
        }
        Color k = {{0, 0, 0, 255}};
        if (steps != limit) {
            k.c[0] = (double)(steps * 9 % 256);
            k.c[1] = (double)((steps * 5 + 40) % 256);
            k.c[2] = (double)((steps * 3 + 90) % 256);
        }
        out[n] = pack(k);
    }
}

static void card(uint32_t *out, long w, long h, uint32_t seed) {
    for (long y = 0; y < h; y++)
        for (long x = 0; x < w; x++) {
            uint64_t m = 4294967296ull;
            uint64_t n = ((uint64_t)x * 73856093 % m) ^ ((uint64_t)y * 19349663 % m) ^ seed;
            n = (n ^ n / 32768) * 2246822519ull % m;
            n = (n ^ n / 8192) * 3266489917ull % m;
            n ^= n / 65536;
            Color k = {{floor(x * 240.0 / w), floor(y * 240.0 / h), (double)((x + y) % 128 + 64), 255}};
            if (hypot((double)(x % 64) - 32, (double)(y % 64) - 32) < sqrt(500)) {
                k.c[0] = 240 - k.c[0];
                k.c[2] = 20;
            }
            if ((x / 64 + y / 64) % 3 == 0) k.c[3] = (double)(n >> 24);
            k.c[0] += (double)(n % 16);
            k.c[1] += (double)(n / 16 % 16);
            k.c[2] += (double)(n / 256 % 16);
            out[y * w + x] = pack(k);
        }
}

// The levels of one color in ascending order. Counters and the used range are
// then a matter of positions in this list.
static uint8_t *sorted(const uint32_t *in, long n, int color) {
    uint8_t *level = malloc((size_t)n + 1);
    for (long i = 0; i < n; i++) level[i] = (uint8_t)unpack(in[i]).c[color];
    heapsort(level, (size_t)n, 1, ascending);
    return level;
}

static void counted(const uint32_t *in, long n, uint32_t *bins) {
    memset(bins, 0, 768 * sizeof *bins);
    for (int color = 0; color < 3; color++) {
        uint8_t *level = sorted(in, n, color);
        for (long from = 0, to; from < n; from = to) {
            for (to = from; to < n && level[to] == level[from]; to++) {}
            bins[color * 256 + level[from]] = (uint32_t)(to - from);
        }
        free(level);
    }
}

// Leaves out n / 200 pixels at either end.
static void used(const uint32_t *in, long n, int color, double *low, double *high) {
    uint8_t *level = sorted(in, n, color);
    *low = n ? level[n / 200] : 255;
    *high = n ? level[n - 1 - n / 200] : 255;
    free(level);
}

static void stretched(const uint32_t *in, uint32_t *out, long n) {
    double low[3], high[3];
    for (int color = 0; color < 3; color++) used(in, n, color, &low[color], &high[color]);
    for (long i = 0; i < n; i++) {
        Color k = unpack(in[i]);
        for (int c = 0; c < 3; c++)
            if (high[c] > low[c]) k.c[c] = byte(nearest((k.c[c] - low[c]) * 255 / (high[c] - low[c])));
        out[i] = pack(k);
    }
}

static void report(const char *name, const uint32_t *v, long n) {
    uint64_t h = 14695981039346656037ull;
    for (long i = 0; i < n; i++) h = (h ^ v[i]) * 1099511628211ull;
    printf("%s %llu\n", name, (unsigned long long)h);
}

static uint32_t *words(long n) { return calloc((size_t)n + 1, 4); }

static int pipeline(long w, long h) {
    long n = w * h;
    uint32_t *a = words(n), *solid = words(n), *p = words(n), *q = words(n);
    card(a, w, h, 7);
    report("card", a, n);
    for (long i = 0; i < n; i++) solid[i] = premultiplied(a[i]);
    report("premultiply", solid, n);
    for (long i = 0; i < n; i++) p[i] = adjusted(solid[i], 12, 320);
    report("adjust", p, n);
    blurred(p, q, w, h, 0, 1, 4);
    blurred(q, p, w, h, 1, 1, 4);
    report("gaussian", p, n);
    blurred(p, q, w, h, 0, 0, 3);
    blurred(q, p, w, h, 1, 0, 3);
    report("box", p, n);
    static const int32_t sharpen[25] = {-1, -1, -1, -1, -1, -1, 2, 2, 2, -1, -1, 2, 8,
                                        2, -1, -1, 2, 2, 2, -1, -1, -1, -1, -1, -1};
    convolved(solid, q, w, h, sharpen, 8, 0);
    report("sharpen", q, n);
    for (long i = 0; i < n; i++) p[i] = grayed(q[i]);
    report("grayscale", p, n);
    for (long i = 0; i < n; i++) p[i] = (uint32_t)gray(unpack(solid[i]));
    report("luma", p, n);
    edges(p, q, w, h);
    report("sobel", q, n);
    long span = w > h ? w : h;
    fractal(p, w, h, f(-0.6), 0, f(3.2 / (double)(span ? span : 1)), 200);
    report("mandelbrot", p, n);
    for (long i = 0; i < n; i++) q[i] = stacked(solid[i], p[i]);
    report("over", q, n);
    return 0;
}

static int stretch(long w, long h) {
    static const char *const name[3] = {"red", "green", "blue"};
    long n = w * h;
    uint32_t *pale = words(n), *vivid = words(n), bins[768];
    card(pale, w, h, 7);
    for (long i = 0; i < n; i++) pale[i] = adjusted(pale[i], 30, 96);
    for (int color = 0; color < 3; color++) {
        double low, high;
        used(pale, n, color, &low, &high);
        printf("%s uses levels %.0f to %.0f\n", name[color], low, high);
    }
    counted(pale, n, bins);
    report("histogram", bins, 768);
    stretched(pale, vivid, n);
    report("stretched", vivid, n);
    return 0;
}

static int check(const char *path, int cases, char **spec) {
    FILE *file = fopen(path, "rb");
    if (!file) return 2;
    long total = 0;
    for (int s = 0; s < cases; s++) {
        long v[9];
        char *at = spec[s];
        for (int n = 0; n < 9; n++) v[n] = strtol(at, &at, 10), at++;
        long op = v[0], w = v[1], h = v[2], n = w * h, bad = 0;
        long m = op == 11 ? 768 : n; // elements of the result
        uint32_t *in = words(n), *under = words(n), *got = words(m), *want = words(m);
        int32_t weight[25];
        if (op < 9 || op > 10) bad |= fread(in, 4, (size_t)n, file) != (size_t)n;
        if (op == 4) bad |= fread(under, 4, (size_t)n, file) != (size_t)n;
        if (op == 8) bad |= fread(weight, 4, 25, file) != 25;
        bad |= fread(got, 4, (size_t)m, file) != (size_t)m;
        if (bad) return fprintf(stderr, "short file at case %s\n", spec[s]), 1;
        for (long i = 0; i < n; i++) {
            if (op == 0) want[i] = premultiplied(in[i]);
            if (op == 1) want[i] = grayed(in[i]);
            if (op == 2) want[i] = (uint32_t)gray(unpack(in[i]));
            if (op == 3) want[i] = adjusted(in[i], (double)v[5], (double)v[6]);
            if (op == 4) want[i] = stacked(in[i], under[i]);
        }
        if (op == 5 || op == 6) blurred(in, want, w, h, op == 6, v[5] != 0, (int)v[6]);
        if (op == 7) edges(in, want, w, h);
        if (op == 8) convolved(in, want, w, h, weight, (double)v[7], (double)v[8]);
        if (op == 9) fractal(want, w, h, f(-0.6), f(0.1), f(3.0 / (double)(w + 1)), v[5]);
        if (op == 10) card(want, w, h, (uint32_t)v[4]);
        if (op == 11) counted(in, n, want);
        if (op == 12) stretched(in, want, n);
        for (long i = 0; i < m; i++)
            if (got[i] != want[i])
                return fprintf(stderr, "case %s element %ld: got %08x, expected %08x\n",
                               spec[s], i, got[i], want[i]), 1;
        total += m;
        free(in), free(under), free(got), free(want);
    }
    if (fgetc(file) != EOF) return fprintf(stderr, "trailing output\n"), 1;
    fclose(file);
    printf("%ld words\n", total);
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 4 && !strcmp(argv[1], "pipeline")) return pipeline(atol(argv[2]), atol(argv[3]));
    if (argc == 4 && !strcmp(argv[1], "stretch")) return stretch(atol(argv[2]), atol(argv[3]));
    if (argc >= 3 && !strcmp(argv[1], "check")) return check(argv[2], argc - 3, argv + 3);
    return 2;
}
