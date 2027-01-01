// Compare the Apple Silicon integer code with a byte-at-a-time model. The
// text ends at an unreadable page, and starts right after one as well.
// arm64_numbers.py assembles the kernels and supplies the entry points.
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef struct { uint64_t a, b; } Pair;
typedef struct { uint64_t value, used, outcome; } Read;
Pair kernel_digits(const char *, uint64_t, uint64_t);
Pair kernel_fixed(const char *, uint64_t);
uint64_t kernel_number_end(const char *, uint64_t);
// Outcome 0 is a value, 1 the exact reader.
Read macro_integer(const char *);
Read macro_bytes(const char *, const char *);
uint64_t macro_stop(uint64_t);

static char *low, *high;
static uint64_t checks;

static int digit(unsigned char c) { return c >= '0' && c <= '9'; }

static Pair digits(const char *s, uint64_t n, uint64_t i, uint64_t seed) {
    while (i < n && digit(s[i])) seed = seed * 10 + (s[i++] - '0');
    return (Pair){seed, i};
}

static Pair fixed(const char *s, uint64_t n, uint64_t start) {
    const Pair none = {0, 0};
    uint64_t i = start, v = 0, places = 0;
    while (i < n && digit(s[i])) ++i;
    uint64_t whole = i - start;
    if (!whole || whole > 19 || (whole > 1 && s[start] == '0')) return none;
    if (i < n && s[i] == '.') {
        uint64_t point = i++;
        while (i < n && digit(s[i])) ++i;
        places = i - point - 1;
        if (!places || whole + places > 19) return none;
    }
    if (i < n && (s[i] | 32) == 'e') return none;
    for (uint64_t j = start; j < i; ++j) if (s[j] != '.') v = v * 10 + (s[j] - '0');
    return (Pair){v, (i - start) << 8 | places};
}

static uint64_t number_end(const char *s, uint64_t n, uint64_t i) {
    if (i < n && s[i] == '-') ++i;
    if (i >= n || !digit(s[i])) return 0;
    if (s[i] == '0') ++i;
    else while (i < n && digit(s[i])) ++i;
    if (i < n && s[i] == '.') {
        uint64_t first = ++i;
        while (i < n && digit(s[i])) ++i;
        if (i == first) return 0;
    }
    if (i < n && (s[i] | 32) == 'e') {
        ++i;
        if (i < n && (s[i] == '+' || s[i] == '-')) ++i;
        uint64_t first = i;
        while (i < n && digit(s[i])) ++i;
        if (i == first) return 0;
    }
    return i;
}

static Read integer(const char *s, uint64_t n) {
    Pair run = digits(s, n, 0, 0);
    if (!run.b || run.b > 19 || (run.b > 1 && s[0] == '0')) return (Read){0, 0, 1};
    return (Read){run.a, run.b, 0};
}

static void fail(const char *what, const char *s, uint64_t n, uint64_t start) {
    fprintf(stderr, "%s differs at %llu of %llu: ", what, (unsigned long long)start, (unsigned long long)n);
    for (uint64_t i = 0; i < n; ++i) fprintf(stderr, "%02x ", (unsigned char)s[i]);
    fputc('\n', stderr);
    exit(1);
}

// The length word sits before the text, as in every Vela string. It is
// part of the readable page except for texts that fill the whole page.
static void check(const char *text, uint64_t n, uint64_t start) {
    char *s = high - n;
    static const uint64_t seeds[] = {0, 1, 1844674407370955161u, ~0ull};
    memmove(s, text, n);
    memcpy(s - 8, &n, 8);
    for (int k = 0; k < 4; ++k) {
        Pair want = digits(s, n, start, seeds[k]), got = kernel_digits(s, start, seeds[k]);
        if (got.a != want.a || got.b != want.b) fail("portableDigits", s, n, start);
    }
    Pair want = fixed(s, n, start), got = kernel_fixed(s, start);
    if (got.a != want.a || got.b != want.b) fail("portableFixed", s, n, start);
    if (kernel_number_end(s, start) != number_end(s, n, start)) fail("numberEnd", s, n, start);
    checks += 6;
    if (start >= n) return;
    Read whole = integer(s + start, n - start), bytes = macro_bytes(s + start, s + n);
    if (bytes.outcome != whole.outcome || (!whole.outcome && memcmp(&bytes, &whole, sizeof whole)))
        fail("njson_integer_bytes", s, n, start);
    // The word macros require 20 readable bytes and a digit at the cursor.
    // They may also leave a number followed by ':' to '?' to the caller.
    if (n - start < 20 || !digit(s[start])) return;
    Read words = macro_integer(s + start);
    uint64_t stop = digits(s, n, start, 0).b;
    int odd = stop < n && s[stop] >= ':' && s[stop] <= '?';
    if (words.outcome != whole.outcome && !(odd && words.outcome)) fail("njson_integer", s, n, start);
    if (!words.outcome && memcmp(&words, &whole, sizeof whole)) fail("njson_integer", s, n, start);
    checks += 2;
}

