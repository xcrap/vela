// The output uses only bits 0..31 of each state. Unsigned arithmetic modulo
// 2^32 gives exactly those low bits. The final state is still a full u64.
uint64_t vx_byte_progression(uint8_t *dst, size_t n, uint64_t state,
                             uint64_t a, uint64_t b, uint64_t shift, uint64_t mask) {
    if (n >= 64) {
        uint32_t first[16];
        uint64_t scale = 1, bias = 0;
        for (size_t j = 0; j < 16; ++j) {
            scale *= a;
            bias = bias * a + b;
            first[j] = (uint32_t)(scale * state + bias);
        }
        // Each lane advances by sixteen applications of the same affine map.
        uint32x4_t x = vld1q_u32(first), y = vld1q_u32(first + 4);
        uint32x4_t z = vld1q_u32(first + 8), w = vld1q_u32(first + 12);
        uint32x4_t mul = vdupq_n_u32((uint32_t)scale), add = vdupq_n_u32((uint32_t)bias);
        int32x4_t shifts = vdupq_n_s32(-(int)shift);
        while (n >= 16) {
            uint16x8_t lo = vcombine_u16(vmovn_u32(vshlq_u32(x, shifts)), vmovn_u32(vshlq_u32(y, shifts)));
            uint16x8_t hi = vcombine_u16(vmovn_u32(vshlq_u32(z, shifts)), vmovn_u32(vshlq_u32(w, shifts)));
            uint8x16_t bytes = vcombine_u8(vmovn_u16(lo), vmovn_u16(hi));
            vst1q_u8(dst, vandq_u8(bytes, vdupq_n_u8((uint8_t)mask)));
            x = vmlaq_u32(add, x, mul);
            y = vmlaq_u32(add, y, mul);
            z = vmlaq_u32(add, z, mul);
            w = vmlaq_u32(add, w, mul);
            state = state * scale + bias;
            dst += 16;
            n -= 16;
        }
    }
    for (size_t i = 0; i < n; ++i) {
        state = state * a + b;
        dst[i] = (uint8_t)((state >> shift) & mask);
    }
    return state;
}
