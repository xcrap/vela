// Standalone ARM64 sanitizer check. Include the same code as the runtime.
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "../src/runtime/varint.c"

static uint64_t random_word(void) {
    static uint64_t seed = 22223;
    seed ^= seed >> 12;
    seed ^= seed << 25;
    seed ^= seed >> 27;
    return seed * UINT64_C(2685821657736338717);
}

// Decode with a wider accumulator so overflow is tested independently
// of the runtime's tenth-byte guard and packed decoding.
static vx_varint decode(const uint8_t *bytes, size_t n, size_t at, size_t stop) {
    if (stop > n || at >= stop) return (vx_varint){0, 0};
    __uint128_t value = 0;
    for (unsigned i = 0; i < 10 && i < stop - at; ++i) {
        unsigned byte = bytes[at + i];
        value += (__uint128_t)(byte % 128) << (7 * i);
        if (byte < 128 && value <= UINT64_MAX)
            return (vx_varint){(uint64_t)value, at + i + 1};
    }
    return (vx_varint){0, 0};
}

static size_t encode(uint8_t *bytes, size_t n, size_t at, uint64_t value) {
    uint8_t tmp[10];
    size_t count = 0;
    do {
        tmp[count++] = value % 128 + (value >= 128 ? 128 : 0);
        value /= 128;
    } while (value);
    if (at > n || count > n - at) return 0;
    memcpy(bytes + at, tmp, count);
    return at + count;
}

static void check(size_t n, size_t at, size_t stop, size_t count, uint64_t value) {
    // Exact allocation sizes let ASan catch reads past the end, including
    // short tails where even a masked vector load would be invalid.
    uint8_t *data = malloc(n ? n : 1), *src = malloc(n ? n : 1), *ref = malloc(n ? n : 1);
    assert(data && src && ref);
    for (size_t j = 0; j < n; ++j) {
        data[j] = ref[j] = random_word();
        src[j] = random_word();
    }
    vx_varint actual = vx_varint_read(data, n, at, stop);
    vx_varint expected = decode(ref, n, at, stop);
    assert(actual.value == expected.value && actual.end == expected.end);

    size_t end = vx_varint_write(data, n, at, value);
    assert(end == encode(ref, n, at, value));
    assert(!memcmp(data, ref, n));
    if (end) {
        actual = vx_varint_read(data, n, at, n);
        assert(actual.end == end && actual.value == value);
    }

    // Wide sums avoid reproducing the runtime's subtraction checks.
    int valid = (__uint128_t)at + count <= n && (__uint128_t)stop + count <= n;
    assert(vx_byte_copy(data, n, at, src, n, stop, count) == (uint64_t)valid);
    if (valid) memcpy(ref + at, src + stop, count);
    assert(!memcmp(data, ref, n));
    free(data);
    free(src);
    free(ref);
}

int main(void) {
    // Span every encoded width at exact capacity and on both sides of it.
    for (unsigned bit = 0; bit < 64; bit += 7) {
        uint64_t high = UINT64_C(1) << bit;
        for (size_t n = 1; n <= 24; ++n) {
            check(n, 1, n, 0, high - 1);
            check(n, 1, n, 0, high);
        }
    }
    check(24, 3, 5, 16, UINT64_MAX);
    for (unsigned i = 0; i < 400000; ++i) {
        size_t n = random_word() % 70;
        size_t at = i % 99 ? random_word() % 80 : SIZE_MAX;
        size_t stop = i % 111 ? random_word() % 80 : SIZE_MAX;
        size_t count = i % 112 ? random_word() % 31 : SIZE_MAX;
        check(n, at, stop, count, random_word() >> (i % 64));
    }
    puts("Varints and byte copies passed 400,481 differential cases");
}
