// An independent check of json.hashSpans and json.hashSpansBytes, written
// apart from hash_kernels.c. span_check.py links it with three programs: the
// kernel alone, whose calls of Vela bodies arrive in stub() below, and the
// compiled package with and without kernels.
//
// The kernel alone runs on a stack of its own. Before a call, every register
// it may not rely on holds noise, and the stack below holds noise or what the
// calls before have left there. Each way out is checked: a return, a jump to
// the Vela body, and a refusal by that body.
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/types.h>
#include <sys/uio.h>

typedef uint8_t u8;
typedef uint64_t u64;

enum { PAGE = 16384, TEXT = 24 * PAGE, WORDS = 1 << 14, STACK = 64 * PAGE, DEEP = 100000 };
enum { RETURNED, REFUSED, STOPPED, FAULT };

// x19 to x29, then d8 to d15, sp, x30 at the entrance, and what came back.
struct state { u64 x[11], d[8], sp, back; };
extern u64 invoke(const void *entry, const u64 *args, u8 *stack, const u64 *noise, struct state *before,
                  struct state *after);
extern const void *const kernel_table[2], *const k_table[2], *const v_table[2];
struct { u64 x[32], d[8]; } seen;

static u64 state_ = 1;
static u64 rnd(u64 n) {
    state_ += 0x9e3779b97f4a7c15;
    u64 z = state_;
    z = (z ^ z >> 30) * 0xbf58476d1ce4e5b9;
    z = (z ^ z >> 27) * 0x94d049bb133111eb;
    z ^= z >> 31;
    return n ? z % n : z;
}

static u8 *text_area, *view_area, *spans_area, *out_area, *stack_area, *stack_top;
u64 noise[512 + 128];
static u8 junk[2 * DEEP];

