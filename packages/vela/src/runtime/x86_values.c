// Hosted counterparts of runtime.s, decimal.s and numbers.s. Strings and
// blobs share a header, including the zero count for literals and stack slots.
void vx_retain(const char *s) {
    uint64_t *header = (uint64_t *)s - 2;
    if (!header[0]) return;
    if (header[0] == UINT64_MAX) vx_oom();
    ++header[0];
}

void vx_release(const char *s) {
    uint64_t *header = (uint64_t *)s - 2;
    if (header[0] && !--header[0]) free(header);
}

uint64_t vx_equal(const char *a, const char *b) {
    return a == b || (vx_len(a) == vx_len(b) && !memcmp(a, b, vx_len(a)));
}

uint64_t vx_contains(const char *s, const char *needle) {
    return strstr(s, needle) != NULL;
}

const char *vx_concat(const char *a, const char *b) {
    size_t n;
    if (__builtin_add_overflow(vx_len(a), vx_len(b), &n)) vx_oom();
    char *result = vx_alloc(n);
    memcpy(result, a, vx_len(a));
    memcpy(result + vx_len(a), b, vx_len(b));
    return result;
}

#include <emmintrin.h>

static const char vx_digit_pairs[] =
    "0001020304050607080910111213141516171819202122232425262728293031323334353637383940414243444546474849"
    "5051525354555657585960616263646566676869707172737475767778798081828384858687888990919293949596979899";

// Four independent decimal quotients avoid a chain of divisions. Each
// adjacent difference fits in 14 bits, so low 32-bit products suffice
// even when a quotient itself wraps modulo 2^32.
static inline __m128i vx_decimal_suffix(uint64_t value, uint32_t head) {
    uint32_t a = value / UINT64_C(1000000000000);
    uint32_t b = value / UINT64_C(100000000);
    uint32_t c = value / 10000;
    __m128i groups = _mm_setr_epi16(a - head * 10000u, b - a * 10000u,
                                    c - b * 10000u, (uint32_t)value - c * 10000u,
                                    0, 0, 0, 0);

    // Split each group into two pairs. floor(x * 5243 / 2^19) = x / 100
    // for x <= 9999 because 12*x < 2^19. Likewise 6554*10 - 2^16 = 4,
    // so the high half of pair*6554 gives its tens digit for 0..99.
    __m128i high = _mm_srli_epi16(_mm_mulhi_epu16(groups, _mm_set1_epi16(5243)), 3);
    __m128i low = _mm_sub_epi16(groups, _mm_mullo_epi16(high, _mm_set1_epi16(100)));
    __m128i pairs = _mm_unpacklo_epi16(high, low);
    __m128i tens = _mm_mulhi_epu16(pairs, _mm_set1_epi16(6554));
    // Little-endian byte order: tens + 256 * (pair - 10 * tens).
    __m128i packed = _mm_add_epi16(_mm_slli_epi16(pairs, 8),
                                   _mm_mullo_epi16(tens, _mm_set1_epi16(1 - 256 * 10)));
    return _mm_add_epi8(packed, _mm_set1_epi8('0'));
}

// A local text(value) slot has a 16-byte header, 20 digits and a NUL.
// Keep this path separate from allocation and prefix handling.
static inline const char *vx_decimal_local(uint64_t value, uint64_t *slot) {
    uint32_t head = value / UINT64_C(10000000000000000); // 1..1844
    __m128i suffix = vx_decimal_suffix(value, head);
    uint16_t left, right;
    memcpy(&left, vx_digit_pairs + 2 * (head / 100), 2);
    memcpy(&right, vx_digit_pairs + 2 * (head % 100), 2);
    unsigned skip = (head < 1000) + (head < 100) + (head < 10);
    uint32_t top = (left | (uint32_t)right << 16) >> (8 * skip);
    unsigned length = 20 - skip;
    slot[0] = 0;
    slot[1] = length;
    char *result = (char *)(slot + 2);
    memcpy(result, &top, 4);
    // The full suffix overlaps only unused bytes of the head store.
    memcpy(result + length - 16, &suffix, 16);
    result[length] = 0;
    return result;
}

