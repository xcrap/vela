#if defined(__linux__) && defined(__x86_64__)
#include "x86_bytes.h"
#endif

// The input and destination belong to distinct value types. Neither path
// reads a partial block or assumes alignment or accessible trailing padding.
const char *vx_hex_encode(const uint8_t *src, size_t n) {
    if (n > (PTRDIFF_MAX - 17) / 2) vx_oom();
    static const uint8_t alphabet[] = "0123456789abcdef";
    uint8_t *out = (uint8_t *)vx_alloc(n * 2);
    uint8x16_t table = vld1q_u8(alphabet);
    size_t i = 0;
#if defined(__linux__) && defined(__x86_64__) && defined(__AVX2__)
    i = vx_hex_encode_blocks(src, out, n, alphabet);
#endif
    for (; n - i >= 16; i += 16) {
        uint8x16_t bytes = vld1q_u8(src + i);
        uint8x16_t hi = vqtbl1q_u8(table, vshrq_n_u8(bytes, 4));
        uint8x16_t lo = vqtbl1q_u8(table, vandq_u8(bytes, vdupq_n_u8(15)));
        vst1q_u8(out + 2*i, vzip1q_u8(hi, lo));
        vst1q_u8(out + 2*i + 16, vzip2q_u8(hi, lo));
    }
    for (; i < n; ++i) {
        out[2*i] = alphabet[src[i] >> 4];
        out[2*i + 1] = alphabet[src[i] & 15];
    }
    return (const char *)out;
}

static inline uint8x16_t vx_nibbles(uint8x16_t c) {
    uint8x16_t digit = vsubq_u8(c, vdupq_n_u8('0'));
    uint8x16_t letter = vsubq_u8(vorrq_u8(c, vdupq_n_u8(32)), vdupq_n_u8('a'));
    // Invalid digits map to 0xff, outside the four-bit result range.
    uint8x16_t alpha = vorrq_u8(vcgtq_u8(letter, vdupq_n_u8(5)), vaddq_u8(letter, vdupq_n_u8(10)));
    return vbslq_u8(vcleq_u8(digit, vdupq_n_u8(9)), digit, alpha);
}

static inline unsigned vx_nibble(unsigned c) {
    if (c - '0' <= 9) return c - '0';
    unsigned a = (c | 32) - 'a';
    return a < 6 ? a + 10 : 255;
}

uint64_t vx_hex_decode(const char *text, uint8_t *out, size_t n) {
    const uint8_t *src = (const uint8_t *)text;
    if ((vx_len(text) & 1) || vx_len(text) / 2 != n) return 0;
    size_t i = 0;
    unsigned invalid = 0;
#if defined(__linux__) && defined(__x86_64__) && defined(__SSSE3__)
    // Preserve the original read/write order if a native caller puts
    // the destination inside a later part of the source.
    if (n >= sizeof(vx_byte_block) &&
        ((uintptr_t)out <= (uintptr_t)src || (uintptr_t)out - (uintptr_t)src >= 2*n)) {
        if (vx_hex_blocks(src, out, n)) invalid = 255;
        i = n - n % sizeof(vx_byte_block);
    }
#endif
    uint8x16_t check = vdupq_n_u8(0);
    for (; n - i >= 16; i += 16) {
        uint8x16x2_t pairs = vld2q_u8(src + 2*i);
        uint8x16_t hi = vx_nibbles(pairs.val[0]);
        uint8x16_t lo = vx_nibbles(pairs.val[1]);
        check = vorrq_u8(check, vorrq_u8(hi, lo));
        vst1q_u8(out + i, vorrq_u8(vshlq_n_u8(hi, 4), lo));
    }
    invalid |= vmaxvq_u8(check);
    for (; i < n; ++i) {
        unsigned hi = vx_nibble(src[2*i]), lo = vx_nibble(src[2*i + 1]);
        invalid |= hi | lo;
        out[i] = (uint8_t)((hi << 4) | lo);
    }
    if (invalid <= 15) return 1;
    // Do not expose a partially decoded value.
    memset(out, 0, n);
    return 0;
}
