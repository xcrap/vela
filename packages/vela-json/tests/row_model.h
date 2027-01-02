// A C model of the Vela code that reads one JSON value, random values, and
// buffers that end at an unreadable page. Shared by the row kernel tests.
// An index that stops a Vela program jumps back to the test.
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef uint64_t u64;

static jmp_buf stopped;
#define LEN(p) (((const u64 *)(p))[-1])

static unsigned at(const char *s, u64 i) {
    if (i >= LEN(s)) longjmp(stopped, 1);
    return (unsigned char)s[i];
}
static int digit(unsigned c) { return c - '0' <= 9; }
static u64 skip(const char *s, u64 i) {
    while (i < LEN(s) && (s[i] == ' ' || s[i] == '\t' || s[i] == '\n' || s[i] == '\r')) ++i;
    return i;
}
static u64 digits(const char *s, u64 i) {
    while (i < LEN(s) && digit((unsigned char)s[i])) ++i;
    return i;
}
static u64 hex(const char *s, u64 i) {
    u64 v = 0;
    if (i > LEN(s) || LEN(s) - i < 4) return 65536;
    for (int k = 0; k < 4; ++k) {
        int c = (unsigned char)s[i + k], d = c >= '0' && c <= '9' ? c - '0' : (c | 32) >= 'a' && (c | 32) <= 'f' ? (c | 32) - 'a' + 10 : -1;
        if (d < 0) return 65536;
        v = v * 16 + d;
    }
    return v;
}
static u64 string(const char *s, u64 i) {
    u64 n = LEN(s);
    for (++i; i < n;) {
        unsigned char c = s[i++];
        if (c == '"') return i;
        if (c < 32) return 0;
        if (c != '\\') continue;
        if (i >= n) return 0;
        c = s[i++];
        if (c != 'u') {
            if (!c || !strchr("\"\\/bfnrt", c)) return 0;
            continue;
        }
        u64 v = hex(s, i);
        i += 4;
        if (!v || v > 65535 || (v >= 0xdc00 && v < 0xe000)) return 0;
        if (v >= 0xd800 && v < 0xdc00) {
            if (i + 6 > n || s[i] != '\\' || s[i + 1] != 'u') return 0;
            v = hex(s, i + 2);
            if (v < 0xdc00 || v > 0xdfff) return 0;
            i += 6;
        }
    }
    return 0;
}
static u64 number(const char *s, u64 i) {
    u64 n = LEN(s), first;
    if (i < n && s[i] == '-') ++i;
    first = i;
    i = digits(s, i);
    if (i == first) return 0;
    if (s[first] == '0') i = first + 1;
    if (i < n && s[i] == '.') {
        first = ++i;
        if ((i = digits(s, i)) == first) return 0;
    }
    if (i < n && (s[i] | 32) == 'e') {
        ++i;
        if (i < n && (s[i] == '+' || s[i] == '-')) ++i;
        first = i;
        if ((i = digits(s, i)) == first) return 0;
    }
    return i;
}
static u64 scan(const char *s, u64 i, int depth) {
    u64 n = LEN(s);
    if (depth > 128 || i >= n) return 0;
    char c = s[i];
    if (c == '"') return string(s, i);
    const char *names[] = {"true", "false", "null"};
    for (int k = 0; k < 3; ++k) {
        u64 m = strlen(names[k]);
        if (c == names[k][0]) return n - i >= m && !memcmp(s + i, names[k], m) ? i + m : 0;
    }
    if (c != '[' && c != '{') return number(s, i);
    if (depth == 128) return 0;
    char close = c + 2;
    i = skip(s, i + 1);
    if (i < n && s[i] == close) return i + 1;
    while (i < n) {
        if (c == '{') {
            if (s[i] != '"' || !(i = string(s, i))) return 0;
            i = skip(s, i);
            if (i >= n || s[i] != ':') return 0;
            i = skip(s, i + 1);
        }
        if (!(i = scan(s, i, depth + 1))) return 0;
        i = skip(s, i);
        if (i >= n) return 0;
        if (s[i] == close) return i + 1;
        if (s[i] != ',') return 0;
        i = skip(s, i + 1);
    }
    return 0;
}

u64 body_scan(const char *doc, u64 start, u64 depth) {
    return scan(doc, start, depth > 128 ? 129 : (int)depth);
}

static u64 state;
static u64 rnd(u64 n) {
    state ^= state << 13; state ^= state >> 7; state ^= state << 17;
    return (state >> 11) % n;
}

static size_t page;
// A buffer of n bytes before an unreadable page, with its length below it.
static char *region(size_t pages) {
    char *p = mmap(NULL, (pages + 1) * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p == MAP_FAILED || mprotect(p + pages * page, page, PROT_NONE)) exit(2);
    return p + pages * page;
}
static u64 *words(char *end, u64 n) {
    u64 *p = (u64 *)end - n;
    p[-1] = n;
    return p;
}


