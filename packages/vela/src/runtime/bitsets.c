#if defined(__linux__) && defined(__x86_64__) && defined(__AVX512VPOPCNTDQ__)
#include <immintrin.h>
// Count eight unaligned words directly. Keeping 64-bit lane sums avoids
// byte widening and periodic flushes. The final unsigned sum can wrap.
#define VX_COUNT_BLOCKS(op)                                                      \
    if (n >= 8) {                                                                \
        __m512i counts = _mm512_setzero_si512();                                 \
        do {                                                                     \
            __m512i x = _mm512_loadu_si512(a) op _mm512_loadu_si512(b);          \
            counts = _mm512_add_epi64(counts, _mm512_popcnt_epi64(x));           \
            a += 64; b += 64; n -= 8;                                            \
        } while (n >= 8);                                                        \
        uint64_t lanes[8];                                                       \
        memcpy(lanes, &counts, sizeof lanes);                                    \
        for (size_t j = 0; j < 8; ++j) sum += lanes[j];                          \
    }
#else
// Each lane collects at most 16 set bits per block. Reduce before 4096
// blocks so every 16-bit intermediate is exact. Unaligned loads are valid.
#define VX_COUNT_BLOCKS(op)                                                      \
    while (n >= 8) {                                                             \
        size_t blocks = n / 8 < 4095 ? n / 8 : 4095;                            \
        n -= blocks * 8;                                                         \
        uint16x8_t counts[4] = {0};                                              \
        do {                                                                     \
            for (size_t j = 0; j < 4; ++j) {                                     \
                uint8x16_t x = vld1q_u8(a + 16*j) op vld1q_u8(b + 16*j);         \
                counts[j] = vpadalq_u8(counts[j], vcntq_u8(x));                  \
            }                                                                    \
            a += 64; b += 64;                                                    \
        } while (--blocks);                                                      \
        for (size_t j = 0; j < 4; ++j) sum += vaddlvq_u16(counts[j]);           \
    }
#endif

#define VX_COUNT_WORDS(name, op)                                                 \
uint64_t vx_bits_##name(const uint8_t *a, const uint8_t *b, size_t n, uint64_t sum) { \
    VX_COUNT_BLOCKS(op)                                                          \
    for (size_t j = 0; j < n; ++j) {                                             \
        uint64_t x, y;                                                           \
        memcpy(&x, a + 8*j, 8);                                                  \
        memcpy(&y, b + 8*j, 8);                                                  \
        sum += __builtin_popcountll(x op y);                                     \
    }                                                                            \
    return sum;                                                                  \
}
VX_COUNT_WORDS(and, &)
VX_COUNT_WORDS(or, |)
VX_COUNT_WORDS(xor, ^)
#undef VX_COUNT_WORDS
#undef VX_COUNT_BLOCKS
