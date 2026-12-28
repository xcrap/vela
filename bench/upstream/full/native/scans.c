// Checked adapter for byte comparisons.
#include <arm_neon.h>
#include "../../../../packages/vela/src/vela.h"
#include <string.h>

uint64_t vx_ext_bytesEqual(const uint8_t *a, uint64_t n, const uint8_t *b, uint64_t m) {
    if (n != m) return 0;
    // Accumulate four independent streams of differences. Stop after
    // the first unequal block and never load beyond a shorter tail.
    while (n >= 256) {
        uint8x16_t diff[4] = {0};
        for (size_t j = 0; j < 256; j += 64) {
            for (size_t i = 0; i < 4; ++i) {
                uint8x16_t x = vld1q_u8(a + j + i * 16);
                uint8x16_t y = vld1q_u8(b + j + i * 16);
                diff[i] = vorrq_u8(diff[i], veorq_u8(x, y));
            }
        }
        uint8x16_t lo = vorrq_u8(diff[0], diff[1]);
        uint8x16_t hi = vorrq_u8(diff[2], diff[3]);
        if (vmaxvq_u8(vorrq_u8(lo, hi))) return 0;
        a += 256;
        b += 256;
        n -= 256;
    }
    return !n || !memcmp(a, b, n);
}
