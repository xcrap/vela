#if defined(__linux__) && defined(__x86_64__)
#include <emmintrin.h>
#endif

// Inputs are already valid NUL-free UTF-8. Offsets point into that immutable
// input, never a padded copy. Zero denotes a failed or incomplete token.
static inline size_t json_space(const char *s, size_t i, size_t n) {
    // Compact and single-space separators need no whitespace loop.
    if (i >= n || (unsigned char)s[i] > ' ') return i;
    if (s[i] == ' ') i++;
    while (i < n && (s[i] == ' ' || s[i] == '\t' || s[i] == '\r' || s[i] == '\n')) i++;
    return i;
}

static __attribute__((noinline)) size_t json_escape(const char *s, size_t i, size_t n) {
    if (i >= n) return 0;
    switch (s[i]) {
        case '"': case '\\': case '/': case 'b': case 'f': case 'n': case 'r': case 't':
            return i + 1;
        case 'u': {
            if (n - i < 5) return 0;
            int high = vx_hex4(s + i + 1);
            if (high <= 0) return 0;
            if (high < 0xd800 || high > 0xdfff) return i + 5;
            if (high >= 0xdc00 || n - i < 11 || s[i+5] != '\\' || s[i+6] != 'u') return 0;
            int low = vx_hex4(s + i + 7);
            return low >= 0xdc00 && low <= 0xdfff ? i + 11 : 0;
        }
        default: return 0;
    }
}

// i points just after the opening quote. Each 16-byte load stays inside the
// input, even when the quote is missing. Escapes and tails take scalar paths.
static inline __attribute__((always_inline))
size_t json_string(const char *s, size_t i, size_t n, int *escaped) {
    while (i < n) {
        if (n - i >= 16) {
#if defined(__linux__) && defined(__x86_64__)
            // A movemask gives one bit per byte, so count directly to
            // the first quote, backslash or unescaped control character.
            __m128i block = _mm_loadu_si128((const __m128i_u *)(s + i));
            __m128i control = _mm_cmpeq_epi8(_mm_subs_epu8(block, _mm_set1_epi8(31)),
                                             _mm_setzero_si128());
            __m128i syntax = _mm_or_si128(_mm_cmpeq_epi8(block, _mm_set1_epi8('"')),
                                          _mm_cmpeq_epi8(block, _mm_set1_epi8('\\')));
            unsigned bits = _mm_movemask_epi8(_mm_or_si128(control, syntax));
            if (!bits) { i += 16; continue; }
            i += __builtin_ctz(bits);
#else
            uint8x16_t block = vld1q_u8((const uint8_t *)s + i);
            uint8x16_t stop = vorrq_u8(vcltq_u8(block, vdupq_n_u8(32)),
                vorrq_u8(vceqq_u8(block, vdupq_n_u8('"')), vceqq_u8(block, vdupq_n_u8('\\'))));
            uint64_t bits = vget_lane_u64(vreinterpret_u64_u8(
                vshrn_n_u16(vreinterpretq_u16_u8(stop), 4)), 0);
            if (!bits) { i += 16; continue; }
            i += __builtin_ctzll(bits) / 4;
#endif
        }
        unsigned char c = s[i++];
        if (c == '"') return i;
        if (c < 32) return 0;
        if (c == '\\') {
            if (escaped) *escaped = 1;
            i = json_escape(s, i, n);
            if (!i) return 0;
        }
    }
    return 0;
}

static inline int json_digit(char c) {
    return (unsigned)(c - '0') < 10;
}

static size_t json_number(const char *s, size_t i, size_t n) {
    if (s[i] == '-') i++;
    if (i == n || !json_digit(s[i])) return 0;
    if (s[i++] != '0') while (i < n && json_digit(s[i])) i++;
    if (i < n && s[i] == '.') {
        i++;
        if (i == n || !json_digit(s[i])) return 0;
        while (i < n && json_digit(s[i])) i++;
    }
    if (i < n && (s[i] == 'e' || s[i] == 'E')) {
        i++;
        if (i < n && (s[i] == '+' || s[i] == '-')) i++;
        if (i == n || !json_digit(s[i])) return 0;
        while (i < n && json_digit(s[i])) i++;
    }
    return i;
}
