// Differential and bounds checks for byte views, including unaligned slices.
// Keep the last valid byte adjacent to a guard page to expose tail overreads.
#define _GNU_SOURCE
#include "../src/vela.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "../src/runtime/simd.h"
#define vx_oom abort
#include "../src/runtime/equality.c"
#include "../src/runtime/search.c"

static size_t reference(const uint8_t *p, size_t n, size_t pos, const char *q, size_t k) {
    if (k > n) return n;
    for (; pos <= n - k; ++pos) {
        size_t i = 0;
        while (i < k && p[pos + i] == (uint8_t)q[i]) ++i;
        if (i == k) return pos;
    }
    return n;
}

static void check_search(uint8_t *p, size_t n) {
    struct { uint64_t refs, len; char data[40]; } needle = {0};
    for (size_t k = 0; k <= sizeof(needle.data); ++k) {
        needle.len = k;
        memset(p, 0x80, n);
        memset(needle.data, 0x80, k);
        // Reject many false candidates, then find an exact match at the end.
        if (k) needle.data[k / 2] = 0;
        assert(vx_scan_find(p, n, 0, needle.data) == reference(p, n, 0, needle.data, k));
        if (k <= n) memcpy(p + n - k, needle.data, k);
        size_t offsets[] = {0, 1, n / 3, n, n + 1, SIZE_MAX};
        for (size_t i = 0; i < sizeof(offsets) / sizeof(*offsets); ++i) {
            size_t pos = offsets[i];
            assert(vx_scan_find(p, n, pos, needle.data) == reference(p, n, pos, needle.data, k));
        }
        // Exercise distinct filter bytes and different lanes. A preceding
        // near-match differs only in the byte after the second probe.
        if (k >= 4 && n >= k) {
            for (size_t j = 0; j < k; ++j) needle.data[j] = (char)(0x91 + 31 * j);
            size_t hit = (n - k) / 2;
            if (hit >= k) {
                memcpy(p, needle.data, k);
                p[k - 1] ^= 1;
            }
            memcpy(p + hit, needle.data, k);
            assert(vx_scan_find(p, n, 0, needle.data) == reference(p, n, 0, needle.data, k));
        }
        // Many overlapping matches must return the lowest eligible offset.
        memset(p, 0xff, n);
        memset(needle.data, 0xff, k);
        assert(vx_scan_find(p, n, 1, needle.data) == reference(p, n, 1, needle.data, k));
    }
}

static void check_equal(uint8_t *a, uint8_t *b, size_t n) {
    memset(a, 0x81, n);
    memset(b, 0x81, n);
    assert(vx_scan_equal(a, n, b, n));
    assert(vx_scan_equal(a, n, a, n));
    assert(!vx_scan_equal(a, n, a, n + 1));
    if (n) assert(vx_scan_equal(a, n - 1, a + 1, n - 1));
    for (size_t i = 0; i < n; ++i) {
        b[i] ^= 0x80;
        assert(!vx_scan_equal(a, n, b, n));
        b[i] ^= 0x80;
    }
}

int main(void) {
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    uint8_t *base = mmap(NULL, 4 * page, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(base != MAP_FAILED);
    assert(!mprotect(base, page, PROT_READ | PROT_WRITE));
    assert(!mprotect(base + 2 * page, page, PROT_READ | PROT_WRITE));
    assert(vx_scan_equal(NULL, 0, base, 0));
    for (size_t n = 0; n <= 320; ++n) {
        uint8_t *a = base + page - n, *b = base + 3 * page - n;
        check_equal(a, b, n);
        check_search(a, n);
    }
    assert(!munmap(base, 4 * page));
    return 0;
}
