// Compare the optimized string scanner with scalar delimiters at every
// alignment. Leave no readable padding after the last byte.
#define VX_NO_MAIN
#include "../../vela/src/core.c"
#include <assert.h>
#include <sys/mman.h>
#include <unistd.h>

static size_t scalar(const char *s, size_t n, int *escaped) {
    for (size_t i = 0; i < n;) {
        unsigned char c = s[i++];
        if (c == '"') return i;
        if (c < 32) return 0;
        if (c == '\\') {
            *escaped = 1;
            i = json_escape(s, i, n);
            if (!i) return 0;
        }
    }
    return 0;
}

static void strings(char *end) {
    for (size_t n = 0; n <= 80; ++n) {
        char *s = end - n;
        memset(s, 'x', n);
        assert(json_string(s, 0, n, NULL) == 0);
        for (size_t pos = 0; pos < n; ++pos) {
            for (unsigned c = 0; c < 256; ++c) {
                s[n-1] = '"';
                s[pos] = (char)c;
                int a = 0, b = 0;
                size_t want = scalar(s, n, &a);
                assert(json_string(s, 0, n, &b) == want && a == b);
                assert(json_string(s, 0, n, NULL) == want);
            }
            s[pos] = 'x';
        }
    }
    const char *escapes[] = {"\\\"ok\"", "\\u00e9\"", "\\ud83c\\udf0a\"", "\\udc00\"", "\\u0000\""};
    for (size_t j = 0; j < sizeof escapes / sizeof *escapes; ++j) {
        for (size_t i = 0; i < 32; ++i) {
            size_t n = i + strlen(escapes[j]);
            char *s = end - n;
            memset(s, ' ', i);
            memcpy(s + i, escapes[j], n - i);
            int a = 0, b = 0;
            size_t want = scalar(s, n, &a);
            assert(json_string(s, 0, n, &b) == want && a == b);
        }
    }
}

static void counters(void) {
    vx_map *fields = vx_dict_new();
    vx_ensure_bytes(fields, "n", 1);
    vx_ensure_bytes(fields, "p", 1);
    const char *key = vx_copy("data", 4);
    // Each width with a short tail and a second case where another field
    // follows the delimiter. Check unselected offsets and output capacity.
    for (unsigned digits = 1; digits <= 20; ++digits) {
        char number[32];
        memset(number, '7', digits);
        number[digits] = 0;
        if (digits == 20) strcpy(number, "18446744073709551615");
        for (unsigned pad = 0; pad <= 16; ++pad) {
            const char *suffixes[] = {"", ".0", "E-2", "e+0", "0e1"};
            for (size_t k = 0; k < sizeof suffixes / sizeof *suffixes; ++k) {
                char doc[256];
                int n = snprintf(doc, sizeof doc,
                    "{\"data\":[{\"n\":false,\"p\":4,\"n\":%*s%s%s%s}]}",
                    (int)pad, "", number, suffixes[k], pad & 1 ? ",\"x\":987654321" : "");
                const char *input = vx_copy(doc, n);
                uint64_t out[] = {42, 42, 42};
                uint64_t count = vx_json_numeric_rows(input, key, 1, fields, out, 2);
                if (!k) {
                    assert(count == 2 && out[0] == strtoull(number, NULL, 10));
                    assert(out[1] == (size_t)(strchr(doc, '4') - doc));
                } else {
                    assert(!count && !out[0] && !out[1]);
                }
                assert(out[2] == 42 && !fields->entries[0].value && !fields->entries[1].value);
                vx_release(input);
            }
        }
    }
    vx_release(key);
    vx_dict_free(fields);
}

int main(void) {
    size_t page = sysconf(_SC_PAGESIZE);
    char *buf = mmap(NULL, 2*page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(buf != MAP_FAILED && !mprotect(buf + page, page, PROT_NONE));
    strings(buf + page);
    assert(!munmap(buf, 2*page));
    counters();
}
