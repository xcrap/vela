// A row may repeat the previous row's keys in the same order. Keep the
// validated key and colon in the immutable input, including ignored keys.
// The projection never inserts fields, so entry addresses cannot change.
typedef struct {
    const char *token;
    size_t size;
    vx_entry *field;
} json_column;

// A short unsigned integer in an object often ends at the next
// delimiter. Find the first non-digit with a bounded load. Any other
// spelling uses the regular parser, including leading zeroes and exponents.
static inline size_t json_column_end(const char *s, size_t i, size_t n) {
    if (i >= n) return 0;
    if (s[i] == '"') return json_string(s, i + 1, n, NULL);
    if (n - i >= 8 && s[i] != '0') {
        uint64_t word;
        memcpy(&word, s + i, 8);
        uint64_t stop = ((word - UINT64_C(0x3030303030303030)) |
                         (word + UINT64_C(0x4646464646464646))) &
                         UINT64_C(0x8080808080808080);
        // The first set high bit is exact even when a carry propagates
        // after the delimiter. A mismatch in byte zero means no digits.
        if (stop && !(stop & 128)) {
            size_t end = i + __builtin_ctzll(stop) / 8;
            if (s[end] == ',' || s[end] == '}') return end;
        }
    }
    return json_value(s, i, n, 3, NULL);
}

// Resolve unfamiliar keys once. Escapes go through the ordinary decoder.
// Only cache exact spellings, and validate every value, selected or not.
static size_t json_record(const char *s, size_t i, size_t n, vx_map *fields,
                          json_column *columns, size_t limit) {
    // Include the opening brace or the separator after the preceding
    // value. A single comparison validates punctuation and whitespace
    // together with the field name. Each position has its own cache.
    for (size_t j = 0; i < n; ++j) {
        vx_entry *field = NULL;
        if (j < limit && json_same_prefix(s + i, n - i, columns[j].token, columns[j].size)) {
            field = columns[j].field;
            // The new row may have extra whitespace after the same colon.
            i = json_space(s, i + columns[j].size, n);
        } else {
            size_t prefix = i;
            if (j) {
                i = json_space(s, i, n);
                if (i == n) return 0;
                if (s[i] == '}') return i + 1;
                if (s[i] != ',') return 0;
            }
            i = json_space(s, i + 1, n);
            if (i == n) return 0;
            if (!j && s[i] == '}') return i + 1;
            if (s[i] != '"') return 0;
            size_t start = i;
            int escaped = 0;
            size_t end = json_string(s, i + 1, n, &escaped);
            if (!end) return 0;
            i = json_space(s, end, n);
            if (i == n || s[i] != ':') return 0;
            i = json_space(s, i + 1, n);
            if (escaped) {
                if (!json_field(fields, s, start, end, i, 1, 1)) return 0;
            } else {
                size_t len = end - start - 2;
                const char *key = s + start + 1;
                field = vx_find_bytes(fields, key, len, vx_hash_bytes(key, len));
                if (j < limit) columns[j] = (json_column){s + prefix, i - prefix, field};
            }
        }
        if (field) field->value = i;
        i = json_column_end(s, i, n);
        if (!i) return 0;
        if (i < n && s[i] == '}') return i + 1;
    }
    return 0;
}
