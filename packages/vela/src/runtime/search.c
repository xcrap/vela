#if defined(__linux__) && defined(__x86_64__)
#if defined(__AVX2__)
#include <immintrin.h>
#else
#include <emmintrin.h>
#endif
#else
// Darwin ARM64 uses little-endian lanes. Compact 16 match bytes into one
// 64-bit mask, with four consecutive bits for each matching position.
static inline uint64_t vx_match_mask(uint8x16_t bytes) {
    return vget_lane_u64(vreinterpret_u64_u8(vshrn_n_u16(vreinterpretq_u16_u8(bytes), 4)), 0);
}
#endif

// Short candidates can be checked with two bounded, overlapping loads.
// memcpy also permits unaligned needles and source offsets.
static inline int vx_match_at(const uint8_t *p, const char *needle, size_t k) {
    if (k >= 4 && k <= 8) {
        uint32_t a, b, x, y;
        memcpy(&a, p, 4);
        memcpy(&b, p + k - 4, 4);
        memcpy(&x, needle, 4);
        memcpy(&y, needle + k - 4, 4);
        return (a == x) & (b == y);
    }
    return !memcmp(p, needle, k);
}

uint64_t vx_scan_find(const uint8_t *p, size_t n, size_t pos, const char *needle) {
    size_t k = vx_len(needle);
    if (pos > n || k > n - pos) return n;
    if (!k) return pos;
    if (k == 1) {
        const uint8_t *hit = memchr(p + pos, *needle, n - pos);
        return hit ? (size_t)(hit - p) : n;
    }
    // Long needles benefit from the system searcher's skip table.
    if (k > 32) {
        const uint8_t *hit = memmem(p + pos, n - pos, needle, k);
        return hit ? (size_t)(hit - p) : n;
    }
    // A word ending can be common across many unrelated tokens. Prefer
    // the penultimate byte when it gives us two distinct filter bytes.
    size_t probe = k > 3 && needle[0] != needle[k-2] ? k-2 : k-1;
    size_t limit = n - k + 1;
#if defined(__linux__) && defined(__x86_64__)
    // One bit per possible start, low to high. Since probe < k, both
    // loads fit whenever a whole vector of complete candidates remains.
#if defined(__AVX512BW__)
    __m512i first = _mm512_set1_epi8(needle[0]), other = _mm512_set1_epi8(needle[probe]);
#elif defined(__AVX2__)
    __m256i first = _mm256_set1_epi8(needle[0]), other = _mm256_set1_epi8(needle[probe]);
#else
    __m128i first = _mm_set1_epi8(needle[0]), other = _mm_set1_epi8(needle[probe]);
#endif
    for (; limit - pos >= sizeof(first); pos += sizeof(first)) {
        const uint8_t *a = p + pos, *b = a + probe;
#if defined(__AVX512BW__)
        uint64_t mask = _mm512_cmpeq_epi8_mask(_mm512_loadu_si512(a), first)
                      & _mm512_cmpeq_epi8_mask(_mm512_loadu_si512(b), other);
#elif defined(__AVX2__)
        __m256i x = _mm256_cmpeq_epi8(_mm256_loadu_si256((const __m256i_u *)a), first);
        __m256i y = _mm256_cmpeq_epi8(_mm256_loadu_si256((const __m256i_u *)b), other);
        uint32_t mask = (uint32_t)_mm256_movemask_epi8(_mm256_and_si256(x, y));
#else
        __m128i x = _mm_cmpeq_epi8(_mm_loadu_si128((const __m128i_u *)a), first);
        __m128i y = _mm_cmpeq_epi8(_mm_loadu_si128((const __m128i_u *)b), other);
        uint32_t mask = _mm_movemask_epi8(_mm_and_si128(x, y));
#endif
        while (mask) {
            size_t start = pos + __builtin_ctzll(mask);
            if (vx_match_at(p + start, needle, k)) return start;
            mask &= mask - 1;
        }
    }
#else
    uint8x16_t first = vdupq_n_u8(needle[0]), other = vdupq_n_u8(needle[probe]);
    // Most groups contain no possible start. Reject four groups at once
    // before extracting a scalar mask. Visit candidates in original order.
    for (; limit - pos >= 64; pos += 64) {
        const uint8_t *a = p + pos, *b = a + probe;
        uint8x16_t m0 = vandq_u8(vceqq_u8(vld1q_u8(a), first), vceqq_u8(vld1q_u8(b), other));
        uint8x16_t m1 = vandq_u8(vceqq_u8(vld1q_u8(a+16), first), vceqq_u8(vld1q_u8(b+16), other));
        uint8x16_t m2 = vandq_u8(vceqq_u8(vld1q_u8(a+32), first), vceqq_u8(vld1q_u8(b+32), other));
        uint8x16_t m3 = vandq_u8(vceqq_u8(vld1q_u8(a+48), first), vceqq_u8(vld1q_u8(b+48), other));
        if (!vmaxvq_u8(vorrq_u8(vorrq_u8(m0, m1), vorrq_u8(m2, m3)))) continue;
        const uint8x16_t bits = {1,2,4,8,16,32,64,128,1,2,4,8,16,32,64,128};
        uint8x16_t lo = vpaddq_u8(vandq_u8(m0,bits), vandq_u8(m1,bits));
        uint8x16_t hi = vpaddq_u8(vandq_u8(m2,bits), vandq_u8(m3,bits));
        uint8x16_t pairs = vpaddq_u8(lo, hi);
        uint64_t mask = vget_lane_u64(vreinterpret_u64_u8(vpadd_u8(
            vget_low_u8(pairs), vget_high_u8(pairs))), 0);
        while (mask) {
            size_t start = pos + __builtin_ctzll(mask);
            if (vx_match_at(p + start, needle, k)) return start;
            mask &= mask - 1;
        }
    }
    for (; limit - pos >= 16; pos += 16) {
        uint8x16_t a = vceqq_u8(vld1q_u8(p + pos), first);
        uint8x16_t b = vceqq_u8(vld1q_u8(p + pos + probe), other);
        uint64_t mask = vx_match_mask(vandq_u8(a, b)) & UINT64_C(0x1111111111111111);
        while (mask) {
            size_t start = pos + __builtin_ctzll(mask) / 4;
            if (vx_match_at(p + start, needle, k)) return start;
            mask &= mask - 1;
        }
    }
#endif
    for (; pos < limit; pos++) {
        if (p[pos] == (uint8_t)needle[0] && vx_match_at(p + pos, needle, k)) return pos;
    }
    return n;
}

