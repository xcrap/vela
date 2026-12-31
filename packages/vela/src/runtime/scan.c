// Raw UTF-8 permits U+0000. Validate both endpoints before pointer arithmetic.
uint64_t vx_scan_utf8(const uint8_t *bytes, uint64_t len, uint64_t start, uint64_t stop) {
    if (start > stop || stop > len) return 0;
    return start == stop || vx_validate_utf8(bytes + start, stop - start, 0);
}

#ifndef VX_PORTABLE
// Count transitions from ASCII whitespace into non-whitespace. Treat the
// beginning of the string as a separator and carry state between blocks.
uint64_t vx_scan_words(const char *text) {
    const uint8_t *p = (const uint8_t *)text;
    size_t i = 0, n = vx_len(text);
    uint8x16_t previous = vdupq_n_u8(255);
    uint64_t count = 0;
    while (n - i >= 16) {
        size_t blocks = (n - i) / 16;
        if (blocks > 255) blocks = 255; // Each byte lane gains at most one per block.
        uint8x16_t totals = vdupq_n_u8(0);
        do {
            uint8x16_t c = vld1q_u8(p + i);
            uint8x16_t space = vorrq_u8(vceqq_u8(c, vdupq_n_u8(' ')),
                vcleq_u8(vsubq_u8(c, vdupq_n_u8(9)), vdupq_n_u8(4)));
            uint8x16_t starts = vbicq_u8(vextq_u8(previous, space, 15), space);
            totals = vsubq_u8(totals, starts);
            previous = space;
            i += 16;
        } while (--blocks);
        count += vaddlvq_u8(totals);
    }
    int separated = vgetq_lane_u8(previous, 15) != 0;
    for (; i < n; ++i) {
        int space = p[i] == ' ' || (p[i] >= 9 && p[i] <= 13);
        count += separated && !space;
        separated = space;
    }
    return count;
}

#endif

// Native ABI for scan.Integer. No borrowed pointers escape.
typedef struct { int64_t value; uint64_t end; } vx_integer;

// Eight little-endian ASCII digits, or fewer with zero padding on the left.
// Combine digits in pairs, then groups of four and finally a single integer.
static inline uint64_t vx_eight_digits(uint64_t bytes) {
    uint64_t d = bytes & UINT64_C(0x0f0f0f0f0f0f0f0f);
    d = (d * 10 + (d >> 8)) & UINT64_C(0x00ff00ff00ff00ff);
    d = (d * 100 + (d >> 16)) & UINT64_C(0x0000ffff0000ffff);
    return (uint32_t)d * 10000 + (d >> 32);
}

vx_integer vx_scan_integer(const char *text, uint64_t start) {
    const uint8_t *p = (const uint8_t *)text;
    const vx_integer empty = { 0, start };
    size_t n = vx_len(text);
    if (start >= n) return empty;
    int negative = p[start] == '-';
    // ASCII '+' and '-' are the two values at offsets zero and two.
    int sign = ((unsigned)(p[start] - '+') & ~2u) == 0;
    size_t i = start + sign;
    uint64_t value = 0;
    if (n - start >= 8) {
        uint64_t bytes;
        memcpy(&bytes, p + start, 8);
        // Check the leading byte separately so locating the next token
        // does not depend on first replacing a possible sign.
        if (!(sign | ((unsigned)(p[start] - '0') < 10))) return empty;
        // The low byte of each constant is zero. After it, subtracting
        // '0' and adding 127 - '9' keep the high bit clear for each digit.
        // Carries past the first non-digit do not affect its position.
        uint64_t stop = ((bytes - UINT64_C(0x3030303030303000)) |
                         (bytes + UINT64_C(0x4646464646464600))) &
                         UINT64_C(0x8080808080808000);
        bytes &= ~((uint64_t)sign * 255);
        if (stop) {
            unsigned digits = __builtin_ctzll(stop) / 8;
            if (digits <= (unsigned)sign) return empty;
            int64_t v = vx_eight_digits(bytes << (8 * (8 - digits)));
            return (vx_integer){ negative ? -v : v, start + digits };
        }
        value = vx_eight_digits(bytes);
        i = start + 8;
    } else if (i == n || p[i] < '0' || p[i] > '9') {
        return empty;
    }
    const uint64_t limit = (uint64_t)INT64_MAX + negative;
    while (i < n && (unsigned)(p[i] - '0') < 10) {
        unsigned digit = p[i++] - '0';
        if (value > limit / 10 || (value == limit / 10 && digit > limit % 10)) return empty;
        value = value * 10 + digit;
    }
    if (value > INT64_MAX) return (vx_integer){ INT64_MIN, i };
    return (vx_integer){ negative ? -(int64_t)value : (int64_t)value, i };
}

