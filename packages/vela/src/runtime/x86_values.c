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

// Fill pairs backwards in a bounded scratch buffer. The compiler reserves
// a slot for prefix + 20 digits + terminator only for nonescaping values.
const char *vx_format_into(const char *prefix, uint64_t value, uint64_t *slot) {
    static const char digits[] =
        "0001020304050607080910111213141516171819202122232425262728293031323334353637383940414243444546474849"
        "5051525354555657585960616263646566676869707172737475767778798081828384858687888990919293949596979899";
    char buf[20], *end = buf + sizeof buf, *p = end;
    while (value >= 100) {
        p -= 2;
        memcpy(p, digits + 2 * (value % 100), 2);
        value /= 100;
    }
    if (value >= 10) {
        p -= 2;
        memcpy(p, digits + 2 * value, 2);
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
