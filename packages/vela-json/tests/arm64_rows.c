// Compare the Apple Silicon record kernel with a C model of the Vela code.
// The kernel also calls the model where it would call the Vela body. Each
// buffer ends at an unreadable page. An index that stops a Vela program
// jumps back here, and must do so in both versions or in neither.
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef uint64_t u64;
typedef struct { u64 count, capacity; const u64 *data; } Vector;
u64 kernel_repeats(const char *, const char *, u64, u64, const Vector *, u64 *, u64 *, u64 *);

static jmp_buf stopped;
static u64 row_calls, table_calls;
#define LEN(p) (((const u64 *)(p))[-1])

static unsigned at(const char *s, u64 i) {
    if (i >= LEN(s)) longjmp(stopped, 1);
    return (unsigned char)s[i];
}
static u64 word(const char *s, u64 i) {
    u64 w;
    if (LEN(s) < 8 || i > LEN(s) - 8) longjmp(stopped, 1);
    memcpy(&w, s + i, 8);
    return w;
}
static u64 planned(const Vector *plan, u64 i) {
    if (i >= plan->count) longjmp(stopped, 1);
    return plan->data[i];
}
static void put(u64 *p, u64 i, u64 v) {
    if (i >= LEN(p)) longjmp(stopped, 1);
    p[i] = v;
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
    return scan(doc, start, (int)depth);
}