static uint64_t state = 20270101;
static uint64_t rnd(uint64_t n) {
    state ^= state << 13; state ^= state >> 7; state ^= state << 17;
    return (state >> 11) % n;
}

int main(void) {
    size_t page = sysconf(_SC_PAGESIZE);
    low = mmap(NULL, 3 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(low != MAP_FAILED && !mprotect(low, page, PROT_NONE) && !mprotect(low + 2 * page, page, PROT_NONE));
    low += page;
    high = low + page;
    char text[256];
    // Every digit count with every byte after it, at every distance from
    // the end of the page. The tail is digits, which a scan must not use.
    for (int count = 0; count <= 40; ++count)
        for (int first = 0; first < 10; first += count % 3 ? 9 : 1)
            for (int c = 0; c < 256; ++c)
                for (int tail = 0; tail <= (c % 16 == 14 || c == ',' ? 40 : 2); ++tail) {
                    for (int i = 0; i < count; ++i) text[i] = '0' + (i ? (i * 7 + first) % 10 : first);
                    text[count] = c;
                    for (int i = 0; i < tail; ++i) text[count + 1 + i] = '1' + i % 9;
                    check(text, count + 1 + tail, 0);
                }
    // The same runs without anything after them.
    for (int count = 0; count <= 64; ++count)
        for (int start = 0; start <= count + 1; ++start) {
            memset(text, '9', count);
            check(text, count, start);
            check(text, count, ~0ull - start);
        }
    // Each pair of lengths around a point, then an exponent or delimiter.
    for (int whole = 0; whole <= 21; ++whole)
        for (int places = 0; places <= 21; ++places)
            for (const char *end = ",eE.:/ 0-"; *end; ++end)
                for (int tail = 0; tail <= 24; ++tail)
                    for (int lead = 0; lead < 2; ++lead) {
                        int n = 0;
                        for (int i = 0; i < whole; ++i) text[n++] = '0' + (i || !lead ? (i * 3 + 1) % 10 : 0);
                        text[n++] = '.';
                        for (int i = 0; i < places; ++i) text[n++] = '0' + (i * 7 + lead) % 10;
                        text[n++] = *end;
                        for (int i = 0; i < tail; ++i) text[n++] = i ? '0' + i % 10 : "+-1e"[places & 3];
                        check(text, n, 0);
                    }
    // Random text from the bytes that matter, from every start.
    for (int round = 0; round < 400000; ++round) {
        static const char bytes[] = "0123456789012345678901234567890123456789.,-+eE :?/}]\n\x80\xff";
        int n = rnd(64), cut = 20 + rnd(sizeof bytes - 21);
        for (int i = 0; i < n; ++i) text[i] = bytes[rnd(rnd(4) ? cut : sizeof bytes - 1)];
        check(text, n, rnd(n + 2));
    }
    // A text in the first bytes of the page checks loads before the start.
    for (uint64_t n = 1; n <= 32; ++n) {
        memcpy(low, &n, 8);
        memset(low + 8, '7', n);
        low[8 + n] = '8';
        Pair got = kernel_digits(low + 8, 0, 0);
        assert(got.b == n && kernel_number_end(low + 8, 0) == n);
        assert((kernel_fixed(low + 8, 0).b != 0) == (n <= 19));
    }
    for (int c = 0; c < 256; ++c) {
        uint64_t stop = macro_stop(c);
        if (strchr("\t\n\r ,]}", c) && c) assert(!stop);
        if (c == '.' || c == 'e' || c == 'E') assert(stop);
    }
    printf("%llu checks\n", (unsigned long long)checks);
}
