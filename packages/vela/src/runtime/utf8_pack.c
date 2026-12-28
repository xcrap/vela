// Treat a block as rows of 16 bytes. A column can be dropped only when
// every byte in it and in the preceding column is ASCII. Keep column zero
// unconditionally. This preserves every non-ASCII byte and the first ASCII
// byte after it, so a missing continuation cannot be hidden by compaction.
enum { VX_UTF8_BATCH = 1024 };

static inline uint8x16_t vx_utf8_keep(uint8x16_t columns) {
    return vorrq_u8(columns, vextq_u8(vdupq_n_u8(255), columns, 15));
}

// Return 0 for ordinary validation, 1 for valid and -1 for invalid.
static inline int vx_utf8_packed(const uint8_t *p, uint8x16_t prev, int reject_nul) {
    uint8x16_t columns = vx_utf8_any(p);
    if (vaddvq_u8(vshrq_n_u8(vx_utf8_keep(columns), 7)) > 8) return 0;
    // The caller has already checked the first 64 bytes for NUL. Check
    // every remaining byte before discarding any of the ASCII columns.
    uint8x16_t minimum = vdupq_n_u8(255);
    for (size_t j = 64; j < VX_UTF8_BATCH; j += 64) {
        columns = vorrq_u8(columns, vx_utf8_any(p + j));
        if (reject_nul) {
            uint8x16_t x = vminq_u8(vld1q_u8(p + j), vld1q_u8(p + j + 16));
            uint8x16_t y = vminq_u8(vld1q_u8(p + j + 32), vld1q_u8(p + j + 48));
            minimum = vminq_u8(minimum, vminq_u8(x, y));
        }
    }
    if (reject_nul && !vminvq_u8(minimum)) return -1;
    uint8x16_t keep = vx_utf8_keep(columns);
    if (vaddvq_u8(vshrq_n_u8(keep, 7)) > 8) return 0;

    // At least eight columns are redundant. Discard exactly eight and
    // gather the survivors from two adjacent rows in original order.
    uint8_t flags[16], idx[16];
    vst1q_u8(flags, keep);
    size_t count = 0, drop = 8;
    for (uint8_t i = 0; i < 16; ++i) {
        if (flags[i] < 128 && drop) {
            --drop;
            continue;
        }
        idx[count] = i;
        idx[count + 8] = i + 16;
        ++count;
    }
    uint8x16_t indices = vld1q_u8(idx);
    uint8x16_t err = vdupq_n_u8(0);
#ifdef __clang__
#pragma clang loop unroll_count(4)
#endif
    for (size_t i = 0; i < VX_UTF8_BATCH; i += 32) {
        uint8x16_t c = vqtbl2q_u8(vld1q_u8_x2(p + i), indices);
        err = vorrq_u8(err, vx_utf8_chunk(prev, c));
        prev = c;
    }
    return vmaxvq_u8(err) ? -1 : 1;
}
