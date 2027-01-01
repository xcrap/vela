// An independent calculation of the particle simulations for particles_test.py.
// It shares no code with the Vela example or the benchmark ports. Every f32
// operation runs in double and is rounded once. That gives the correctly rounded
// f32 result for + - * / and sqrt, whatever the C compiler does with a product
// that feeds a sum.
//
//     oracle WORK COUNT STEPS OUT [WIND CROSS FADE]
//
// FADE multiplies the sideways speeds at the start, as a long time in still air
// would.
//
// OUT receives the complete state after every step, little endian. Standard
// output reports the FNV checksum of the last state, which is the start if there
// are no steps, how many intermediate or stored values were subnormal and the
// smallest nonzero magnitude.
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint64_t tiny;
static double least = INFINITY;

static float note(double exact) {
    float r = (float)exact;
    double size = fabs((double)r);
    if (size != 0 && size < least) least = size;
    // A result that rounds to zero from a nonzero value is lost in the same way.
    if (size < 0x1p-126 && exact != 0) tiny++;
    return r;
}
static float add(float a, float b) { return note((double)a + (double)b); }
static float sub(float a, float b) { return note((double)a - (double)b); }
static float mul(float a, float b) { return note((double)a * (double)b); }
static float quo(float a, float b) { return note((double)a / (double)b); }
static float root(float a) { return note(sqrt((double)a)); }

// The top 24 bits of the splitmix64 output number 8 * index + lane.
static uint32_t noise(uint64_t index, uint64_t lane) {
    uint64_t z = 0x9e3779b97f4a7c15u * (8 * index + lane + 1);
    z ^= z >> 30;
    z *= 0xbf58476d1ce4e5b9u;
    z ^= z >> 27;
    z *= 0x94d049bb133111ebu;
    z ^= z >> 31;
    return (uint32_t)(z >> 40);
}

struct body { float at[3], speed[3], pull[3], mass; };
struct disc { int64_t at[2], speed[2]; };

static void gust(struct body *b, const float wind[3]) {
    const float drag = 0.1f, gravity = 9.8125f, side = 16, dt = 0.015625f;
    float rel[3], square = 0;
    for (int k = 0; k < 3; k++) {
        // The vertical air speed is zero, and 0 - v would lose the sign of -0.
        rel[k] = k == 1 ? -b->speed[1] : sub(wind[k], b->speed[k]);
        float part = mul(rel[k], rel[k]);
        square = k ? add(square, part) : part;
    }
    float pull = mul(drag, root(square));
    for (int k = 0; k < 3; k++) {
        float push = mul(rel[k], pull);
        float v = add(b->speed[k], mul(k == 1 ? sub(push, gravity) : push, dt));
        float p = add(b->at[k], mul(v, dt));
        if (p < 0) {
            p = -p;
            v = mul(v, -0.5f);
        } else if (p > side) {
            p = sub(side, sub(p, side));
            v = mul(v, -0.5f);
        }
        b->at[k] = p;
        b->speed[k] = v;
    }
}

static void gravitate(struct body *all, uint64_t count) {
    for (struct body *b = all; b < all + count; b++) {
        memset(b->pull, 0, sizeof b->pull);
        for (const struct body *c = all; c < all + count; c++) {
            float gap[3], square = 0;
            for (int k = 0; k < 3; k++) {
                gap[k] = sub(c->at[k], b->at[k]);
                float part = mul(gap[k], gap[k]);
                square = k ? add(square, part) : part;
            }
            square = add(square, 0x1p-10f);
            float pull = quo(c->mass, mul(square, root(square)));
            for (int k = 0; k < 3; k++) b->pull[k] = add(b->pull[k], mul(gap[k], pull));
        }
    }
    for (struct body *b = all; b < all + count; b++)
        for (int k = 0; k < 3; k++) {
            b->speed[k] = add(b->speed[k], mul(b->pull[k], 0x1p-7f));
            b->at[k] = add(b->at[k], mul(b->speed[k], 0x1p-7f));
        }
}