#ifndef VX_PORTABLE
#if defined(__linux__) && defined(__x86_64__)
#include "x86_bytes.h"
#endif

// Sum only a proven read-only range.
uint64_t vx_sum_bytes(const uint8_t *p, size_t n, uint64_t total) {
#if defined(__linux__) && defined(__x86_64__)
    if (n >= sizeof(vx_byte_block)) {
        total += vx_byte_sum_blocks(p, n);
        size_t tail = n % sizeof(vx_byte_block);
        p += n - tail;
        n = tail;
    }
#else
    // Reduce 16-bit accumulators at most every 128 blocks.
    while (n >= 64) {
        size_t blocks = n / 64;
        if (blocks > 128) blocks = 128;
        n -= 64 * blocks;
        uint16x8_t a = vdupq_n_u16(0), b = a, c = a, d = a;
        do {
            a = vpadalq_u8(a, vld1q_u8(p));
            b = vpadalq_u8(b, vld1q_u8(p + 16));
            c = vpadalq_u8(c, vld1q_u8(p + 32));
            d = vpadalq_u8(d, vld1q_u8(p + 48));
            p += 64;
        } while (--blocks);
        total += vaddlvq_u16(a) + vaddlvq_u16(b) + vaddlvq_u16(c) + vaddlvq_u16(d);
    }
    while (n >= 16) {
        total += vaddlvq_u8(vld1q_u8(p));
        p += 16;
        n -= 16;
    }
#endif
    while (n--) total += *p++;
    return total;
}

typedef struct { uint64_t value, ok; } vx_unsigned;
static inline int vx_decimal_block(uint64_t bytes) {
    return !(((bytes - UINT64_C(0x3030303030303030)) |
              (bytes + UINT64_C(0x4646464646464646))) & UINT64_C(0x8080808080808080));
}