static int value(char *p, int k);
// An array or object of other values, also nested ones, mostly below 10 KB.
static int nest(char *p, int depth, int items) {
    static const char *gaps[] = {"", "", "", " ", "\n  ", "                         "};
    int n = 0, object = rnd(2), size = rnd(items + 1);
#define INNER_GAP n += sprintf(p + n, "%s", gaps[rnd(6)])
    p[n++] = object ? '{' : '[';
    for (int i = 0; i < size && n < 400; ++i) {
        if (i) p[n++] = ',';
        INNER_GAP;
        if (object) { n += value(p + n, 2); INNER_GAP; p[n++] = ':'; INNER_GAP; }
        n += depth < 5 && !rnd(3) ? nest(p + n, depth + 1, items / 2 + 1) : value(p + n, rnd(7));
        INNER_GAP;
    }
    p[n++] = object ? '}' : ']';
    return n;
}

static int value(char *p, int k) {
    static const char *numbers[] = {"0", "-0", "1.5", "0.25", "-3e7", "12E+3", "1e-9", "123456789.123456789012345678901234", "98765432109876543210987", "-7"};
    static const char *bad[] = {"01", "1.", "1e", "-", "+1", ".5", "tru", "nul", "falsy", "True", "\"a\tb\"", "\"\\q\"", "\"\\u0000\"", "\"\\ud800\"", "\"\\udc00 \"", "\"\\u12g4\"", "12:", "1;", "\"", "[1,]", "{\"a\"}", "", "1 2"};
    static const char *nested[] = {"[]", "{}", "[1,{\"a\":[null]}]", "{\"id\": \"}\", \"b\":-1}", "[\"]\",\"\\\"\"]", "[ 1 , { \"a\" : [ ] } ]", "{ }", "[[[{\"a\":{\"b\":[\n{\"c\" : [\"\\\\\"]}\n]}}]]]"};
    static const char *escaped[] = {"\\n", "\\\"", "\\\\", "\\/", "\\u00e9", "\\uD83C\\udf0a", "\\b\\f\\r\\t", "\\uffFF", "\\ud7ff", "\\ue000", "\xc3\xa9", "\xf0\x9f\x9a\xa2"};
    int n = 0;
    switch (k) {
    case 0: case 1: { // integers, mostly of a usual length
        int size = rnd(8) ? 1 + rnd(k ? 10 : 4) : 1 + rnd(21);
        if (!rnd(12)) return sprintf(p, "%s", (const char *[]){"0", "18446744073709551615", "9999999999999999999", "9007199254740993", "10000000", "99999999"}[rnd(6)]);
        for (; n < size; ++n) p[n] = '0' + (n ? rnd(10) : 1 + rnd(9));
        return n;
    }
    case 2: case 3: case 4: { // strings: narrow, wide and mostly long
        int size = k == 2 ? 3 + rnd(6) : k == 3 ? rnd(40) : rnd(8) ? 24 + rnd(20) : rnd(400);
        p[n++] = '"';
        while (size-- > 0) {
            if (!rnd(400)) n += sprintf(p + n, "%s", escaped[rnd(12)]);
            else p[n++] = "abcdefghijklmnop :,{}[]0123456789!#"[rnd(35)];
        }
        p[n++] = '"';
        return n;
    }
    case 5: return sprintf(p, "%s", (const char *[]){"true", "false", "null"}[rnd(12) ? rnd(2) : 2]);
    case 6: return sprintf(p, "%s", numbers[rnd(10)]);
    case 7:
        if (rnd(3)) return nest(p, 0, rnd(8) ? 3 : 30);
        if (rnd(16)) return sprintf(p, "%s", nested[rnd(8)]);
        // Around the limit of 128 levels, of which the record leaves 125.
        size_t levels = 123 + rnd(5);
        memset(p, '[', levels);
        memset(p + levels, ']', levels);
        return 2 * levels;
    default: return sprintf(p, "%s", bad[rnd(23)]);
    }
}


static volatile u64 current;
static volatile int kernel;
static void crash(int signal, siginfo_t *info, void *context) {
    fprintf(stderr, "signal %d in round %llu, %s, address %p, pc %#llx\n", signal, current, kernel ? "kernel" : "model",
        info->si_addr, ((ucontext_t *)context)->uc_mcontext->__ss.__pc);
    _exit(3);
}

static void catch_crashes(void) {
    struct sigaction action = {.sa_sigaction = crash, .sa_flags = SA_SIGINFO};
    int signals[] = {SIGSEGV, SIGBUS, SIGTRAP, SIGILL};
    for (int i = 0; i < 4; ++i) sigaction(signals[i], &action, NULL);
    page = sysconf(_SC_PAGESIZE);
}
