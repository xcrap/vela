// Each lane collects at most 16 set bits per block. Reduce before 4096
// blocks so every 16-bit intermediate is exact. Unaligned loads are valid.
#define VX_COUNT_WORDS(name, op)                                                 \
uint64_t vx_bits_##name(const uint8_t *a, const uint8_t *b, size_t n, uint64_t sum) { \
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
    }                                                                            \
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
