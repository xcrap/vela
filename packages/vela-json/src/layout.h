// A row may repeat the previous row's keys in the same order. Keep the
// validated, quoted spelling in the immutable input, including ignored keys.
// The projection never inserts fields, so entry addresses cannot change.
typedef struct {
    const char *token;
    size_t size;
    vx_entry *field;
} json_column;

static inline int json_same_column(const char *s, size_t remaining, json_column c) {
    if (!c.size || remaining < c.size) return 0;
    if (c.size >= 8 && c.size <= 16) {
        uint64_t a, b, x, y;
        memcpy(&a, s, 8);
        memcpy(&b, s + c.size - 8, 8);
        memcpy(&x, c.token, 8);
        memcpy(&y, c.token + c.size - 8, 8);
        return (a == x) & (b == y);
    }
    return !memcmp(s, c.token, c.size);
}

// Resolve unfamiliar keys once. Escapes go through the ordinary decoder.
// Only cache exact spellings, and validate every value, selected or not.
static size_t json_record(const char *s, size_t i, size_t n, vx_map *fields,
                          json_column *columns, size_t limit) {
    i = json_space(s, i + 1, n);
    if (i < n && s[i] == '}') return i + 1;
    for (size_t j = 0; i < n; ++j) {
        if (s[i] != '"') return 0;
        size_t start = i;
        int escaped = 0;
        vx_entry *field = NULL;
        if (j < limit && json_same_column(s + i, n - i, columns[j])) {
            field = columns[j].field;
            i += columns[j].size;
        } else {
            i = json_string(s, i + 1, n, &escaped);
            if (!i) return 0;
            if (!escaped) {
                size_t len = i - start - 2;
                const char *key = s + start + 1;
                field = vx_find_bytes(fields, key, len, vx_hash_bytes(key, len));
                if (j < limit) columns[j] = (json_column){s + start, i - start, field};
            }
        }
        size_t end = i;
        i = json_space(s, i, n);
        if (i == n || s[i] != ':') return 0;
        i = json_space(s, i + 1, n);
        if (escaped && !json_field(fields, s, start, end, i, 1, 1)) return 0;
        if (field) field->value = i;
        i = json_value(s, i, n, 3, NULL);
        if (!i) return 0;
        i = json_space(s, i, n);
        if (i == n) return 0;
        if (s[i] == '}') return i + 1;
        if (s[i] != ',') return 0;
        i = json_space(s, i + 1, n);
    }
    return 0;
}