// Plain signed numbers. Shifting right rounds towards minus infinity here and
// in the stored form of the speeds, because 2^20 is a multiple of 64.
static void roll(struct disc *d) {
    const int64_t side = 1 << 24, wind = 65536, gravity = 512, rest = 1 << 20;
    for (int k = 0; k < 2; k++) {
        int64_t moved = (d->speed[k] + rest) * 63 + rest + (k ? 0 : wind);
        int64_t v = moved / 64 - rest - (k ? gravity : 0), p = d->at[k] + v;
        if (p < 0) {
            p = -1 - p;
            v = -v;
        } else if (p >= side) {
            p = 2 * side - 1 - p;
            v = -v;
        }
        d->at[k] = p;
        d->speed[k] = v;
    }
}

static FILE *out;
static uint64_t hash;
static void word(uint32_t w) {
    if (out) fwrite(&w, 4, 1, out);
    hash = (hash ^ w) * 0x100000001b3u;
}
static void real(float x) {
    uint32_t w;
    memcpy(&w, &x, 4);
    word(w);
}

int main(int argc, char **argv) {
    if (argc != 5 && argc != 8) return 2;
    uint64_t count = strtoull(argv[2], 0, 10), steps = strtoull(argv[3], 0, 10);
    int bodies = !strcmp(argv[1], "bodies"), tumble = !strcmp(argv[1], "tumble");
    if (!bodies && !tumble && strcmp(argv[1], "drift")) return 2;
    float wind[3] = {argc == 8 ? strtof(argv[5], 0) : 3, 0, argc == 8 ? strtof(argv[6], 0) : 1.25f};
    float fade = argc == 8 ? strtof(argv[7], 0) : 1;
    struct body *b = calloc(count + 1, sizeof *b);
    struct disc *d = calloc(count + 1, sizeof *d);
    out = fopen(argv[4], "wb");
    if (!b || !d || !out) return 2;
    for (uint64_t i = 0; i < count; i++) {
        for (int k = 0; k < 3; k++) {
            double r = noise(i, k), s = noise(i, k + 3);
            b[i].at[k] = (float)(bodies ? (r - 0x1p23) * (k == 2 ? 0x1p-26 : 0x1p-23) : r * 0x1p-20);
            if (!bodies) b[i].speed[k] = (float)((s - 0x1p23) * 0x1p-21);
            if (!bodies && k != 1) b[i].speed[k] = mul(b[i].speed[k], fade);
        }
        if (bodies) {
            b[i].speed[0] = -mul(b[i].at[1], 0.75f);
            b[i].speed[1] = mul(b[i].at[0], 0.75f);
            b[i].mass = quo(add(mul((float)noise(i, 3), 0x1p-23f), 0.5f), mul((float)count, 1.5f));
        }
        for (int k = 0; k < 2; k++) {
            d[i].at[k] = noise(i, k);
            d[i].speed[k] = (int64_t)(noise(i, k + 2) >> 4) - 524288;
        }
    }
    if (!steps && fclose(out)) return 2;
    if (!steps) out = 0;
    for (uint64_t s = 0; s < (steps ? steps : 1); s++) {
        hash = 0xcbf29ce484222325u;
        if (bodies && steps) gravitate(b, count);
        for (uint64_t i = 0; i < count && !bodies && steps; i++) {
            if (tumble) roll(d + i); else gust(b + i, wind);
        }
        for (int lane = 0; lane < (tumble ? 4 : 6); lane++)
            for (uint64_t i = 0; i < count; i++) {
                if (tumble) word((uint32_t)(lane < 2 ? d[i].at[lane] : d[i].speed[lane - 2] + (1 << 20)));
                else real(lane < 3 ? b[i].at[lane] : b[i].speed[lane - 3]);
            }
    }
    if (out && fclose(out)) return 2;
    printf("%llu %llu %.3g\n", (unsigned long long)hash, (unsigned long long)tiny, least);
}
