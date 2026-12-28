// Match the exact bytes of an already checked key and its separator.
// A mismatched spelling always returns to ordinary validation.
static inline int json_same_prefix(const char *s, size_t remaining, const char *token, size_t size) {
    if (!size || remaining < size) return 0;
    if (size >= 8 && size <= 16) {
        uint64_t a, b, x, y;
        memcpy(&a, s, 8);
        memcpy(&b, s + size - 8, 8);
        memcpy(&x, token, 8);
        memcpy(&y, token + size - 8, 8);
        return (a == x) & (b == y);
    }
    return !memcmp(s, token, size);
}

enum { JSON_CACHED_KEYS = 8 };
typedef struct { const char *token; size_t size; } json_prefix;

// Pure validation of a small object. A cache entry describes only its
// key and colon, never a value. Even a failed attempt can teach later
// siblings a valid spelling. On any miss in the supported grammar the
// caller restarts at the opening brace with the full parser.
static __attribute__((noinline)) size_t json_flat(const char *s, size_t i, size_t n,
                                                 json_prefix *prefixes) {
    ++i;
    for (unsigned j = 0; j < JSON_CACHED_KEYS && i < n; ++j) {
        json_prefix *p = prefixes + j;
        if (json_same_prefix(s + i, n - i, p->token, p->size)) {
            i += p->size;
        } else {
            if (s[i] != '"') return 0;
            size_t start = i;
            i = json_string(s, i + 1, n, NULL);
            if (!i || i == n || s[i++] != ':') return 0;
            if (i < n && s[i] == ' ') ++i;
            *p = (json_prefix){s + start, i - start};
        }
        if (i == n) return 0;
        if (s[i] == '"') i = json_string(s, i + 1, n, NULL);
        else if (n - i >= 4 && !memcmp(s + i, "true", 4)) i += 4;
        else if (n - i >= 5 && !memcmp(s + i, "false", 5)) i += 5;
        else if (n - i >= 4 && !memcmp(s + i, "null", 4)) i += 4;
        else i = json_number(s, i, n);
        if (!i || i == n) return 0;
        if (s[i] == '}') return i + 1;
        if (s[i++] != ',') return 0;
        if (i < n && s[i] == ' ') ++i;
    }
    return 0;
}
