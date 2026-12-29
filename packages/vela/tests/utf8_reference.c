// Standalone differential check. See packages/vela/README.md.
// Test both NUL policies against a scalar decoder sharing no lookup tables.
#ifdef __linux__
#define _GNU_SOURCE
#else
#define _DARWIN_C_SOURCE 1
#endif
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/mman.h>
#include "../src/runtime/utf8.c"

static unsigned long long cases;
static int scalar(const uint8_t *p, size_t n, int reject_nul) {
    for (size_t i = 0; i < n;) {
        uint32_t cp = p[i++];
        if (cp < 128) {
            if (!cp && reject_nul)
                return 0;
            continue;
        }
        if (cp < 0xc2 || cp > 0xf4)
            return 0;
        unsigned rest = cp < 0xe0 ? 1 : cp < 0xf0 ? 2 : 3;
        uint32_t floor = rest == 1 ? 128 : rest == 2 ? 2048 : 65536;
        if (n - i < rest)
            return 0;
        cp &= 0x3f >> rest;
        while (rest--) {
            unsigned next = p[i++];
            if ((next & 0xc0) != 0x80)
                return 0;
            cp = (cp << 6) | (next & 63);
        }
        if (cp < floor || cp > 0x10ffff || (cp >= 0xd800 && cp <= 0xdfff))
            return 0;
    }
    return 1;
}
static void check(const uint8_t *p, size_t n) {
    for (int flag = 0; flag <= 1; flag++) {
        int want = scalar(p, n, flag);
        int got = vx_validate_utf8(p, n, flag);
        ++cases;
        if (want != got) {
            fprintf(stderr, "mismatch at #%llu n=%zu reject_nul=%d got=%d want=%d\n", cases, n,
                    flag, got, want);
            for (size_t j = 0; j < n; j++)
                if (n < 256 || p[j] != 'A')
                    fprintf(stderr, " %zu:%02x", j, p[j]);
            fputc('\n', stderr);
            exit(1);
        }
    }
}
static uint32_t random_word(void) {
    static uint32_t seed = 0x9b85cd7a;
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    return seed;
}
static void exhaustive(void) {
    check(NULL, 0);
    uint8_t p[4];
    for (unsigned len = 1; len <= 3; len++) {
        for (uint32_t x = 0; x < (1u << (len * 8)); x++) {
            memcpy(p, &x, len);
            check(p, len);
        }
    }
    for (unsigned lead = 0xf0; lead <= 0xf4; lead++) {
        p[0] = lead;
        for (uint32_t x = 0; x < (1u << 18); x++) {
            p[1] = 128 + ((x >> 12) & 63);
            p[2] = 128 + ((x >> 6) & 63);
            p[3] = 128 + (x & 63);
            check(p, 4);
        }
    }
}
static void guarded(void) {
    static const uint8_t samples[][5] = {{1, 0},
                                         {1, 0x80},
                                         {1, 0xff},
                                         {2, 0xc0, 0x80},
                                         {2, 0xc2, 0x80},
                                         {2, 0xdf, 0xbf},
                                         {3, 0xe0, 0x9f, 0xbf},
                                         {3, 0xe0, 0xa0, 0x80},
                                         {3, 0xed, 0x9f, 0xbf},
                                         {3, 0xed, 0xa0, 0x80},
                                         {3, 0xef, 0xbf, 0xbf},
                                         {4, 0xf0, 0x8f, 0xbf, 0xbf},
                                         {4, 0xf0, 0x90, 0x80, 0x80},
                                         {4, 0xf4, 0x8f, 0xbf, 0xbf},
                                         {4, 0xf4, 0x90, 0x80, 0x80},
                                         {4, 0xf5, 0x80, 0x80, 0x80}};
    size_t page = sysconf(_SC_PAGESIZE), cap = page * 9;
    uint8_t *buf = mmap(NULL, cap + 2 * page, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (buf == MAP_FAILED || mprotect(buf + page, cap, PROT_READ | PROT_WRITE)) {
        perror("mmap");
        exit(2);
    }
    buf += page;
    const size_t edges[] = {0,   16,  32,  48,   64,   80,    96,    112,   128,
                            192, 256, 512, 1024, 4096, 16384, 65536, 131072};
    for (size_t b = 0; b < sizeof edges / sizeof *edges; b++) {
        for (int d = -4; d <= 4; d++) {
            size_t n = edges[b] + d;
            if (n > cap)
                continue;
            uint8_t *p = buf + cap - n;
            memset(p, 'A', n);
            check(p, n);
            for (size_t i = 0; i < sizeof samples / sizeof *samples; i++) {
                for (unsigned pos = 0; pos < 6 && pos < n; pos++) {
                    unsigned len = samples[i][0];
                    memcpy(p + n - pos - 1, samples[i] + 1, len < pos + 1 ? len : pos + 1);
                    check(p, n);
                    memset(p + n - pos - 1, 'A', pos + 1);
                }
            }
        }
        if (!b || edges[b] + 256 > cap)
            continue;
        size_t n = edges[b] + 256;
        memset(buf, 'A', n);
        for (size_t pos = edges[b] - 4; pos <= edges[b] + 4; pos++) {
            for (size_t i = 0; i < sizeof samples / sizeof *samples; i++) {
                memcpy(buf + pos, samples[i] + 1, samples[i][0]);
                check(buf, n);
                memset(buf + pos, 'A', 4);
            }
        }
    }
    munmap(buf - page, cap + 2 * page);
}
static void mixed(void) {
    static const uint8_t samples[][5] = {
        {1, 'V'}, {1, 127}, {2, 0xc3, 0x9f}, {3, 0xe2, 0x82, 0xac}, {4, 0xf0, 0x9f, 0x92, 0xa1}};
    uint8_t buf[16432];
    for (unsigned i = 0; i < 50000; i++) {
        uint8_t *p = buf + (random_word() & 15);
        size_t n = 1 + (random_word() & 16383);
        for (size_t j = 0; j < n;) {
            const uint8_t *s = samples[random_word() % 5];
            if (n - j < s[0]) {
                memset(p + j, 'A', n - j);
                break;
            }
            memcpy(p + j, s + 1, s[0]);
            j += s[0];
        }
        check(p, n);
        check(p, n - random_word() % 5 % n);
        p[random_word() % n] = random_word() & 255;
        check(p, n);
        p[random_word() % n] = 0;
        check(p, n);
    }
}
// Rotate the same multibyte run through every column, including
// splits over packed batches. Mutate both retained and discarded lanes.
static void packed_columns(void) {
    static const uint8_t seq[] = {0xf0, 0x9f, 0x92, 0xa1};
    static const uint8_t special[] = {0, 0x80, 0xc0, 0xc2, 0xe0, 0xed, 0xf0, 0xf4, 0xff};
    uint8_t buf[16 + 1024 * 3 + 64];
    for (size_t phase = 0; phase < 16; ++phase) {
        memset(buf, 'A', sizeof buf);
        for (size_t j = phase; j + sizeof seq <= sizeof buf; j += 16)
            memcpy(buf + j, seq, sizeof seq);
        check(buf, sizeof buf);
        for (size_t edge = 16; edge + 1024 <= sizeof buf; edge += 1024) {
            for (size_t pos = edge - 5; pos < edge + 40; ++pos) {
                uint8_t original = buf[pos];
                for (size_t k = 0; k < sizeof special; ++k) {
                    buf[pos] = special[k];
                    check(buf, sizeof buf);
                    check(buf, edge + 1024);
                }
                buf[pos] = original;
            }
        }
        for (size_t n = 1036; n <= 1044; ++n) check(buf, n);
    }
}
// Exercise transitions from a vector group into an all-ASCII group,
// especially pending two-, three- and four-byte sequences at the boundary.
// Rotate every starting alignment and every possible short tail.
static void wide_transitions(void) {
    const uint8_t samples[][5] = {
        {2, 0xc2, 0xa2}, {3, 0xe0, 0xa0, 0x80}, {3, 0xed, 0x9f, 0xbf},
        {4, 0xf0, 0x90, 0x80, 0x80}, {4, 0xf4, 0x8f, 0xbf, 0xbf}
    };
    uint8_t bytes[64 + 10 * 64];
    for (size_t w = 32; w <= 64; w *= 2) {
        size_t edge = 5 * w;
        for (size_t offset = 0; offset < w; ++offset) {
            uint8_t *p = bytes + offset;
            size_t n = 9 * w + offset;
            memset(p, 'A', n);
            check(p, n);
            for (size_t i = 0; i < sizeof samples / sizeof *samples; ++i) {
                size_t width = samples[i][0];
                for (size_t split = 1; split <= width; ++split) {
                    memcpy(p + edge - split, samples[i] + 1, split);
                    check(p, n);
                    check(p, edge);
                    memcpy(p + edge - split, samples[i] + 1, width);
                    check(p, n);
                    memset(p + edge - split, 'A', width);
                }
            }
            for (size_t i = offset; i < n; i += w) {
                p[i] = 0;
                check(p, n);
                p[i] = 'A';
            }
        }
    }
}

int main(void) {
    exhaustive();
    guarded();
    wide_transitions();
    packed_columns();
    mixed();
    printf("PASS %llu validation calls against scalar reference\n", cases);
}