// Prefixes, smaller integers and owned strings use the general path.
static __attribute__((noinline)) const char *vx_decimal_general(const char *prefix, uint64_t value, uint64_t *slot) {
    char buf[20], *end = buf + sizeof buf, *p = end;
    while (value >= 100) {
        p -= 2;
        memcpy(p, vx_digit_pairs + 2 * (value % 100), 2);
        value /= 100;
    }
    if (value >= 10) {
        p -= 2;
        memcpy(p, vx_digit_pairs + 2 * value, 2);
    } else {
        *--p = '0' + value;
    }
    size_t width = prefix ? vx_len(prefix) : 0, n;
    if (__builtin_add_overflow(width, (size_t)(end - p), &n)) vx_oom();
    char *result;
    if (slot) {
        slot[0] = 0;
        slot[1] = n;
        result = (char *)(slot + 2);
        result[n] = 0;
    } else result = vx_alloc(n);
    if (width) memcpy(result, prefix, width);
    memcpy(result + width, p, end - p);
    return result;
}

const char *vx_format_into(const char *prefix, uint64_t value, uint64_t *slot) {
    if (!prefix && slot && value >= UINT64_C(10000000000000000))
        return vx_decimal_local(value, slot);
    return vx_decimal_general(prefix, value, slot);
}

const char *vx_append_num(const char *prefix, uint64_t value) {
    return vx_format_into(prefix, value, NULL);
}

const char *vx_text(uint64_t value) {
    return vx_format_into(NULL, value, NULL);
}

const char *vx_i64_text(uint64_t word) {
    static const struct { uint64_t refs, len; char data[8]; } minus = {0, 1, "-"};
    return word >> 63 ? vx_append_num(minus.data, 0 - word) : vx_text(word);
}

const char *vx_f64_text(uint64_t word) {
    double value;
    memcpy(&value, &word, sizeof value);
    char text[32];
    int n = snprintf(text, sizeof text, "%.17g", value);
    if (n < 0 || (size_t)n >= sizeof text) vx_oom();
    return vx_copy(text, n);
}

// Native buffers may be unaligned. Preserve modulo-2^64 accumulation.
uint64_t vx_sum_words(const uint8_t *p, size_t count, uint64_t total) {
#if defined(__AVX2__)
#ifdef __AVX512F__
    typedef uint64_t Group __attribute__((vector_size(64)));
#else
    typedef uint64_t Group __attribute__((vector_size(32)));
#endif
    enum { lanes = sizeof(Group) / 8, block = 4 * lanes };
    // Keep four independent unsigned sums. On long, word-aligned slices
    // peel at most lanes-1 words to avoid splitting loads across cache
    // lines. Even after peeling there is at least one complete block.
    if (count >= 2 * block) {
        if (((uintptr_t)p & 7) == 0) {
            while ((uintptr_t)p & (sizeof(Group) - 1)) {
                uint64_t word;
                memcpy(&word, p, 8);
                total += word;
                p += 8;
                --count;
            }
        }
        Group sums[4] = {0};
        do {
            for (size_t j = 0; j < 4; ++j) {
                Group words;
                memcpy(&words, p + j * sizeof(Group), sizeof words);
                sums[j] += words;
            }
            p += 8 * block;
            count -= block;
        } while (count >= block);
        Group sum = (sums[0] + sums[1]) + (sums[2] + sums[3]);
        for (size_t i = 0; i < lanes; ++i) total += sum[i];
    }
#endif
    for (size_t i = 0; i < count; ++i) {
        uint64_t word;
        memcpy(&word, p + 8*i, 8);
        total += word;
    }
    return total;
}

uint64_t vx_sum_bits(const uint8_t *p, size_t count, uint64_t total) {
    for (size_t i = 0; i < count; ++i) {
        uint64_t word;
        memcpy(&word, p + 8*i, 8);
        total += __builtin_popcountll(word);
    }
    return total;
}
