// Included by core.c after the text, dictionary and escaping helpers.
#include "tokens.h"
#include "prefix.h"
#include "index.h"
#include "events.h"

static inline __attribute__((always_inline))
size_t json_value(const char *s, size_t i, size_t n, unsigned depth, json_events *events);

// No DOM and no key copies when validating nested objects. The optional
// index captures only the direct members of the requested object.
static size_t json_collection(const char *s, size_t i, size_t n, unsigned depth,
                              vx_map *fields, int projected, json_events *events) {
    if (depth >= 128) return 0;
    json_prefix prefixes[JSON_CACHED_KEYS] = {0};
    size_t header = events ? events->used : 0, count = 0;
    if (events && !json_emit(events, s[i], i, 0)) return 0;
    int object = s[i] == '{';
    char close = object ? '}' : ']';
    i = json_space(s, i + 1, n);
    if (i < n && s[i] == close) return i + 1;
    while (i < n) {
        if (object) {
            if (s[i] != '"') return 0;
            size_t start = i;
            int escaped = 0;
            size_t end = json_string(s, i + 1, n, &escaped);
            if (!end) return 0;
            if (events && !json_emit_string(events, 'k', s, start, end, escaped)) return 0;
            i = end;
            if (i < n && s[i] != ':') i = json_space(s, i, n);
            if (i == n || s[i] != ':') return 0;
            i = json_space(s, i + 1, n);
            if (fields && !json_field(fields, s, start, end, i, projected, escaped)) return 0;
        }
        ++count;
        size_t end = 0;
        // Events need every key and value. The fast path can only consume
        // scalar children, and the child object counts toward nesting.
        if (!events && i < n && s[i] == '{' && depth < 127)
            end = json_flat(s, i, n, prefixes);
        if (!end) end = json_value(s, i, n, depth + 1, events);
        if (!end) return 0;
        i = end;
        if (i < n && (unsigned char)s[i] <= ' ') i = json_space(s, i, n);
        if (i == n) return 0;
        if (s[i] == close) {
            if (events) events->data[header] |= count << 8;
            return i + 1;
        }
        if (s[i] != ',') return 0;
        i = json_space(s, i + 1, n);
    }
    return 0;
}

static size_t json_value(const char *s, size_t i, size_t n, unsigned depth, json_events *events) {
    if (i >= n) return 0;
    size_t end;
    char tag = s[i];
    switch (tag) {
        case '{': case '[': return json_collection(s, i, n, depth, NULL, 0, events);
        case '"': {
            int escaped = 0;
            end = json_string(s, i + 1, n, events ? &escaped : NULL);
            if (end && events && !json_emit_string(events, tag, s, i, end, escaped)) return 0;
            return end;
        }
        case 't': end = n - i >= 4 && !memcmp(s + i, "true", 4) ? i + 4 : 0; break;
        case 'f': end = n - i >= 5 && !memcmp(s + i, "false", 5) ? i + 5 : 0; break;
        case 'n': end = n - i >= 4 && !memcmp(s + i, "null", 4) ? i + 4 : 0; break;
        default: tag = '0'; end = json_number(s, i, n);
    }
    if (end && events && !json_emit(events, tag, i, tag == '0' ? end - i : 0)) return 0;
    return end;
}

uint64_t vx_json_events(const char *s, uint64_t *out, uint64_t capacity) {
    const size_t n = vx_len(s);
    if (n > (UINT64_MAX >> 8)) return 0;
    json_events events = {out, 0, capacity};
    size_t end = json_value(s, json_space(s, 0, n), n, 0, &events);
    if (!end || json_space(s, end, n) != n) {
        if (events.used) memset(out, 0, events.used * sizeof(*out));
        return 0;
    }
    return events.used / 2;
}

uint64_t vx_json_scan(const char *s, uint64_t start, uint64_t depth) {
    if (depth > 128) return 0;
    return json_value(s, start, vx_len(s), (unsigned)depth, NULL);
}

uint64_t vx_json_fields(const char *s, uint64_t start, uint64_t complete,
                        uint64_t projected, vx_map *fields) {
    json_reset(fields, projected);
    size_t n = vx_len(s);
    size_t i = json_space(s, start, n);
    if (i >= n || s[i] != '{') return 0;
    size_t end = json_collection(s, i, n, 0, fields, projected, NULL);
    if (!end || (complete && json_space(s, end, n) != n)) {
        json_reset(fields, projected);
        return 0;
    }
    return end;
}

#include "rows.h"
