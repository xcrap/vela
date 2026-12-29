#include "layout.h"

// Projected fields stay in insertion order. A projection can only update
// the values of existing entries in this mode, so it cannot grow the table.
typedef struct {
    vx_map *fields;
    uint64_t *out;
    size_t capacity, used;
} json_rows;

static size_t json_records(const char *s, size_t i, size_t n, json_rows *rows) {
    if (i >= n || s[i] != '[') return 0;
    i = json_space(s, i + 1, n);
    if (i < n && s[i] == ']') return i + 1;
    json_column columns[32] = {0};
    const size_t width = rows->fields->count;
    while (i < n) {
        if (s[i] != '{' || width > rows->capacity - rows->used) return 0;
        size_t end = json_record(s, i, n, rows->fields, columns, sizeof(columns) / sizeof(*columns));
        if (!end) return 0;
        for (size_t j = 0; j < width; ++j) {
            rows->out[rows->used++] = rows->fields->entries[j].value;
            rows->fields->entries[j].value = 0;
        }
        i = json_space(s, end, n);
        if (i == n) return 0;
        if (s[i] == ']') return i + 1;
        if (s[i] != ',') return 0;
        i = json_space(s, i + 1, n);
    }
    return 0;
}

static int json_matches(const char *s, size_t start, size_t end, int escaped, const char *key) {
    if (!escaped)
        return end - start - 2 == vx_len(key) && !memcmp(s + start + 1, key, vx_len(key));
    const char *raw = vx_copy(s + start, end - start);
    vx_result decoded = vx_unquote(raw);
    vx_release(raw);
    int match = !vx_len(decoded.error) && !strcmp(decoded.value, key);
    vx_release(decoded.value);
    vx_release(decoded.error);
    return match;
}

// Validate even ignored fields. If a selected value has the wrong shape, a
// later duplicate can supersede it only when the earlier JSON was valid.
static size_t json_table(const char *s, const char *key, json_rows *rows) {
    size_t n = vx_len(s), i = json_space(s, 0, n);
    if (i >= n || s[i] != '{') return 0;
    i = json_space(s, i + 1, n);
    size_t result = 0;
    while (i < n && s[i] == '"') {
        int escaped = 0;
        size_t end = json_string(s, i + 1, n, &escaped);
        if (!end) return 0;
        int selected = json_matches(s, i, end, escaped, key);
        i = json_space(s, end, n);
        if (i == n || s[i] != ':') return 0;
        i = json_space(s, i + 1, n);
        end = 0;
        if (selected) {
            if (rows->used) memset(rows->out, 0, rows->used * sizeof(*rows->out));
            rows->used = 0;
            end = json_records(s, i, n, rows);
            result = end ? 1 + rows->used / rows->fields->count : 0;
            if (!end) json_reset(rows->fields, 1);
        }
        if (!end) end = json_value(s, i, n, 1, NULL);
        if (!end) return 0;
        i = json_space(s, end, n);
        if (i == n) return 0;
        if (s[i] == '}') return json_space(s, i + 1, n) == n ? result : 0;
        if (s[i] != ',') return 0;
        i = json_space(s, i + 1, n);
    }
    return 0;
}

uint64_t vx_json_rows(const char *s, const char *key, vx_map *fields, uint64_t *out, uint64_t capacity) {
    if (!fields->count) return 0;
    json_reset(fields, 1);
    json_rows rows = {fields, out, capacity, 0};
    size_t count = json_table(s, key, &rows);
    if (!count && rows.used) memset(out, 0, rows.used * sizeof(*out));
    return count;
}

// Convert only the final projection, after validating every value and
// resolving duplicate keys. Non-counter columns keep source byte offsets.
uint64_t vx_json_numeric_rows(const char *s, const char *key, uint64_t counters,
                              vx_map *fields, uint64_t *out, uint64_t capacity) {
    size_t width = fields->count;
    if (counters > width) { json_reset(fields, 1); return 0; }
    uint64_t count = vx_json_rows(s, key, fields, out, capacity);
    if (!count || !counters) return count;
    size_t n = vx_len(s), used = (count - 1) * width;
    for (size_t row = 0; row < used; row += width) {
        for (size_t j = row; j < row + counters; ++j) {
            size_t i = out[j];
            if (!i || !json_digit(s[i])) goto invalid;
            // The final projection is already valid JSON. For one to eight
            // digits, a delimiter rules out fractions and exponents. The
            // leading digit check guarantees the shift is at most 56 bits.
            if (n - i > 8) {
                uint64_t word;
                memcpy(&word, s + i, 8);
                unsigned digits = json_digit_span(word);
                char tail = s[i + digits];
                if (!json_digit(tail)) {
                    if (tail == '.' || tail == 'e' || tail == 'E') goto invalid;
                    out[j] = vx_eight_digits(word << (8 * (8 - digits)));
                    continue;
                }
            }
            vx_integer hit = vx_scan_integer(s, i);
            if (hit.end != i) {
                // A validated object always has a delimiter after its value.
                char c = s[hit.end];
                if (c == '.' || c == 'e' || c == 'E') goto invalid;
                out[j] = (uint64_t)hit.value;
            } else {
                // Integers above INT64_MAX need the checked unsigned conversion.
                size_t end = json_number(s, i, n);
                vx_unsigned wide = vx_scan_unsigned((const uint8_t *)s, n, i, end);
                if (!wide.ok) goto invalid;
                out[j] = wide.value;
            }
        }
    }
    return count;
invalid:
    memset(out, 0, used * sizeof(*out));
    return 0;
}
