// The same adjacent-byte lookup as the NEON validator, across 32 or
// 64 lanes. Vela compiles its Linux runtime for the native CPU.
#include <immintrin.h>

#if defined(__AVX512BW__)
typedef __m512i vx_utf8_vec;
#define VX_UTF8_AVX(op) _mm512_##op
#else
typedef __m256i vx_utf8_vec;
#define VX_UTF8_AVX(op) _mm256_##op
#endif

static inline vx_utf8_vec vx_utf8_load(const uint8_t *p) {
    vx_utf8_vec v;
    memcpy(&v, p, sizeof v);
    return v;
}

static inline vx_utf8_vec vx_utf8_class(const uint8_t *table, vx_utf8_vec index) {
    __m128i tile = _mm_loadu_si128((const __m128i *)table);
#if defined(__AVX512BW__)
    vx_utf8_vec t = _mm512_broadcast_i32x4(tile);
#else
    vx_utf8_vec t = _mm256_broadcastsi128_si256(tile);
#endif
#if defined(__AVX512BW__) && defined(__AVX512VBMI__)
    // VPERMB ignores bits 6 and 7. The four copies of the table make
    // bits 4 and 5 immaterial too, including bits from adjacent bytes.
    return _mm512_permutexvar_epi8(index, t);
#else
    return VX_UTF8_AVX(shuffle_epi8)(t, index & VX_UTF8_AVX(set1_epi8)(15));
#endif
}

// The first three bytes of history are inside the input or the padded
// boundary buffer. Overlapping loads carry history across 128-bit lanes.
static inline __attribute__((always_inline))
vx_utf8_vec vx_utf8_errors(const uint8_t *p, vx_utf8_vec current) {
    const vx_utf8_tables *t = vx_utf8_lookup();
    vx_utf8_vec first = vx_utf8_load(p - 1);
    vx_utf8_vec flags = vx_utf8_class(t->high, VX_UTF8_AVX(srli_epi16)(first, 4))
                      & vx_utf8_class(t->low, first)
                      & vx_utf8_class(t->next, VX_UTF8_AVX(srli_epi16)(current, 4));
    // A continuation pair is required exactly when a preceding three-
    // or four-byte lead reaches this position. Compare via bit 7.
    vx_utf8_vec second = VX_UTF8_AVX(subs_epu8)(vx_utf8_load(p - 2), VX_UTF8_AVX(set1_epi8)(0x60));
    vx_utf8_vec third = VX_UTF8_AVX(subs_epu8)(vx_utf8_load(p - 3), VX_UTF8_AVX(set1_epi8)(0x70));
    return flags ^ ((second | third) & VX_UTF8_AVX(set1_epi8)(-128));
}

static inline int vx_utf8_bad(vx_utf8_vec v) {
#if defined(__AVX512BW__)
    return _mm512_test_epi64_mask(v, v) != 0;
#else
    return !_mm256_testz_si256(v, v);
#endif
}

static inline int vx_utf8_nonascii(vx_utf8_vec v) {
#if defined(__AVX512BW__)
    return _mm512_movepi8_mask(v) != 0;
#else
    return _mm256_movemask_epi8(v) != 0;
#endif
}

static inline int vx_utf8_nul(vx_utf8_vec v) {
#if defined(__AVX512BW__)
    return _mm512_cmpeq_epi8_mask(v, _mm512_setzero_si512()) != 0;
#else
    return _mm256_movemask_epi8(_mm256_cmpeq_epi8(v, _mm256_setzero_si256())) != 0;
#endif
}

// Small inputs need no vector setup or copying. Restrict the first
// continuation to exclude overlong forms, surrogates and values > U+10FFFF.
static inline int vx_utf8_short(const uint8_t *p, size_t n, int reject_nul) {
    while (n) {
        uint8_t lead = *p++;
        --n;
        if (lead < 128) {
            if (reject_nul && !lead) return 0;
            continue;
        }
        if (lead < 0xc2 || lead > 0xf4) return 0;
        size_t rest = 1 + (lead >= 0xe0) + (lead >= 0xf0);
        if (n < rest) return 0;
        if ((lead == 0xe0 && *p < 0xa0) || (lead == 0xed && *p >= 0xa0) ||
            (lead == 0xf0 && *p < 0x90) || (lead == 0xf4 && *p >= 0x90)) return 0;
        n -= rest;
        while (rest--) if ((*p++ & 0xc0) != 0x80) return 0;
    }
    return 1;
}

static inline __attribute__((always_inline))
int vx_validate_utf8(const uint8_t *p, size_t n, int reject_nul) {
    enum { W = sizeof(vx_utf8_vec) };
    if (n < W) return vx_utf8_short(p, n, reject_nul);

    uint8_t edge[3 + W];
    memset(edge, ' ', 3);
    memcpy(edge + 3, p, W);
    vx_utf8_vec first = vx_utf8_load(edge + 3);
    if (vx_utf8_bad(vx_utf8_errors(edge + 3, first)) || (reject_nul && vx_utf8_nul(first))) return 0;
    p += W;
    n -= W;
    while (n >= 4 * W) {
        vx_utf8_vec a = vx_utf8_load(p), b = vx_utf8_load(p + W);
        vx_utf8_vec c = vx_utf8_load(p + 2 * W), d = vx_utf8_load(p + 3 * W);
        if (reject_nul && vx_utf8_nul(VX_UTF8_AVX(min_epu8)(
                VX_UTF8_AVX(min_epu8)(a, b), VX_UTF8_AVX(min_epu8)(c, d)))) return 0;
        // Include the preceding three bytes so a missing continuation
        // cannot be hidden by the shortcut for a run of ASCII.
        if (vx_utf8_nonascii(a | b | c | d | vx_utf8_load(p - 3))) {
            vx_utf8_vec bad = vx_utf8_errors(p, a) | vx_utf8_errors(p + W, b)
                            | vx_utf8_errors(p + 2 * W, c) | vx_utf8_errors(p + 3 * W, d);
            if (vx_utf8_bad(bad)) return 0;
        }
        p += 4 * W;
        n -= 4 * W;
    }
    while (n >= W) {
        vx_utf8_vec v = vx_utf8_load(p);
        if (vx_utf8_bad(vx_utf8_errors(p, v)) || (reject_nul && vx_utf8_nul(v))) return 0;
        p += W;
        n -= W;
    }
    // Always include an ASCII byte after the input, even for an exact
    // multiple of W, to expose a truncated final code point.
    memset(edge + 3, ' ', W);
    memcpy(edge, p - 3, n + 3);
    vx_utf8_vec tail = vx_utf8_load(edge + 3);
    return !vx_utf8_bad(vx_utf8_errors(edge + 3, tail)) && (!reject_nul || !vx_utf8_nul(tail));
}

#undef VX_UTF8_AVX
