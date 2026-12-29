// Compare the native and baseline bitset helpers to independent byte counts.
// Either operand can end at a guard page, alias the other or be unaligned.
#define _GNU_SOURCE
#include "../src/vela.h"
#include <assert.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "../src/runtime/simd.h"
#include "../src/runtime/bitsets.c"

static void check(const uint8_t *a, const uint8_t *b, size_t n) {
    uint64_t seed = UINT64_MAX - n, both = seed, either = seed, different = seed;
    for (size_t i = 0; i < 8*n; ++i) {
        both += __builtin_popcount(a[i] & b[i]);
        either += __builtin_popcount(a[i] | b[i]);
        different += __builtin_popcount(a[i] ^ b[i]);
    }
    assert(vx_bits_and(a, b, n, seed) == both);
    assert(vx_bits_or(a, b, n, seed) == either);
    assert(vx_bits_xor(a, b, n, seed) == different);
}

int main(void) {
    size_t page = sysconf(_SC_PAGESIZE);
    size_t size = (8*65536/page + 2)*page;
    uint8_t *buf = mmap(NULL, size + page, PROT_READ|PROT_WRITE,
                        MAP_PRIVATE|MAP_ANONYMOUS, -1, 0);
    assert(buf != MAP_FAILED);
    uint8_t *end = buf + size;
    assert(!mprotect(end, page, PROT_NONE));
    for (size_t i = 0; i < size; ++i) buf[i] = (uint8_t)(i*127 + i/7);
    check(NULL, NULL, 0);
    for (size_t n = 0; n <= 65; ++n) {
        const uint8_t *p = end - 8*n;
        check(p, p, n);
        for (size_t k = 1; k <= 8; ++k) {
            check(p, p-k, n);
            check(p-k, p, n);
        }
    }
    // Exercise the last and first blocks around the 16-bit SIMD flush.
    for (size_t n = 32759; n <= 32761; ++n) check(buf+1, end-8*n, n);
    memset(buf, 255, size);
    check(buf+5, end-8*65536, 65536);
    assert(!munmap(buf, size + page));
}
