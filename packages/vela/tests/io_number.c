// Call the Apple kernel for scan.unsigned on ranges beside unmapped pages.
// The reference is an ordinary loop with 128-bit arithmetic.
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef struct { uint64_t value, ok; } span;
extern span kernel(const void *data, uint64_t start, uint64_t stop);

static span plain(const uint8_t *p, uint64_t n) {
    unsigned __int128 value = 0;
    if (!n) return (span){0, 0};
    for (uint64_t i = 0; i < n; i++) {
        if (p[i] < '0' || p[i] > '9') return (span){0, 0};
        value = value * 10 + (p[i] - '0');
        if (value >> 64) return (span){0, 0};
    }
    return (span){(uint64_t)value, 1};
}

static uint64_t calls;

static void same(const void *data, const uint8_t *base, uint64_t start, uint64_t stop) {
    span want = plain(base + start, stop - start), got = kernel(data, start, stop);
    calls++;
    if (want.value != got.value || want.ok != got.ok) {
        fprintf(stderr, "%.*s: %llu %llu\n", (int)(stop - start), base + start, got.value, got.ok);
        exit(1);
    }
}

// A read-only view is three words, and bit 63 of its address marks it.
static void viewed(const uint8_t *p, uint64_t n) {
    uint64_t words[3] = {n, (uint64_t)p, 0};
    const void *data = (const void *)((uint64_t)&words[1] | 1ull << 63);
    same(data, p, 0, n);
    if (n > 1) same(data, p, 1, n);
}

int main(void) {
    uint64_t page = (uint64_t)getpagesize();
    uint8_t *map = mmap(0, 3 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (map == MAP_FAILED || mprotect(map, page, PROT_NONE) || mprotect(map + 2 * page, page, PROT_NONE)) return 2;
    uint8_t *first = map + page, *end = map + 2 * page;
    uint64_t seed = 88172645463325252u;
    for (int turn = 0; turn < 20000; turn++) {
        for (uint64_t i = 0; i < 64; i++) {
            seed ^= seed << 13, seed ^= seed >> 7, seed ^= seed << 17;
            uint8_t c = (uint8_t)('0' + seed % 10);
            if (turn % 3 == 0 && seed >> 58 == 0) c = (uint8_t)(seed >> 40);
            if (turn % 4 == 1 && i % 32 < 12) c = '0';
            first[i] = c;
            end[-1 - (int64_t)i] = c;
        }
        for (uint64_t n = 1; n <= 34; n++) {
            viewed(first, n);
            viewed(end - n, n);
            // An array whose length word sits just before its bytes.
            uint64_t kept, pad = n % 7 + 1;
            uint8_t *data = end - n - pad;
            memcpy(&kept, data - 8, 8);
            uint64_t length = n + pad;
            memcpy(data - 8, &length, 8);
            same(data, data, pad, length);
            memcpy(data - 8, &kept, 8);
        }
    }
    puts(calls > 1000000 ? "ok" : "too few calls");
    return 0;
}
