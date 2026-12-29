// Instrument just the allocations in the emitted ELF unit. Poison private
// storage to detect accidental reads, including a self-referential zip.
#include "../src/vela.h"
#include <assert.h>
#include <string.h>
#include "../src/runtime/simd.h"
#include "../src/runtime/bitsets.c"

typedef uint64_t word;
extern word scratch(word *, size_t, word *, size_t, size_t) __asm__("vx_user.scratch");
extern word alias(word *, size_t, size_t) __asm__("vx_user.alias");
extern word fixed(word *, size_t, word *, size_t) __asm__("vx_user.fixed");

static word storage[65];
static size_t bytes;
static int fail, reserved, cleared, released;

void *__wrap_malloc(size_t n) {
    assert(n == bytes && n <= sizeof storage);
    reserved++;
    if (fail) return NULL;
    memset(storage, 0xa5, n);
    return storage;
}

void *__wrap_calloc(size_t n, size_t size) {
    assert(n * size == bytes && bytes <= sizeof storage);
    cleared++;
    memset(storage, 0, bytes);
    return storage;
}

void __wrap_free(void *p) {
    assert(p == storage);
    released++;
}

word vx_sum_bits(const word *p, size_t n, word sum) {
    // All nonempty reductions must be fused on valid inputs.
    assert(p == storage && n == 0);
    return sum;
}

int main(int argc, char **argv) {
    word a[65], b[65];
    for (size_t i = 0; i < 65; ++i) {
        a[i] = 0xb30c9210493f25f1ULL * (i + 1);
        b[i] = 0x7f63eeab652c7701ULL * (i + 3);
    }
    if (argc > 1) {
        bytes = 24;
        fail = !strcmp(argv[1], "fail");
        if (!strcmp(argv[1], "large")) scratch(a, 0, b, 0, (word)1 << 60);
        if (!strcmp(argv[1], "left")) scratch(a, 1, b, 1, 3);
        scratch(a, 3, b, 2, 3);
        return 1;
    }
    word both = UINT64_MAX, ones = 5, either = 3;
    for (size_t i = 0; i < 7; ++i) either += __builtin_popcountll(a[i] | b[i]);
    bytes = 7 * 8;
    assert(fixed(a, 65, b, 65) == either);
    assert(reserved == 1 && cleared == 0 && released == 1);
    for (size_t n = 0; n <= 65; ++n) {
        bytes = (n ? n : 1) * 8;
        reserved = cleared = released = 0;
        assert(scratch(a, n, b, n, n) == both);
        assert(scratch(a, n, a, n, n) == ones - 6);
        assert(alias(a, n, n) == ones);
        assert(reserved == 2 && cleared == 1 && released == 3);
        if (n < 65) {
            both += __builtin_popcountll(a[n] & b[n]);
            ones += __builtin_popcountll(a[n]);
        }
    }
    return 0;
}