// Grow according to the number of separators, not the byte count.
typedef struct { uint64_t *data; size_t length; } vx_lengths;
static inline void vx_add_line(vx_lengths *out, size_t *capacity, size_t n) {
    if (out->length == *capacity) {
        if (*capacity > PTRDIFF_MAX / 16) vx_oom();
        *capacity *= 2;
        uint64_t *larger = realloc(out->data, *capacity * 8);
        if (!larger) vx_oom();
        out->data = larger;
    }
    out->data[out->length++] = n;
}

vx_lengths vx_line_lengths(const uint8_t *p, size_t n) {
    size_t capacity = n < 4096 ? 16 : n / 32;
    vx_lengths out = { malloc(capacity * 8), 0 };
    if (!out.data) vx_oom();
    size_t i = 0, start = 0;
    uint8x16_t lf = vdupq_n_u8(10);
    for (; n - i >= 64; i += 64) {
        uint8x16_t a = vceqq_u8(vld1q_u8(p + i), lf);
        uint8x16_t b = vceqq_u8(vld1q_u8(p + i + 16), lf);
        uint8x16_t c = vceqq_u8(vld1q_u8(p + i + 32), lf);
        uint8x16_t d = vceqq_u8(vld1q_u8(p + i + 48), lf);
        // Keep one bit per byte, grouped into four 16-bit sections.
        uint8x16_t bits = {1,2,4,8,16,32,64,128,1,2,4,8,16,32,64,128};
        uint8x16_t ab = vpaddq_u8(vandq_u8(a,bits), vandq_u8(b,bits));
        uint8x16_t cd = vpaddq_u8(vandq_u8(c,bits), vandq_u8(d,bits));
        uint8x16_t pairs = vpaddq_u8(ab, cd);
        uint64_t mask = vget_lane_u64(vreinterpret_u64_u8(vpadd_u8(
            vget_low_u8(pairs), vget_high_u8(pairs))), 0);
        while (mask) {
            size_t at = i + __builtin_ctzll(mask);
            vx_add_line(&out, &capacity, at - start);
            start = at + 1;
            mask &= mask - 1;
        }
    }
    for (; i < n; ++i) {
        if (p[i] != '\n') continue;
        vx_add_line(&out, &capacity, i - start);
        start = i + 1;
    }
    if (start < n) vx_add_line(&out, &capacity, n - start);
    return out;
}