// Parse a complete span. Short spans may share a word with the next
// field, but shifting clears every byte beyond the specified endpoint.
vx_unsigned vx_scan_unsigned(const uint8_t *p, size_t n, size_t start, size_t end) {
    const vx_unsigned invalid = {0, 0};
    if (start >= end || end > n) return invalid;
#if defined(__linux__) && defined(__x86_64__) && defined(__AVX512VBMI2__) && defined(__AVX512VL__) && defined(__AVX512BW__)
    if (end - start <= 19) {
        // Expand reads exactly the selected byte count, even at a page
        // boundary. Right-align with ASCII zeroes so every lane is checked.
        __mmask32 mask = UINT32_MAX << (32 - (end - start));
        __m256i zero = _mm256_set1_epi8('0');
        __m256i ascii = _mm256_mask_expandloadu_epi8(zero, mask, p + start);
        __m256i digits = _mm256_sub_epi8(ascii, zero);
        if (_mm256_cmpgt_epu8_mask(digits, _mm256_set1_epi8(9))) return invalid;
        // Reduce pairs, then groups of four (at most 9999, fitting i16).
        // Nineteen digits fit u64 and occupy the last three eight-digit groups.
        __m256i pairs = _mm256_maddubs_epi16(digits, _mm256_set1_epi16((1 << 8) | 10));
        __m256i groups = _mm256_madd_epi16(pairs, _mm256_set1_epi32((1 << 16) | 100));
        __m128i four = _mm_packus_epi32(_mm256_castsi256_si128(groups),
                                        _mm256_extracti128_si256(groups, 1));
        __m128i eight = _mm_madd_epi16(four, _mm_set1_epi32((1 << 16) | 10000));
        uint64_t head = _mm_extract_epi32(eight, 1);
        uint64_t middle = _mm_extract_epi32(eight, 2);
        uint64_t low = _mm_extract_epi32(eight, 3);
        return (vx_unsigned){head * UINT64_C(10000000000000000) + middle * 100000000 + low, 1};
    }
#else
    // With 20 readable bytes, right-align up to 19 digits into three
    // independent groups. A table index outside 0..15 selects zero. Each
    // group is fully validated after subtracting ASCII zero, so bytes
    // outside the span can never affect the result. 19 digits fit a u64.
    if (end - start <= 19 && n - start >= 20) {
        uint8x16_t first = vsubq_u8(vld1q_u8(p + start), vdupq_n_u8('0'));
        uint8x16_t last = vsubq_u8(vld1q_u8(p + start + 4), vdupq_n_u8('0'));
        uint8x16_t indices = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15};
        unsigned count = end - start;
        // First 16 columns of a 20-digit number, then last four.
        uint8x16_t ab = vqtbl1q_u8(first, vsubq_u8(indices, vdupq_n_u8(20 - count)));
        uint8x16_t tail = vqtbl1q_u8(last, vaddq_u8(indices, vdupq_n_u8(count - 8)));
        uint8x16_t low = vqtbl1q_u8(first, vaddq_u8(indices, vdupq_n_u8(count - 4)));
        uint8x16_t cd = count < 8 ? low : tail;
        uint32_t four = vgetq_lane_u32(vreinterpretq_u32_u8(cd), 0);
        uint64_t a = vgetq_lane_u64(vreinterpretq_u64_u8(ab), 0);
        uint64_t b = vgetq_lane_u64(vreinterpretq_u64_u8(ab), 1);
        if (vmaxvq_u8(ab) > 9 || vmaxv_u8(vreinterpret_u8_u64(vcreate_u64(four))) > 9)
            return invalid;
        uint64_t prefix = vx_eight_digits(a) * 100000000 + vx_eight_digits(b);
        return (vx_unsigned){prefix * 10000 + vx_eight_digits((uint64_t)four << 32), 1};
    }
#endif
    while (end - start > 20 && p[start] == '0') ++start;
    if (end - start > 20) return invalid;
    uint64_t v = 0;
    while (end - start >= 8) {
        uint64_t bytes;
        memcpy(&bytes, p + start, 8);
        if (!vx_decimal_block(bytes)) return invalid;
        v = v * 100000000 + vx_eight_digits(bytes);
        start += 8;
    }
    if (start != end) {
        static const uint32_t scale[] = {1,10,100,1000,10000,100000,1000000,10000000};
        unsigned tail = (unsigned)(end - start);
        uint64_t bytes = 0;
        if (n - start >= 8) memcpy(&bytes, p + start, 8);
        else memcpy(&bytes, p + start, tail);
        unsigned shift = 8 * (8 - tail);
        bytes = (bytes << shift) | (UINT64_C(0x3030303030303030) >> (8 * tail));
        if (!vx_decimal_block(bytes)) return invalid;
        uint64_t last = vx_eight_digits(bytes);
        if (__builtin_mul_overflow(v, (uint64_t)scale[tail], &v)
            || __builtin_add_overflow(v, last, &v)) return invalid;
    }
    return (vx_unsigned){v, 1};
}

#endif // !VX_PORTABLE
