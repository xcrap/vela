// The normal runtime handles long integers, short tails and overflow. When
// eight bytes are readable, a delimiter in that word proves that the signed
// token has at most seven decimal digits. The sign counts toward the end.
extern Words2 scan_integer_full(W, W) __asm__("vx_scan_integer") __attribute__((pure));

#ifdef __SSSE3__
#include <tmmintrin.h>

static inline Words2 scan_integer(W text, W start) {
    W n = load(text - 8);
    if (start > n || n - start < 8) return scan_integer_full(text, start);
    W bytes = load(text + start);
    unsigned first = (uint8_t)bytes;
    unsigned sign = ((first - '+') & ~2u) == 0;
    __m128i raw = _mm_cvtsi64_si128((S)bytes);
    __m128i zero = _mm_set1_epi8('0');

    // After wrapping subtraction the digits are 0..9. Saturating addition
    // of 118 sets the high bit exactly in non-digits. Zero padding above
    // lane seven supplies a set bit even if the whole word is numeric.
    __m128i biased = _mm_sub_epi8(raw, zero);
    unsigned stops = _mm_movemask_epi8(_mm_adds_epu8(biased, _mm_set1_epi8(118)));
    unsigned width = __builtin_ctz(stops & ~sign);
    if (width <= sign || width == 8) return scan_integer_full(text, start);

    // Right-align, dropping the delimiter and everything after it. Unsigned
    // saturating subtraction maps either sign to a leading zero.
    W aligned = bytes << (8 * (8 - width));
    __m128i digits = _mm_subs_epu8(_mm_cvtsi64_si128((S)aligned), zero);
    __m128i pairs = _mm_maddubs_epi16(digits, _mm_set1_epi16(0x010a));
    __m128i groups = _mm_madd_epi16(pairs, _mm_set1_epi32(0x00010064));
    W value = _mm_cvtsi128_si32(groups) * 10000 + _mm_cvtsi128_si32(_mm_srli_si128(groups, 4));
    return (Words2){{first == '-' ? 0 - value : value, start + width}};
}
#else
#define scan_integer scan_integer_full
#endif
