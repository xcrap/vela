// The compiler proves that all three ranges have at least n elements.
// Byte pointers and memcpy support unaligned native buffers. A destination
// that starts inside an input needs the original forward, word-at-a-time loop.
#define VX_WORD_LOOP(symbol, op)                                                 \
void vx_words_##symbol(uint8_t *out, const uint8_t *a, const uint8_t *b, size_t n) { \
    size_t i = 0;                                                                 \
    if (((uintptr_t)out - (uintptr_t)a >= 8*n || out == a) &&                    \
        ((uintptr_t)out - (uintptr_t)b >= 8*n || out == b)) {                    \
        for (; i + 8 <= n; i += 8) {                                              \
            uint64x2_t x[4], y[4];                                                \
            memcpy(x, a + 8*i, 64);                                               \
            memcpy(y, b + 8*i, 64);                                               \
            for (size_t j = 0; j < 4; ++j) x[j] = x[j] op y[j];                  \
            memcpy(out + 8*i, x, 64);                                             \
        }                                                                         \
    }                                                                             \
    for (; i < n; ++i) {                                                          \
        uint64_t x, y;                                                            \
        memcpy(&x, a + 8*i, 8);                                                   \
        memcpy(&y, b + 8*i, 8);                                                   \
        uint64_t result = x op y;                                                 \
        memcpy(out + 8*i, &result, 8);                                            \
    }                                                                             \
}
VX_WORD_LOOP(and, &)
VX_WORD_LOOP(or, |)
VX_WORD_LOOP(xor, ^)
VX_WORD_LOOP(add, +)
VX_WORD_LOOP(sub, -)
#undef VX_WORD_LOOP
