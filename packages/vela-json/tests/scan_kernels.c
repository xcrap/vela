// Compare the whitespace kernel and the token window macros with scalar
// references. Texts end directly before an unreadable page.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

uint64_t kernel_skip(const uint8_t *text, uint64_t start);
// state holds pos, string, escape, scalar and bad. Return the words written.
uint64_t macro_window(const uint8_t *text, uint64_t length, uint32_t *out, uint64_t stop, uint64_t *state);

#define FAIL(...) do { fprintf(stderr, __VA_ARGS__); return 1; } while (0)

static int space(uint8_t c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r'; }

static uint64_t skip(const uint8_t *s, uint64_t n, uint64_t i) {
    while (i < n && space(s[i])) ++i;
    return i;
}

// The length word sits before the text, at any alignment.
static uint8_t *place(uint8_t *at, uint64_t n) {
    memcpy(at - 8, &n, 8);
    return at;
}

static void blank(uint8_t *s, size_t n, unsigned shift) {
    for (size_t i = 0; i < n; ++i) s[i] = " \n\t\r    "[(i + shift) % 8];
}

static int whitespace(uint8_t *end, uint8_t *middle) {
    // Every length, start, place of the first other byte, and byte value.
    for (size_t n = 0; n <= 80; ++n) {
        uint8_t *s = place(end - n, n);
        blank(s, n, n);
        for (size_t start = 0; start <= n + 2; ++start)
            if (kernel_skip(s, start) != (start < n ? n : start)) FAIL("blank %zu from %zu\n", n, start);
        for (size_t at = 0; at < n; ++at) {
            uint8_t old = s[at];
            for (unsigned c = 0; c < 256; ++c) {
                s[at] = (uint8_t)c;
                for (size_t start = 0; start <= at; ++start)
                    if (kernel_skip(s, start) != skip(s, n, start)) FAIL("length %zu start %zu byte %u at %zu\n", n, start, c, at);
            }
            s[at] = old;
        }
    }
    // Every alignment, with whitespace after the end that must not count.
    for (size_t shift = 0; shift < 16; ++shift) {
        for (size_t n = 0; n <= 80; ++n) {
            blank(middle, 256, shift);
            uint8_t *s = place(middle + 16 + shift, n);
            for (size_t at = 0; at <= n; ++at) {
                for (unsigned c = 0; c < 256; ++c) {
                    uint8_t old = s[at];
                    if (at < n) s[at] = (uint8_t)c;
                    if (kernel_skip(s, 0) != skip(s, n, 0)) FAIL("shift %zu length %zu byte %u at %zu\n", shift, n, c, at);
                    s[at] = old;
                }
            }
        }
    }
    // Runs that reach the 64-byte loop, followed by arbitrary bytes.
    for (size_t n = 81; n <= 600; n += 1 + n % 7) {
        uint8_t *s = place(end - n, n);
        for (size_t at = 0; at < n; at += 1 + at % 3) {
            for (unsigned k = 0; k < 12; ++k) {
                blank(s, n, k);
                for (size_t i = at; i < n; ++i) s[i] = (uint8_t)rand();
                s[at] = "x\0\x01\x08\x0b\x0c\x0e\x1f!\x7f\x80\xff"[k];
                size_t start = k % 2 ? 0 : (size_t)rand() % (at + 1);
                if (kernel_skip(s, start) != skip(s, n, start)) FAIL("long %zu at %zu case %u\n", n, at, k);
            }
        }
    }
    return 0;
}

static const char legal[] = "\"\"\"\\\\{}[]:,  \n\t10-9.eEtrufalsn";

static uint8_t byte(int mode) {
    int any = legal[rand() % (int)(sizeof legal - 1)];
    switch (mode) {
    case 0: return (uint8_t)any;
    case 1: return (uint8_t)(rand() % 12 ? 'a' + rand() % 3 : any);
    case 2: return (uint8_t)(rand() % 30 ? ' ' : legal[rand() % 9]);
    case 3: return (uint8_t)(rand() % 200 ? any : rand());
    case 4: return (uint8_t)(rand() % 3 ? '\\' : "\"ab, "[rand() % 5]);
    default: return (uint8_t)"[,]:{}"[rand() % 6];
    }
}

static int windows(uint8_t *first, uint8_t *end, int rounds) {
    static uint32_t want[1024], got[2048];
    for (int r = 0; r < rounds; ++r) {
        size_t n = r < 3000 ? 64 + (size_t)r % 300 : 64 + (size_t)rand() % 700;
        uint8_t *s = r % 7 ? end - n : first;
        int mode = rand() % 6;
        for (size_t i = 0; i < n; ++i) s[i] = byte(mode);
        if (rand() % 2) s[0] = '"';
        // Offsets up to the first byte that no document may have there.
        size_t used = 0, stop = n;
        int inside = 0, escaped = 0, run = 0, control = 0, visible = 0;
        for (size_t i = 0; i < n; ++i) {
            uint8_t c = s[i];
            if (inside) {
                if (c < 32) { control = 1; stop = i; break; }
                if (escaped) escaped = 0;
                else if (c == '\\') { escaped = 1; want[used++] = (uint32_t)i; }
                else if (c == '"') { inside = 0; want[used++] = (uint32_t)i; }
                continue;
            }
            int was = run;
            run = 0;
            if (space(c)) continue;
            if (c == '"') { inside = 1; want[used++] = (uint32_t)i; }
            else if (c && strchr("[]{}:,", c)) want[used++] = (uint32_t)i;
            else if (c && strchr("0123456789+-.Eaeflnrstu", c)) { if (!was) want[used++] = (uint32_t)i; run = 1; }
            else { stop = i; visible = !was; break; }
        }
        uint64_t state[5] = {0}, words = 0, step = r % 3 ? 1 + (uint64_t)rand() % 300 : n;
        while (state[0] < n) {
            uint64_t before = state[0], to = before + step < n ? before + step : n;
            words += macro_window(s, n, got + words, to, state);
            if (state[0] < to || state[0] <= before || state[0] > n) FAIL("window position in round %d\n", r);
        }
        size_t seen = 0;
        while (seen < words && got[seen] < stop) ++seen;
        if (seen != used || memcmp(got, want, 4 * used)) FAIL("window offsets in round %d, mode %d, length %zu\n", r, mode, n);
        if (stop == n && (words != used || state[4] || !state[1] != !inside)) FAIL("window state in round %d\n", r);
        if (control && !state[4]) FAIL("control byte missed in round %d\n", r);
        if (visible && (seen == words || got[seen] != stop)) FAIL("byte %u hidden in round %d\n", s[stop], r);
    }
    return 0;
}

int main(void) {
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    uint8_t *m = mmap(NULL, 3 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (m == MAP_FAILED || mprotect(m, page, PROT_NONE) || mprotect(m + 2 * page, page, PROT_NONE)) FAIL("no guard pages\n");
    static uint8_t middle[512];
    srand(1);
    if (whitespace(m + 2 * page, middle) || windows(m + page, m + 2 * page, 200000)) return 1;
    puts("ok");
    return 0;
}
