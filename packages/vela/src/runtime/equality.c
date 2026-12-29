#if defined(__linux__) && defined(__x86_64__)
// Let libc select the host's wide compare loop. A zero-length byte view
// can have a null pointer, so handle it before calling memcmp.
uint64_t vx_scan_equal(const uint8_t *a, uint64_t n, const uint8_t *b, uint64_t m) {
    return n == m && (!n || a == b || !memcmp(a, b, n));
}
#else
static inline int vx_different64(const uint8_t *a, const uint8_t *b) {
    uint8x16_t d0 = veorq_u8(vld1q_u8(a), vld1q_u8(b));
    uint8x16_t d1 = veorq_u8(vld1q_u8(a + 16), vld1q_u8(b + 16));
    uint8x16_t d2 = veorq_u8(vld1q_u8(a + 32), vld1q_u8(b + 32));
    uint8x16_t d3 = veorq_u8(vld1q_u8(a + 48), vld1q_u8(b + 48));
    return vmaxvq_u8(vorrq_u8(vorrq_u8(d0, d1), vorrq_u8(d2, d3)));
}

uint64_t vx_scan_equal(const uint8_t *a, uint64_t n, const uint8_t *b, uint64_t m) {
    if (n != m) return 0;
    if (a == b) return 1;
    // Reject a different prefix before bringing distant cache lines in.
    // On large inputs interleave three independent sequential reads.
    // Each span consists of complete 64-byte blocks. Less than one
    // further set of three blocks remains for the ordinary tail.
    if (n >= 65536) {
        if (vx_different64(a, b)) return 0;
        a += 64;
        b += 64;
        n -= 64;
        size_t span = (n / 3) & ~(size_t)63;
        for (size_t i = 0; i < span; i += 64) {
            for (size_t j = 0; j < 3; ++j) {
                size_t at = i + j * span;
                if (vx_different64(a + at, b + at)) return 0;
            }
        }
        a += 3 * span;
        b += 3 * span;
        n -= 3 * span;
    }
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
#endif