static u8 *guarded(u64 n) {
    u8 *p = mmap(NULL, n + 2 * PAGE, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (p == MAP_FAILED || mprotect(p + PAGE, n, PROT_READ | PROT_WRITE)) abort();
    return p + PAGE;
}

// ---- One case
struct call {
    int bytes, view;
    u64 size, used, words, seed, factor, sums;
    u8 *data;         // the text itself
    u64 argument;     // x0
    u64 *spans, *out;
} now;
static u64 first[2];
static u64 case_number, run_seed;
static const char *running = "";

static void show(void) {
    printf("%s: case %llu of seed %llu, %s%s, text of %llu, used %llu of %llu, seed %llx factor %llx, %llu sums\n", running,
           case_number, run_seed, now.bytes ? "bytes" : "string", now.view ? " as a view" : "", now.size, now.used, now.words,
           now.seed, now.factor, now.sums);
    for (u64 i = 0; i + 1 < now.used && i < 32 && i + 1 < now.words; i += 2)
        printf("  span %llu: %llu + %llu%s\n", i / 2, now.spans[i], now.spans[i + 1] >> 1, now.spans[i + 1] & 1 ? " escaped" : "");
}
static void failed(const char *what, u64 a, u64 b) {
    printf("FAILED %s: %llx, expected %llx\n", what, a, b);
    show();
    fflush(stdout);
    exit(1);
}

// ---- The reference
static int utf8(const u8 *s, u64 n) {
    for (u64 i = 0; i < n;) {
        unsigned c = s[i], more = c < 0x80 ? 0 : c < 0xe0 ? 1 : c < 0xf0 ? 2 : 3, low = more == 1 ? 0x80 : more == 2 ? 0x800 : 0x10000;
        if (!c || (c >= 0x80 && (c < 0xc2 || c > 0xf4)) || n - i <= more) return 0;
        unsigned v = more ? c & (0x3f >> more) : c;
        for (unsigned k = 1; k <= more; ++k) {
            if ((s[i + k] & 0xc0) != 0x80) return 0;
            v = v << 6 | (s[i + k] & 0x3f);
        }
        if (more && (v < low || v > 0x10ffff || (v >= 0xd800 && v < 0xe000))) return 0;
        i += more + 1;
    }
    return 1;
}
static int hex4(const u8 *s) {
    int v = 0;
    for (int i = 0; i < 4; ++i) {
        int c = s[i], d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 87 : c >= 'A' && c <= 'F' ? c - 55 : -1;
        if (d < 0) return -1;
        v = v * 16 + d;
    }
    return v;
}
// Decode into out, or return ~0 for an escape that JSON does not have.
static u64 decoded(const u8 *s, u64 n, u8 *out) {
    u64 used = 0;
    for (u64 i = 0; i < n; ++i) {
        if (s[i] != '\\') { out[used++] = s[i]; continue; }
        if (++i == n) return ~0ull;
        switch (s[i]) {
        case '"': case '\\': case '/': out[used++] = s[i]; continue;
        case 'b': out[used++] = 8; continue;
        case 'f': out[used++] = 12; continue;
        case 'n': out[used++] = 10; continue;
        case 'r': out[used++] = 13; continue;
        case 't': out[used++] = 9; continue;
        case 'u': break;
        default: return ~0ull;
        }
        int v = n - i > 4 ? hex4(s + i + 1) : -1;
        if (v < 0 || (v >= 0xdc00 && v < 0xe000)) return ~0ull;
        i += 4;
        if (v >= 0xd800 && v < 0xdc00) {
            int w = n - i > 6 && s[i + 1] == '\\' && s[i + 2] == 'u' ? hex4(s + i + 3) : -1;
            if (w < 0xdc00 || w > 0xdfff) return ~0ull;
            i += 6;
            v = 0x10000 + (v - 0xd800) * 1024 + w - 0xdc00;
        }
        if (v < 0x80) out[used++] = (u8)v;
        else {
            if (v < 0x800) out[used++] = (u8)(0xc0 + v / 64);
            else {
                if (v < 0x10000) out[used++] = (u8)(0xe0 + v / 4096);
                else { out[used++] = (u8)(0xf0 + v / 262144); out[used++] = (u8)(0x80 + v / 4096 % 64); }
                out[used++] = (u8)(0x80 + v / 64 % 64);
            }
            out[used++] = (u8)(0x80 + v % 64);
        }
    }
    return used;
}

// 0 = the sums are in result, 1 = refused. An escape that JSON does not have
// is outside of the contract. It counts as refused and sets loose.
static int loose;
static int reference(int bytes, const u8 *s, u64 size, const u64 *spans, u64 words, u64 used, u64 seed, u64 factor, u64 sums,
                     u64 *result) {
    static u8 room[TEXT + 16];
    u64 total = 0, length = 0;
    loose = 0;
    if (used > words || used & 1 || sums < 2) return 1;
    for (u64 i = 0; i < used; i += 2) {
        u64 at = spans[i], n = spans[i + 1] / 2, h = seed;
        if (at > size || n > size - at) return 1;
        const u8 *from = s + at;
        if (spans[i + 1] % 2) {
            if (bytes && !utf8(from, n)) return 1;
            n = decoded(from, n, room);
            if (n == ~0ull) { loose = 1; return 1; }
            from = room;
        }
        for (u64 k = 0; k < n; ++k) { h ^= from[k]; h *= factor; }
        total += h;
        length += n;
    }
    result[0] = total;
    result[1] = length;
    return 0;
}

// ---- Calls of Vela bodies by the kernel alone
static sigjmp_buf away;
static int live;
static struct state before, after;
static u64 tails, inner, decodes, returns, refusals;
static const u64 *wanted_args;

static void same_state(const struct state *got, const char *where) {
    for (int i = 0; i < 11; ++i)
        if (got->x[i] != before.x[i]) { printf("x%d ", 19 + i); failed(where, got->x[i], before.x[i]); }
    for (int i = 0; i < 8; ++i)
        if (got->d[i] != before.d[i]) { printf("d%d ", 8 + i); failed(where, got->d[i], before.d[i]); }
    if (got->sp != before.sp) failed(where, got->sp, before.sp);
}

u64 stub(u64 a0, u64 a1, u64 a2, u64 a3, u64 a4, u64 a5, u64 which) {
    if (seen.x[31] & 15) failed("stack alignment at a body", seen.x[31], 0);
    if (which == 2) {
        ++decodes;
        const u8 *s = (const u8 *)a0;
        u8 *out = (u8 *)a3;
        u64 size = ((u64 *)a0)[-1], room = ((u64 *)a3)[-1];
        if (a1 > a2 || a2 > size || a4 > room || a2 - a1 > room - a4) failed("arguments of the decoder", a2, size);
        static u8 result[TEXT];
        u64 n = decoded(s + a1, a2 - a1, result);
        if (n == ~0ull) siglongjmp(away, 1 + REFUSED);
        memcpy(out + a4, result, n);
        // What follows the result is scratch.
        for (u64 i = a4 + n; i < room && i < a4 + n + 300; ++i) out[i] = (u8)(i * 31 + 7);
        return a4 + n;
    }
    if (which != (u64)now.bytes) failed("the other body", which, (u64)now.bytes);
    if (seen.x[30] == before.back) {
        // A jump out of the kernel: nothing has happened yet.
        struct state at;
        ++tails;
        memcpy(at.x, seen.x + 19, sizeof at.x);
        memcpy(at.d, seen.d, sizeof at.d);
        at.sp = seen.x[31];
        same_state(&at, "at the jump to the body");
        u64 got[] = {a0, a1, a2, a3, a4, a5};
        for (int i = 0; i < 6; ++i) if (got[i] != wanted_args[i]) { printf("x%d ", i); failed("argument of the body", got[i], wanted_args[i]); }
        for (u64 i = 0; i < 2 && i < now.sums; ++i) if (now.out[i] != first[i]) failed("total at the jump to the body", now.out[i], first[i]);
    } else {
        ++inner;
        if (a0 != now.argument || a3 != now.seed || a4 != now.factor) failed("arguments of an inner call", a0, now.argument);
        if (a1 == (u64)now.spans || a5 == (u64)now.out) failed("an inner call got the caller's arrays", a1, a5);
    }
    u64 sums[2];
    u64 *out = (u64 *)a5;
    if (reference(now.bytes, now.data, now.size, (u64 *)a1, ((u64 *)a1)[-1], a2, a3, a4, out[-1], sums)) siglongjmp(away, 1 + REFUSED);
    out[0] += sums[0];
    out[1] += sums[1];
    return 0;
}

// ---- The compiled package. A failure of Vela writes a message and leaves.
static char said[400];
static u64 said_used;
static int exit_status;
ssize_t write(int fd, const void *p, size_t n) {
    (void)fd;
    size_t k = n < sizeof said - 1 - said_used ? n : sizeof said - 1 - said_used;
    memcpy(said + said_used, p, k);
    said_used += k;
    said[said_used] = 0;
    return (ssize_t)n;
}
ssize_t writev(int fd, const struct iovec *parts, int count) {
    ssize_t n = 0;
    for (int i = 0; i < count; ++i) n += write(fd, parts[i].iov_base, parts[i].iov_len);
    return n;
}
void _exit(int status) {
    if (!live) _Exit(status);
    exit_status = status;
    siglongjmp(away, 1 + STOPPED);
}

static void caught(int signal, siginfo_t *info, void *context) {
    (void)context;
    if (!live) { printf("signal %d outside of a call at %p\n", signal, info->si_addr); fflush(stdout); _Exit(3); }
    exit_status = signal;
    siglongjmp(away, 1 + FAULT);
}

static int run(const void *entry, u64 *value) {
    u64 args[8] = {now.argument, (u64)now.spans, now.used, now.seed, now.factor, (u64)now.out, rnd(0), rnd(0)};
    wanted_args = args;
    said_used = 0;
    said[0] = 0;
    exit_status = 0;
    int how = sigsetjmp(away, 1);
    if (!how) {
        live = 1;
        *value = invoke(entry, args, stack_top, noise + rnd(512), &before, &after);
        live = 0;
        same_state(&after, "after the call");
        return RETURNED;
    }
    live = 0;
    return how - 1;
}

// ---- Texts and spans
static u64 kinds[16];
static u64 piece(u8 *s, u64 room, int kind) {
    static const char *letters = "\"\\/bfnrt";
    char t[16];
    u64 n = 1;
    unsigned v;
    switch (kind) {
    case 0: t[0] = (char)(32 + rnd(95)); if (t[0] == '\\') t[0] = 'z'; break;
    case 1: t[0] = '\\'; t[1] = letters[rnd(8)]; n = 2; break;
    case 2: do v = (unsigned)rnd(rnd(2) ? 65536 : rnd(2) ? 300 : 2100); while (v >= 0xd800 && v < 0xe000);
        snprintf(t, 16, rnd(2) ? "\\u%04x" : "\\u%04X", v); n = 6; break;
    case 3: snprintf(t, 16, "\\u%04x\\u%04X", 0xd800 + (unsigned)rnd(1024), 0xdc00 + (unsigned)rnd(1024)); n = 12; break;
    case 4: n = 2 + rnd(3); memcpy(t, n == 2 ? "\xc3\xa9" : n == 3 ? "\xe4\xba\xac" : "\xf0\x9f\x8c\x8a", n); break;
    case 5: t[0] = (char)(1 + rnd(31)); break;
    case 6: t[0] = (char)rnd(256); break;                     // any byte
    case 7: t[0] = '\\'; t[1] = (char)rnd(256); n = 2; break; // any letter
    case 8: t[0] = 0; break;
    default: t[0] = '\\'; break;                              // cut off, if it is the last
    }
    if (n > room) { memset(s, 'e', room); return room; }
    memcpy(s, t, n);
    return n;
}
static u64 length_of(int mix) {
    static const int edges[] = {0, 1, 15, 16, 17, 31, 32, 33, 47, 48, 64, 65, 141, 142, 4079, 4080, 4081, 4096, 4097, 5000};
    switch (mix) {
    case 0: return rnd(17);
    case 1: return rnd(71);
    case 2: return (u64)edges[rnd(14)];
    case 3: return rnd(40) ? rnd(30) : (u64)edges[rnd(20)];
    case 4: return rnd(6) ? rnd(17) : rnd(5001);
    case 5: return 16 - rnd(2);
    case 6: return 17 + rnd(54);
    case 7: return rnd(3);
    case 8: return 2000 + rnd(3001);  // more than the decoded text has room for
    default: return rnd(9) ? rnd(40) : 60000 + rnd(12000);
    }
}
static u64 count_of(void) {
    static const u8 edges[] = {6, 7, 8, 9, 15, 16, 17, 31, 32, 33, 47, 48, 49, 63, 64, 65, 127, 128, 129};
    u64 k = rnd(20);
    return k < 8 ? edges[rnd(sizeof edges)] : k < 13 ? rnd(8) : k < 19 ? rnd(131) : rnd(700);
}

// Make one call in now. Its text, its spans and its totals end at a blocked
// page, or begin after one.
static int wild;
static void make(int count_given, int poison) {
    static u8 made[TEXT];
    static u64 list[WORDS];
    u64 count = count_given >= 0 ? (u64)count_given : count_of(), n = 0;
    int mix = (int)rnd(8), flavour = (int)rnd(12), place = (int)rnd(4), plain = (int)rnd(2);
    u64 limit = TEXT - 64 - 8;
    if (count <= 130 && !rnd(50)) mix = 8 + (int)rnd(2);
    if (count > 130) mix = (int)rnd(4) ? 1 : 3;
    now.bytes = (int)rnd(2);
    now.view = now.bytes && rnd(3);
    for (u64 i = 0; i < count; ++i) {
        u64 want = length_of(mix), from = n;
        int dense = (int)rnd(4), escaped = !plain && (rnd(3) == 0 || mix > 7);
        if (want > limit - n) want = 0;
        while (n - from < want) {
            int kind = 0;
            if (escaped && !rnd(dense ? 6 : 1)) kind = flavour < 5 ? 1 : flavour < 9 ? 1 + (int)rnd(3) : 1 + (int)(rnd(30) ? rnd(3) : 0);
            else if (!rnd(9)) kind = rnd(2) ? 4 : 5;
            else if (!escaped && !rnd(3)) kind = 6;
            if (escaped && flavour == 11 && !rnd(60)) kind = 6 + (int)rnd(4);
            n += piece(made + n, want - (n - from), kind);
        }
        list[2 * i] = from;
        list[2 * i + 1] = 2 * (n - from) + (u64)escaped;
        if (rnd(3) == 0 && n < limit - 30) for (u64 gap = rnd(20); gap; --gap) made[n++] = (u8)(rnd(2) ? '\\' : rnd(256));
    }
    if (rnd(3) == 0) for (u64 gap = rnd(40); gap && n < limit; --gap) made[n++] = (u8)rnd(256);
    // Cut escapes off at the end of a string, also of the last one in the text,
    // and put bad ones at any place.
    if (wild) for (u64 i = 0; i < count; ++i) {
        static const char *bad[] = {"\\", "\\u", "\\u0", "\\u00", "\\u00e", "\\ud83c", "\\ud83c\\", "\\ud83c\\u", "\\ud83c\\udf0",
                                    "\\x", "\\uzzzz", "\\udf0a", "\\N", "\\\xff", "\\ud83c\\n", "\\u12g4"};
        u64 from = list[2 * i], size = list[2 * i + 1] / 2;
        const char *t = bad[rnd(16)];
        u64 m = strlen(t);
        if (size >= m && (i + 1 == count || rnd(3))) {
            memcpy(made + from + (rnd(3) ? size - m : rnd(size - m + 1)), t, m);
            list[2 * i + 1] |= 1;
        }
        if (i + 1 == count && rnd(4)) n = from + size;
    }
    now.size = n;
    // The marks may stand on any plain string and the spans in any order.
    for (u64 i = 0; i < count; ++i) {
        if (place == 1) { u64 j = rnd(i + 1), a = list[2 * i], b = list[2 * i + 1]; list[2 * i] = list[2 * j]; list[2 * i + 1] = list[2 * j + 1]; list[2 * j] = a; list[2 * j + 1] = b; }
        if (place == 2 && i && !rnd(3)) { u64 j = rnd(i); list[2 * i] = list[2 * j]; list[2 * i + 1] = list[2 * j + 1]; }
        if (place == 3 && !rnd(3)) {
            // Any window of the text, without the mark.
            u64 from = rnd(n + 1), most = n - from;
            list[2 * i] = from;
            list[2 * i + 1] = 2 * (most < 71 || !rnd(20) ? rnd((most < 5000 ? most : 5000) + 1) : rnd(71));
        }
        if (!plain && !rnd(30) && !memchr(made + list[2 * i], '\\', list[2 * i + 1] / 2)) list[2 * i + 1] |= 1;
    }
    if (place == 1 && rnd(2)) for (u64 i = 0; i < count / 2; ++i) for (int w = 0; w < 2; ++w) {
        u64 t = list[2 * i + w]; list[2 * i + w] = list[2 * (count - 1 - i) + w]; list[2 * (count - 1 - i) + w] = t; }
    now.used = 2 * count;
    now.sums = 2 + (rnd(4) ? 0 : rnd(3));
    int spare = rnd(3) ? 0 : (int)rnd(40);
    now.words = now.used + (u64)spare;
    if (poison) {
        u64 i = count ? rnd(count) : 0;
        switch (rnd(count ? 14 : 3)) {
        case 0: now.sums = rnd(2); break;
        case 1: now.used += 1; if (rnd(2)) now.words = now.used + rnd(9); break;
        case 2: now.words = now.used; now.used += 2 * (1 + rnd(rnd(2) ? 3 : 1ull << 60)); break;
        case 3: list[2 * i] = n + 1 + rnd(3); break;
        case 4: list[2 * i] += 1ull << 32; break;
        case 5: list[2 * i + 1] += 1ull << 33; break;
        case 6: list[2 * i] = ~rnd(40); break;
        case 7: list[2 * i + 1] = ~rnd(4); break;
        case 8: list[2 * i + 1] = 2 * (n - list[2 * i]) + 2 + rnd(2); break;
        case 9: list[2 * i] = n; list[2 * i + 1] = 2 + rnd(40); break;
        case 10: list[2 * i] = ~0ull - 7; list[2 * i + 1] = 16 + rnd(2); break;   // the end wraps into the text
        case 11: list[2 * i] = 1ull << 63; list[2 * i + 1] = rnd(3); break;
        case 12: if (now.used) { now.used = ~0ull - rnd(8); } break;
        default: {  // a start behind the end, as from two offsets in the wrong order
            u64 a = rnd(n + 1), b = rnd(a + 1); list[2 * i] = a; list[2 * i + 1] = 2 * (b - a) + rnd(2);
        } }
    }
    static const u64 seeds[] = {14695981039346656037ull, 0, 1, ~0ull, 128, 127, 1ull << 63, 255};
    static const u64 factors[] = {1099511628211ull, 1, 3, ~0ull, 0x93, 255, 129, (1ull << 63) + 1};
    now.seed = rnd(4) ? rnd(0) : seeds[rnd(8)];
    now.factor = rnd(3) == 0 ? factors[rnd(8)] : rnd(0) | (rnd(25) ? 1 : 0);
    if (!rnd(60)) now.factor &= ~0ull << rnd(20);

    // Noise around each object, the length in front of it.
    int high = rnd(3) != 0;
    u64 head = now.view ? 0 : 8;
    now.data = high ? text_area + TEXT - n : text_area + head;
    u8 *low = now.data - text_area > 72 ? now.data - 72 : text_area;
    memset(low, rnd(2) ? '\\' : 0xff, (u64)(now.data - low));
    if (!high) memset(now.data + n, rnd(2) ? '\\' : 'n', 64);
    memcpy(now.data, made, n);
    if (now.view) {
        // The length, then the address and the array that owns the data.
        u64 *d = (u64 *)(view_area + PAGE) - 3;
        d[0] = n;
        d[1] = d[2] = (u64)now.data;
        now.argument = (u64)(d + 1) | 1ull << 63;
    } else {
        memcpy(now.data - 8, &n, 8);
        now.argument = (u64)now.data;
    }
    u64 written = 2 * count;
    u64 *end = (u64 *)(spans_area + 8 * WORDS);
    u64 room = now.words > written ? now.words : written;
    // An array shorter than the spans that were made for it ends at the page.
    now.spans = rnd(3) ? end - room : (u64 *)spans_area + 1 + rnd(3);
    if (now.spans > (u64 *)spans_area + 20) for (int i = 2; i < 20; ++i) now.spans[-i] = rnd(0);
    for (u64 i = 0; i < room + 20 && now.spans + i < end; ++i) now.spans[i] = i < written ? list[i] : rnd(4) ? rnd(0) : rnd(50);
    now.spans[-1] = now.words;
    now.out = (u64 *)(out_area + PAGE) - now.sums;
    now.out[-1] = now.sums;
    for (u64 i = 0; i < now.sums; ++i) now.out[i] = rnd(2) ? rnd(0) : ~rnd(100);
    for (int i = 0; i < 2; ++i) first[i] = (u64)i < now.sums ? now.out[i] : 0;
}

static u64 copy_spans[WORDS], copy_out[8];
static u8 copy_text[TEXT];
static void keep(void) {
    memcpy(copy_spans, now.spans - 1, 8 * (now.words + 1 < WORDS ? now.words + 1 : 1));
    memcpy(copy_out, now.out - 1, 8 * (now.sums + 1));
    memcpy(copy_text, now.data, now.size);
}
static void judge(int got, int want, const u64 *sums) {
    if (got == FAULT) failed("fault by signal", (u64)exit_status, 0);
    if (got != want) failed("outcome", (u64)got, (u64)want);
    if (memcmp(copy_spans, now.spans - 1, 8 * (now.words + 1 < WORDS ? now.words + 1 : 1))) failed("the spans changed", 0, 0);
    if (memcmp(copy_text, now.data, now.size)) failed("the text changed", 0, 0);
    if (now.out[-1] != now.sums) failed("the length of the totals", now.out[-1], now.sums);
    for (u64 i = 0; i < now.sums; ++i) {
        u64 expected = copy_out[i + 1] + (want == RETURNED && i < 2 ? sums[i] : 0);
        if (now.out[i] != expected) { printf("out[%llu] ", i); failed("total", now.out[i], expected); }
    }
}

// Everything above the stack pointer belongs to the caller.
static void dirty(int how) {
    if (how == 0) return;
    if (how < 3) memset(stack_top - DEEP, how == 1 ? 0xff : 0, DEEP);
    else memcpy(stack_top - DEEP, junk + rnd(DEEP), DEEP);
}

// A valid call goes to the body as a whole for these reasons only: up to
// seven strings with \u, or bytes with an escape next to a byte that is not
// ASCII, and for more strings a short text or an even factor.
static int reason(void) {
    if (now.used >= 16) return now.size < 16 || !(now.factor & 1);
    if (!LOOP) return 1;
    for (u64 i = 0; i < now.used; i += 2) {
        const u8 *s = now.data + now.spans[i];
        if (!(now.spans[i + 1] & 1)) continue;
        for (u64 k = 0, n = now.spans[i + 1] / 2; k < n; ++k) {
            if (now.bytes && (!s[k] || s[k] > 127)) return 1;
            if (s[k] == '\\' && s[++k] == 'u') return 1;
        }
    }
    return 0;
}
static u64 counts[131];
static void alone(int count, int poison, int how) {
    u64 sums[2], value = 0;
    running = "kernel alone";
    make(count, poison);
    keep();
    int want = reference(now.bytes, now.data, now.size, now.spans, now.words, now.used, now.seed, now.factor, now.sums, sums);
    dirty(how);
    u64 above[8];
    memcpy(above, stack_top, sizeof above);
    u64 t = tails, n = inner + decodes;
    int got = run(kernel_table[now.bytes], &value);
    judge(got, want, sums);
    if (memcmp(above, stack_top, sizeof above)) failed("the stack of the caller", 0, 0);
    got == RETURNED ? ++returns : ++refusals;
    if (got == RETURNED && now.used <= 260) ++counts[now.used / 2];
    // Which way did it take?
    int way = got == REFUSED ? (tails > t ? now.used <= 14 ? 4 : 6 : 5) : tails > t ? 3 : inner + decodes > n ? 2 : now.used <= 14 ? 0 : 1;
    if (got == RETURNED && (way == 3) != reason()) failed(way == 3 ? "the body without a reason" : "the body was left out", (u64)way, 0);
    ++kinds[way];
}

// Compare the compiled kernel with the compiled body and the reference.
static u64 both, both_refused, both_loose, loose_differs, other_fault;
static void compiled(int count, int poison) {
    u64 sums[2], value = 0;
    running = "compiled kernel";
    make(count, poison);
    keep();
    int want = reference(now.bytes, now.data, now.size, now.spans, now.words, now.used, now.seed, now.factor, now.sums, sums);
    int outside = loose;
    static u64 saved[8];
    memcpy(saved, now.out, 8 * now.sums);
    dirty((int)rnd(4));
    int v = run(v_table[now.bytes], &value), v_status = exit_status;
    static char v_said[400];
    memcpy(v_said, said, sizeof said);
    static u64 v_out[8];
    memcpy(v_out, now.out, 8 * now.sums);
    if (!outside) { running = "Vela body"; judge(v == STOPPED ? REFUSED : v, want, sums); running = "compiled kernel"; }
    memcpy(now.out, saved, 8 * now.sums);
    dirty((int)rnd(4));
    int k = run(k_table[now.bytes], &value);
    int same = k == v && exit_status == v_status && !strcmp(said, v_said) && !memcmp(now.out, v_out, 8 * now.sums);
    if (outside) {
        // The package promises nothing here. Up to seven strings the kernel
        // gives every one of them to the body all the same.
        ++both_loose;
        if (!same) { ++loose_differs; if (now.used <= 14) failed("an escape that JSON does not have", (u64)k, (u64)v); }
        return;
    }
    judge(k == STOPPED ? REFUSED : k, want, sums);
    // Of two faults in one call the lanes may meet the other one first. The
    // loop leaves every fault to the body, so there the end is the same.
    if (k != v || exit_status != v_status || strcmp(said, v_said)) {
        if (now.used <= 14) { printf("said %s, expected %s\n", said, v_said); failed("status", (u64)exit_status, (u64)v_status); }
        ++other_fault;
    }
    k == RETURNED ? ++both : ++both_refused;
}

// Escapes that JSON does not have, for the compiled kernel and for the compiled
// body. The sum is then unspecified, but no byte outside of the text may be
// read: the text ends at a blocked page or begins after one, and on the other
// side other bytes have to give the same end and the same sums. The length of
// a string lies between a blocked page and its first byte.
static u64 kept_in[3][2][2], sums_of_body, other_stack;
static void escapes(u64 cases) {
    wild = 1;
    for (; case_number < cases; ++case_number) {
        u64 sums[2], value = 0;
        do {
            make(case_number < 131 * 10 ? (int)(case_number % 131) : -1, 0);
            reference(now.bytes, now.data, now.size, now.spans, now.words, now.used, now.seed, now.factor, now.sums, sums);
        } while (!loose && now.used);
        keep();
        if (!loose) continue;
        int high = now.data + now.size == text_area + TEXT;
        u8 *low = now.data - (now.view ? 0 : 8);
        static char ends[3][400];
        int got[3], status[3];
        u64 totals[3][8], saved[8];
        memcpy(saved, now.out, 8 * now.sums);
        for (int body = 0; body < 2; ++body) {
            running = body ? "Vela body, bad escape" : "compiled kernel, bad escape";
            for (int turn = 0; turn < 3; ++turn) {
                static const char *around[] = {"\\u00e9\\n", "0123456789abcdefABCDEF\"", "\\u00e9\\n"};
                u64 m = strlen(around[turn]);
                for (u8 *p = low - 72 > text_area ? low - 72 : text_area; p < low; ++p) *p = (u8)around[turn][(u64)p % m];
                for (u8 *p = now.data + now.size; p < text_area + TEXT && p < now.data + now.size + 64; ++p) *p = (u8)around[turn][(u64)p % m];
                memcpy(now.out, saved, 8 * now.sums);
                dirty(turn == 2 ? 2 : 1);
                got[turn] = run((body ? v_table : k_table)[now.bytes], &value);
                status[turn] = exit_status;
                memcpy(ends[turn], said, sizeof said);
                memcpy(totals[turn], now.out, 8 * now.sums);
                if (got[turn] == FAULT) failed("fault by signal", (u64)exit_status, 0);
                if (memcmp(copy_spans, now.spans - 1, 8 * (now.words + 1))) failed("the spans changed", 0, 0);
                if (memcmp(copy_text, now.data, now.size)) failed("the text changed", 0, 0);
                if (now.out[-1] != now.sums || memcmp(now.out + 2, saved + 2, 8 * (now.sums - 2))) failed("more than the totals changed", 0, 0);
            }
            for (int turn = 1; turn < 3; ++turn) {
                int same = got[0] == got[turn] && status[0] == status[turn] && !strcmp(ends[0], ends[turn]) &&
                           (got[0] != RETURNED || !memcmp(totals[0], totals[turn], 8 * now.sums));
                if (!same && turn == 1) failed("bytes outside of the text count", totals[1][0], totals[0][0]);
                if (!same) ++other_stack;
            }
            if (body) sums_of_body += got[0] == RETURNED;
        }
        ++kept_in[now.view ? 2 : now.bytes][high][now.used > 14];
    }
    static const char *what[] = {"string", "bytes", "view"};
    for (int i = 0; i < 3; ++i)
        printf("   %s: text before a blocked page %llu calls up to seven strings, %llu above; behind one %llu and %llu\n", what[i], kept_in[i][1][0],
               kept_in[i][1][1], kept_in[i][0][0], kept_in[i][0][1]);
    printf("   the body returned a sum %llu times; the stack below changed the end %llu times\n", sums_of_body, other_stack);
}

// One call of up to 9 strings, of which one holds an item at a given place.
static void placed(const char *item, u64 m, u64 n, u64 at) {
    u64 count = 1 + rnd(9), which = rnd(count), sums[2], value = 0, size = 0, t = tails;
    static u8 made[4096];
    static u64 list[64];
    for (u64 i = 0; i < count; ++i) {
        u64 long_ = i == which ? n : rnd(20);
        list[2 * i] = size;
        list[2 * i + 1] = 2 * long_ + 1;
        for (u64 k = 0; k < long_; ++k) made[size + k] = (u8)('a' + rnd(26));
        if (i == which) memcpy(made + size + at, item, m);
        size += long_;
    }
    now = (struct call){(int)rnd(2), 0, size, 2 * count, 2 * count, rnd(0), rnd(0) | 1, 2, NULL, 0, NULL, NULL};
    now.view = now.bytes && rnd(2);
    now.data = text_area + TEXT - size;
    memcpy(now.data, made, size);
    memcpy(now.data - 8, &size, 8);
    u64 *d = (u64 *)(view_area + PAGE) - 3;
    d[0] = size;
    d[1] = d[2] = (u64)now.data;
    now.argument = now.view ? (u64)(d + 1) | 1ull << 63 : (u64)now.data;
    now.spans = (u64 *)(spans_area + 8 * WORDS) - now.words;
    memcpy(now.spans, list, 16 * count);
    now.spans[-1] = now.words;
    now.out = (u64 *)(out_area + PAGE) - 2;
    now.out[-1] = 2;
    now.out[0] = first[0] = rnd(0);
    now.out[1] = first[1] = rnd(0);
    keep();
    int want = reference(now.bytes, now.data, size, now.spans, now.words, now.used, now.seed, now.factor, 2, sums);
    int got = run(kernel_table[now.bytes], &value);
    judge(got, want, sums);
    if (got == RETURNED && (tails > t) != reason()) failed("the way of the call", tails > t, !(tails > t));
    got == RETURNED ? ++returns : ++refusals;
    ++case_number;
}
// Every byte by itself and behind a backslash at every place of strings up to
// 20 bytes, and the escapes up to 70 bytes.
static void letters(void) {
    static const char *all[] = {"\\\"", "\\\\", "\\/", "\\b", "\\f", "\\n", "\\r", "\\t", "\\u0041", "\\u00e9", "\\u4eac", "\\ud83c\\udf0a",
                                "\\x", "\\N", "\\", "\\u12g4", "\\ud83c", "\\udf0a", "\xc3\xa9", "\x80", "\x01", "\x7f"};
    running = "letters";
    for (int c = 0; c < 256; ++c) for (u64 m = 1; m <= 2; ++m) for (u64 n = m; n <= 20; ++n) for (u64 at = 0; at + m <= n; ++at)
        placed(m == 1 ? (char[]){(char)c} : (char[]){'\\', (char)c}, m, n, at);
    for (int e = 0; e < 22; ++e) for (u64 m = strlen(all[e]), n = m; n <= 70; ++n) for (u64 at = 0; at + m <= n; ++at) placed(all[e], m, n, at);
}

// A text of more than 2^32 bytes, of which only the two ends are in use. Its
// offsets need more than 32 bits, and so does the size of a string that ends
// before it starts.
static void far(u64 cases) {
    const u64 big = 1ull << 32, size = big + 2000;
    u8 *area = mmap(NULL, size + 4 * PAGE, PROT_NONE, MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, -1, 0);
    if (area == MAP_FAILED) { puts("no room for the large text"); exit(1); }
    u8 *s = area + PAGE - size % PAGE + PAGE;
    u8 *last = s + size - 4 * PAGE - 2000 % PAGE;
    last -= (u64)last % PAGE;
    if (mprotect(area + PAGE, 2 * PAGE, PROT_READ | PROT_WRITE) || mprotect(last, (u64)(s + size - last), PROT_READ | PROT_WRITE)) abort();
    if ((u64)(s + size) % PAGE) abort();
    running = "large text";
    memcpy(s - 8, &size, 8);
    for (u64 i = 0; i < 3000; ++i) s[i] = (u8)('a' + rnd(26));
    for (u64 i = big - 3000; i < size; ++i) s[i] = (u8)('A' + rnd(26));
    for (; case_number < cases; ++case_number) {
        u64 count = count_of() % 140, sums[2], value = 0;
        now = (struct call){(int)rnd(2), 0, size, 2 * count, 2 * count, rnd(0), rnd(0) | 1, 2, s, 0, NULL, NULL};
        now.view = now.bytes && rnd(2);
        u64 *d = (u64 *)(view_area + PAGE) - 3;
        d[0] = size;
        d[1] = d[2] = (u64)s;
        now.argument = now.view ? (u64)(d + 1) | 1ull << 63 : (u64)s;
        now.spans = (u64 *)(spans_area + 8 * WORDS) - now.words;
        now.spans[-1] = now.words;
        for (u64 i = 0; i < count; ++i) {
            u64 n = rnd(8) ? rnd(20) : rnd(900);
            now.spans[2 * i] = rnd(3) ? big - 1000 + rnd(3000 - n + 1) : rnd(2000);
            now.spans[2 * i + 1] = 2 * n + !rnd(9);
        }
        if (count && !rnd(4)) {
            u64 i = rnd(count), at = now.spans[2 * i];
            switch (rnd(5)) {
            case 0: now.spans[2 * i + 1] = 2 * (size - at) + 2; break;
            case 1: now.spans[2 * i] = size + 1 + rnd(20); break;
            case 2: now.spans[2 * i] += big; break;
            case 3: now.spans[2 * i + 1] += 4 * big; break;
            default: now.spans[2 * i] = ~rnd(20);
            }
        }
        now.out = (u64 *)(out_area + PAGE) - 2;
        now.out[-1] = 2;
        for (int i = 0; i < 2; ++i) now.out[i] = first[i] = rnd(0);
        memcpy(copy_spans, now.spans - 1, 8 * (now.words + 1));
        memcpy(copy_out, now.out - 1, 24);
        int want = reference(now.bytes, s, size, now.spans, now.words, now.used, now.seed, now.factor, 2, sums);
        dirty((int)rnd(4));
        int got = run(kernel_table[now.bytes], &value);
        u64 whole = now.size;
        now.size = 0; // do not compare the text
        judge(got, want, sums);
        now.size = whole;
        got == RETURNED ? ++returns : ++refusals;
    }
}

// The tables depend on the low bytes of the seed and the factor, and the
// powers on the whole factor. Take every pair of low bytes, with strings that
// use each entry, then look at the tables where the call has left them.
static void tables(void) {
    running = "tables";
    u64 list[2 * 81], size = 3400;
    for (u64 i = 0; i < 81; ++i) { list[2 * i] = rnd(size - i + 1); list[2 * i + 1] = 2 * i; }
    for (u64 pair = 0; pair < 256 * 128; ++pair, ++case_number) {
        u64 sums[2], value = 0, count = pair % 4 ? 81 : 8 + rnd(73);
        now = (struct call){(int)(pair & 1), 0, size, 2 * count, 2 * count, rnd(0) << 8 | pair >> 7, rnd(0) << 8 | (pair & 127) << 1 | 1, 2, NULL, 0, NULL, NULL};
        now.data = text_area + TEXT - size;
        now.argument = (u64)now.data;
        if (pair % 64 == 0) for (u64 i = 0; i < size; ++i) now.data[i] = (u8)rnd(256);
        memcpy(now.data - 8, &size, 8);
        now.spans = (u64 *)(spans_area + 8 * WORDS) - now.words;
        now.spans[-1] = now.words;
        // A different order puts each size in each lane.
        u64 turn = rnd(81);
        for (u64 i = 0; i < count; ++i) memcpy(now.spans + 2 * i, list + 2 * ((i * 5 + turn) % 81), 16);
        now.out = (u64 *)(out_area + PAGE) - 2;
        now.out[-1] = 2;
        for (int i = 0; i < 2; ++i) now.out[i] = first[i] = rnd(0);
        keep();
        int want = reference(now.bytes, now.data, size, now.spans, now.words, now.used, now.seed, now.factor, 2, sums);
        dirty(3);
        judge(run(kernel_table[now.bytes], &value), want, sums);
        const u8 *frame = stack_top - SAVED - FRAME;
        u64 power = 1, back = 1;
        // The inverse by trying all odd bytes.
        u8 inverse = 1;
        while ((u8)(inverse * now.factor) != 1) inverse += 2;
        for (int i = 0; i < 17; ++i, power *= now.factor) {
            u64 got;
            memcpy(&got, frame + POWERS + 8 * i, 8);
            if (got != power) { printf("power %d ", i); failed("table", got, power); }
        }
        for (int i = 0; i < 64; ++i, back *= inverse) {
            u8 got = frame[STARTS + i], expected = (u8)(now.seed * back) ^ 128;
            if (got != expected) { printf("start %d ", i); failed("table", got, expected); }
        }
    }
}

// usage: span_check alone|letters|tables|far|compiled|escapes|sequences SEED CASES
int main(int argc, char **argv) {
    if (argc != 4) return 2;
    run_seed = strtoull(argv[2], NULL, 10);
    state_ = run_seed * 0x2545f4914f6cdd1d;
    u64 cases = strtoull(argv[3], NULL, 10);
    text_area = guarded(TEXT);
    view_area = guarded(PAGE);
    spans_area = guarded(8 * WORDS);
    out_area = guarded(PAGE);
    stack_area = guarded(STACK);
    stack_top = stack_area + STACK - 1024;
    for (u64 i = 0; i < sizeof noise / 8; ++i) noise[i] = rnd(0);
    for (u64 i = 0; i < sizeof junk; ++i) junk[i] = (u8)rnd(256);
    static u8 other[1 << 16];
    sigaltstack(&(stack_t){.ss_sp = other, .ss_size = sizeof other}, NULL);
    struct sigaction act = {.sa_sigaction = caught, .sa_flags = SA_SIGINFO | SA_ONSTACK};
    for (int i = 0; i < 4; ++i) sigaction((int[]){SIGSEGV, SIGBUS, SIGILL, SIGTRAP}[i], &act, NULL);
    if (!strcmp(argv[1], "letters")) letters();
    else if (!strcmp(argv[1], "tables")) tables();
    else if (!strcmp(argv[1], "far")) far(cases);
    else if (!strcmp(argv[1], "escapes")) escapes(cases);
    else for (case_number = 0; case_number < cases; ++case_number) {
        int poison = rnd(6) == 0;
        if (*argv[1] == 'a') alone(case_number < 131 * 40 ? (int)(case_number % 131) : -1, poison, 1 + (int)rnd(3));
        else if (*argv[1] == 'c') compiled(case_number < 131 * 10 ? (int)(case_number % 131) : -1, poison);
        else {
            // Short calls, then a long one over what they left behind, and
            // back. Nothing is cleared, and a refused call is part of it.
            u64 turn = case_number % 16;
            if (turn == 0) dirty((int)rnd(4));
            alone(turn % 4 == 3 ? 1 + (int)rnd(130) : rnd(3) ? (int)rnd(8) : 8 + (int)rnd(12), poison, 0);
        }
    }
    u64 least = ~0ull;
    for (int i = 0; i < 131; ++i) least = counts[i] < least ? counts[i] : least;
    printf("ok %s %llu calls: loop %llu, lanes %llu, lanes with a body inside %llu, body instead %llu, refused from the loop %llu, "
           "from the lanes %llu, inside %llu, each count at least %llu times; returns %llu refusals %llu; compiled %llu + %llu refused, %llu met another fault first, "
           "%llu outside of the contract, %llu of those differ\n",
           argv[1], case_number, kinds[0], kinds[1], kinds[2], kinds[3], kinds[4], kinds[6], kinds[5], least, returns, refusals, both, both_refused,
           other_fault, both_loose, loose_differs);
    return 0;
}