// portableRepeat and portableRepeats from portable.vel.
u64 body_repeat(const char *doc, const char *data, u64 start, u64 count, const Vector *plan, u64 *row) {
    u64 i = start, slot = 0;
    ++row_calls;
    while (slot < plan->count) {
        u64 descriptor = planned(plan, slot++), width = descriptor & 255;
        if (width + 8 > LEN(doc) - i) return 0;
        u64 head = word(data, i);
        if (width <= 6) {
            if (head << ((8 * (8 - width)) & 63) != (descriptor & ~65535ull)) return 0;
        } else {
            if (width == 7) head <<= 8;
            if (head != planned(plan, slot++)) return 0;
            if (width > 8 && word(data, i + width - 8) != planned(plan, slot++)) return 0;
            if (width > 16 && word(data, i + 8) != planned(plan, slot++)) return 0;
        }
        i += width;
        u64 column = (descriptor >> 8 & 255) - 1;
        unsigned c = at(doc, i);
        if (digit(c)) {
            u64 end = digits(doc, i), value = 0;
            if (c == '0' && end != i + 1) return 0;
            if (column < count) {
                if (end - i > 19) return 0;
                while (i < end) value = value * 10 + (doc[i++] - '0');
                put(row, column, value);
                continue;
            }
            if (column < LEN(row)) row[column] = i;
            if (!(i = number(doc, i))) return 0;
        } else {
            if (column < count) return 0;
            if (column < LEN(row)) row[column] = i;
            if (!(i = scan(doc, i, 3))) return 0;
        }
    }
    i = skip(doc, i);
    return i < LEN(doc) && doc[i] == '}' ? i + 1 : 0;
}
static u64 repeats(const char *doc, const char *data, u64 start, u64 count, const Vector *plan, u64 *row, u64 *out, u64 *cursor) {
    u64 i = start, done = 0;
    for (;;) {
        if (!LEN(cursor)) longjmp(stopped, 1);
        u64 base = cursor[0], n = LEN(row);
        if (base > LEN(out) || n > LEN(out) - base) return done;
        u64 end = body_repeat(doc, data, i, count, plan, row);
        if (!end) {
            memset(row, 0, n * 8);
            return done;
        }
        memcpy(out + base, row, n * 8);
        cursor[0] = base + n;
        done = end;
        i = skip(doc, end);
        if (i >= LEN(doc) || doc[i] != ',') return done;
        i = skip(doc, i + 1);
        if (i >= LEN(doc) || doc[i] != '{') return done;
    }
}
u64 body_repeats(const char *doc, const char *data, u64 start, u64 count, const Vector *plan, u64 *row, u64 *out, u64 *cursor) {
    ++table_calls;
    return repeats(doc, data, start, count, plan, row, out, cursor);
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

enum { FIELDS = 34, TEXT = 48000 };
static char text[TEXT + 40000], prefix[FIELDS][32];
static int kind[FIELDS];

static int value(char *p, int k) {
    static const char *numbers[] = {"0", "-0", "1.5", "0.25", "-3e7", "12E+3", "1e-9", "123456789.123456789012345678901234", "98765432109876543210987", "-7"};
    static const char *bad[] = {"01", "1.", "1e", "-", "+1", ".5", "tru", "nul", "falsy", "True", "\"a\tb\"", "\"\\q\"", "\"\\u0000\"", "\"\\ud800\"", "\"\\udc00 \"", "\"\\u12g4\"", "12:", "1;", "\"", "[1,]", "{\"a\"}", "", "1 2"};
    static const char *nested[] = {"[]", "{}", "[1,{\"a\":[null]}]", "{\"id\": \"}\", \"b\":-1}", "[\"]\",\"\\\"\"]"};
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
        if (rnd(40)) return sprintf(p, "%s", nested[rnd(5)]);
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

int main(int argc, char **argv) {
    struct sigaction action = {.sa_sigaction = crash, .sa_flags = SA_SIGINFO};
    int signals[] = {SIGSEGV, SIGBUS, SIGTRAP, SIGILL};
    for (int i = 0; i < 4; ++i) sigaction(signals[i], &action, NULL);
    u64 rounds = argc > 1 ? strtoull(argv[1], NULL, 10) : 1000, rows = 0, refused = 0, slow = 0, traps = 0;
    page = sysconf(_SC_PAGESIZE);
    char *docs = region(8), *plans = region(4), *rowend = region(1), *outs = region(24), *cursors = region(1);
    static u64 want_out[40000], want_row[600];
    for (u64 round = 0; round < rounds; ++round) {
        current = round;
        kernel = 0;
        state = 0x9e3779b97f4a7c15ull * (round + 1);
        rnd(2);
        // A layout: the spelling of every gap and key stays the same.
        int fields = rnd(10) ? 1 + rnd(12) : 1 + rnd(FIELDS);
        int mode = rnd(6), columns = 1 + rnd(4);
        const char *gaps[] = {"", "", " ", "\n  ", "\r\n\t"};
        const char *gap = gaps[rnd(5)], *colon = (const char *[]){":", ":", ": ", " : "}[rnd(4)];
        const char *close = rnd(3) ? "" : gap, *between = (const char *[]){",", ",", ",\n", " ,\n ", ", "}[rnd(5)];
        u64 column[FIELDS], count = rnd(columns + 1);
        static u64 plan_words[FIELDS * 4 + 8];
        u64 plan_size = 0;
        int next = 0;
        for (int f = 0; f < fields; ++f) {
            char key[40];
            int size = rnd(22 - (int)strlen(gap) - (int)strlen(colon));
            for (int i = 0; i < size; ++i) key[i] = 'a' + rnd(26);
            key[size] = 0;
            int width = snprintf(prefix[f], 32, "%c%s\"%s\"%s", f ? ',' : '{', gap, key, colon);
            column[f] = next < columns && (rnd(2) || fields - f <= columns - next) ? ++next : 0;
            int required = column[f] && column[f] <= count;
            kind[f] = required ? rnd(2) : rnd(mode == 5 ? 8 : 7);
            char pad[40] = {0};
            memcpy(pad, prefix[f], width);
            u64 head, tail, middle, descriptor = width | column[f] << 8;
            memcpy(&head, pad, 8);
            memcpy(&middle, pad + 8, 8);
            if (width < 8) head <<= 8 * (8 - width);
            if (width <= 6) plan_words[plan_size++] = descriptor | head;
            else { plan_words[plan_size++] = descriptor; plan_words[plan_size++] = head; }
            if (width > 8) { memcpy(&tail, pad + width - 8, 8); plan_words[plan_size++] = tail; }
            if (width > 16) plan_words[plan_size++] = middle;
        }
        // Records, sometimes with a value of another kind or a bad one.
        int n = rnd(3), total = 1 + rnd(rnd(8) ? 40 : 400);
        u64 start = n;
        memset(text, ' ', n);
        int odd = mode == 0 ? 0 : 1 + rnd(400);
        for (int r = 0; r < total && n < TEXT; ++r) {
            if (r) n += sprintf(text + n, "%s", odd && !rnd(odd * 4) ? "  ,\t" : between);
            for (int f = 0; f < fields; ++f) {
                n += sprintf(text + n, "%s", prefix[f]);
                int k = odd && !rnd(odd) ? rnd(9) : kind[f];
                n += value(text + n, k);
            }
            n += sprintf(text + n, "%s}", close);
        }
        n += sprintf(text + n, "%s", (const char *[]){"]", "", ",", "]}", ",{"}[rnd(5)]);
        if (mode > 2) for (int k = rnd(4); k && n; --k) {
            int i = rnd(n);
            if (rnd(2)) text[i] = "\",:{}[]0-.eE\\ \n\x01\xff"[rnd(18)];
            else n = i;
        }
        u64 rowlen = columns, outlen = rnd(4) ? (u64)total * columns : rnd((u64)total * columns + 2), base = rnd(4) ? 0 : rnd(outlen + 1);
        // Arguments that portableRecords would never pass.
        u64 data_offset = 0, cursor_size = 1, hostile = mode == 4 ? rnd(12) : 99;
        if (hostile == 0) start = rnd(2) ? n + rnd(40) : ~rnd(rnd(2) ? 200 : 1ull << 40);
        if (hostile == 1) rowlen = rnd(columns + 1);
        if (hostile == 2) count = rnd(2) ? ~rnd(4) : rnd(300);
        if (hostile == 3) base = rnd(2) ? outlen + 1 + rnd(9) : ~rnd(1000);
        if (hostile == 4) plan_size = rnd(plan_size + 1);
        if (hostile == 5) plan_words[rnd(plan_size)] ^= 1ull << rnd(64);
        if (hostile == 6) plan_words[rnd(plan_size)] = rnd(2) ? ~0ull : rnd(1 << 16);
        if (hostile == 7) for (u64 i = 0; i < plan_size; ++i) plan_words[i] = rnd(2) ? rnd(1 << 16) : state * 977;
        if (hostile == 8) data_offset = 8;
        if (hostile == 9) cursor_size = 0;
        if (hostile == 10) rowlen = 33 + rnd(300), outlen = rnd(30000);
        if (hostile == 11) start = rnd(n + 1);

        char *doc = docs - n;
        ((u64 *)doc)[-1] = n;
        memcpy(doc, text, n);
        Vector plan = {plan_size, plan_size, (const u64 *)plans - plan_size};
        memcpy((u64 *)plans - plan_size, plan_words, plan_size * 8);
        u64 *row = words(rowend, rowlen), *out = words(outs, outlen), *cursor = words(cursors, cursor_size);
        static char second[256];
        const char *data = doc;
        if (data_offset) {
            // Another object with the same length would be a different text.
            *(u64 *)second = 200;
            memcpy(second + 8, text, 200);
            data = second + 8;
        }
        u64 want_end = 0, got_end = 0, want_cursor = 0;
        volatile int want_stop = 1, got_stop = 1;
        for (int pass = 0; pass < 2; ++pass) {
            kernel = pass;
            for (u64 i = 0; i < rowlen; ++i) row[i] = 5 * (round & 1);
            for (u64 i = 0; i < outlen; ++i) out[i] = ~i;
            if (cursor_size) cursor[0] = base;
            if (!pass) {
                if (!setjmp(stopped)) { want_end = repeats(doc, data, start, count, &plan, row, out, cursor); want_stop = 0; }
                memcpy(want_out, out, outlen * 8);
                memcpy(want_row, row, rowlen * 8);
                if (cursor_size) want_cursor = cursor[0];
            } else {
                row_calls = table_calls = 0;
                if (!setjmp(stopped)) { got_end = kernel_repeats(doc, data, start, count, &plan, row, out, cursor); got_stop = 0; }
                refused += table_calls;
                if (!table_calls) slow += row_calls;
            }
        }
        traps += want_stop;
        int same = want_stop == got_stop;
        if (same && !want_stop)
            same = want_end == got_end && want_cursor == cursor[0] && !memcmp(want_out, out, outlen * 8) && !memcmp(want_row, row, rowlen * 8);
        if (!same) {
            fprintf(stderr, "round %llu: end %llu and %llu, cursor %llu and %llu, stop %d and %d, count %llu, hostile %llu\n%.*s\n",
                round, want_end, got_end, want_cursor, cursor_size ? cursor[0] : 0, want_stop, got_stop, count, hostile, n, text);
            return 1;
        }
        if (!want_stop && rowlen) rows += (want_cursor - base) / rowlen;
    }
    printf("%llu rows, %llu through the single-row body, %llu calls refused, %llu stops\n", rows, slow, refused, traps);
}
