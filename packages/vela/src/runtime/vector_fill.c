// Allocate the checked suffix first. Never form a pointer on an empty range.
void vx_vector_xor_range(vx_vector *v, size_t start, size_t stop, uint64_t scale, uint64_t seed) {
    if (start >= stop) return;
    size_t n = stop - start;
    uint64_t *dst = vx_vector_extend(v, 8, n);
    uint64_t term = start * scale;
    uint64x2_t seq = {term, term + scale};
    uint64x2_t step = vdupq_n_u64(scale * 2), key = vdupq_n_u64(seed);
    while (n >= 2) {
        vst1q_u64(dst, veorq_u64(seq, key));
        seq = vaddq_u64(seq, step);
        dst += 2;
        n -= 2;
    }
    if (n) *dst = seed ^ vgetq_lane_u64(seq, 0);
}

// A proven byte mask makes the top 56 bits of the induction variable
// irrelevant. The compiler also checks mask + bias <= 255.
void vx_vector_byte_range(vx_vector *v, size_t start, size_t stop, uint64_t seed,
                          uint64_t mask, uint64_t bias) {
    if (start >= stop) return;
    size_t n = stop - start;
    uint8_t *dst = vx_vector_extend(v, 1, n);
    const uint8x16_t offsets = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15};
    uint8x16_t seq = vaddq_u8(offsets, vdupq_n_u8(seed + start));
    for (; n >= 16; n -= 16, dst += 16) {
        vst1q_u8(dst, vaddq_u8(vandq_u8(seq, vdupq_n_u8(mask)), vdupq_n_u8(bias)));
        seq = vaddq_u8(seq, vdupq_n_u8(16));
    }
    for (size_t i = stop - n; i < stop; ++i) *dst++ = bias + ((seed + i) & mask);
}
