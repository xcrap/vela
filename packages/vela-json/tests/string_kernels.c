// Compare the string kernels with byte-at-a-time references written for
// this test. Every text and every exact buffer ends at a protected page,
// so a load or store past the last byte faults. Some start right after one. string_kernels.py links
// this file with the assembly and provides the k_ entry points.
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef uint8_t u8;
typedef uint64_t u64;
typedef struct { u64 end, size; } Quoted;

u64 k_portableUnescape(const u8 *, u64, u64, u8 *, u64);
u64 k_portableStringStop(const u8 *, u64);
Quoted k_portableQuoted(const u8 *, u64);
u64 k_stringEnd(const u8 *, u64);

enum { ROOM = 1 << 16 };
static u8 *text_start, *text_end, *out_start, *out_end;
static u64 delegated;
static const u64 TRAP = ~0ull;

// Protect the pages on both sides of the room.
static u8 *guarded(u8 **start) {
    size_t page = sysconf(_SC_PAGESIZE), n = (ROOM + page - 1) / page * page;
    u8 *p = mmap(NULL, n + 2 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    assert(p != MAP_FAILED && !mprotect(p, page, PROT_NONE) && !mprotect(p + page + n, page, PROT_NONE));
    *start = p + page;
    return *start + n;
}

// A Vela value points at its bytes, with the length in the word before.
static u8 *value(u8 *limit, u64 n) {
    u8 *p = limit - n;
    memcpy(p - 8, &n, 8);
    return p;
}

static u64 length(const u8 *p) {
    u64 n;
    memcpy(&n, p - 8, 8);
    return n;
}

static u64 seed = 0x9e3779b97f4a7c15;
static u64 rnd(u64 n) {
    seed ^= seed << 13;
    seed ^= seed >> 7;
    seed ^= seed << 17;
    return (seed >> 11) % n;
}

// Return 65536 for anything but four hexadecimal digits before n.
static unsigned unit(const u8 *s, u64 i, u64 n) {
    unsigned v = 0;
    if (i + 4 > n) return 65536;
    for (int j = 0; j < 4; ++j) {
        const char *d = "0123456789abcdef";
        int c = s[i + j];
        if (c >= 'A' && c <= 'F') c += 32;
        const char *at = c ? strchr(d, c) : NULL;
        if (!at) return 65536;
        v = v << 4 | (unsigned)(at - d);
    }
    return v;
}

static unsigned utf8(u8 *out, unsigned cp) {
    if (cp < 0x80) { out[0] = (u8)cp; return 1; }
    if (cp < 0x800) { out[0] = 0xc0 | cp >> 6; out[1] = 0x80 | (cp & 63); return 2; }
    if (cp < 0x10000) {
        out[0] = 0xe0 | cp >> 12; out[1] = 0x80 | (cp >> 6 & 63); out[2] = 0x80 | (cp & 63);
        return 3;
    }
    out[0] = 0xf0 | cp >> 18; out[1] = 0x80 | (cp >> 12 & 63);
    out[2] = 0x80 | (cp >> 6 & 63); out[3] = 0x80 | (cp & 63);
    return 4;
}

// Decode the escape whose backslash is at s[i]. Return the bytes consumed,
// or zero if JSON or the NUL-free string type does not allow it. A decoder
// of validated text passes \u0000 and a lone low surrogate through.
static unsigned escape(const u8 *s, u64 i, u64 n, int validated, u8 *out, unsigned *size) {
    if (i + 1 >= n) return 0;
    const char *from = "\"\\/bfnrt", *to = "\"\\/\b\f\n\r\t";
    const char *p = s[i + 1] ? strchr(from, s[i + 1]) : NULL;
    if (p) { out[0] = (u8)to[p - from]; *size = 1; return 2; }
    if (s[i + 1] != 'u') return 0;
    unsigned hi = unit(s, i + 2, n);
    if (hi > 0xffff) return 0;
    if (!validated && (!hi || (hi >= 0xdc00 && hi <= 0xdfff))) return 0;
    if (hi < 0xd800 || hi > 0xdbff) { *size = utf8(out, hi); return 6; }
    if (i + 12 > n || (!validated && (s[i + 6] != '\\' || s[i + 7] != 'u'))) return 0;
    unsigned lo = unit(s, i + 8, n);
    if (lo < 0xdc00 || lo > 0xdfff) return 0;
    *size = utf8(out, 0x10000 + ((hi & 1023) << 10) + (lo & 1023));
    return 12;
}

static u64 decode(const u8 *s, u64 start, u64 end, u8 *out, u64 room, u64 at) {
    while (start < end) {
        u8 bytes[4] = {s[start]};
        unsigned size = 1, used = 1;
        if (s[start] == '\\') used = escape(s, start, end, 1, bytes, &size);
        if (!used || at + size > room) return TRAP;
        memcpy(out + at, bytes, size);
        start += used;
        at += size;
    }
    return at;
}

u64 body_portableUnescape(const u8 *s, u64 start, u64 end, u8 *out, u64 at) {
    ++delegated;
    if (start >= end) return at;
    if (end > length(s) || at > length(out)) return TRAP;
    return decode(s, start, end, out, length(out), at);
}

u64 body_portableStringStop(const u8 *s, u64 i) {
    ++delegated;
    while (i < length(s) && s[i] >= 32 && s[i] != '"' && s[i] != '\\') ++i;
    return i < length(s) ? i : length(s);
}

// Put every byte value at every position, with all lengths and starts.
static void stops(void) {
    for (u64 n = 0; n <= 180; ++n) {
        u8 *s = value(text_end, n);
        for (u64 i = 0; i < n; ++i) s[i] = (u8)(128 + i % 128);
        for (u64 start = 0; start <= n + 1; ++start) {
            assert(k_portableStringStop(s, start) == n);
            for (u64 pos = start; pos < n && pos <= start + 90; ++pos) {
                u8 old = s[pos];
                s[pos] = (u8)"\"\\\x1f\x01\n"[(pos + n) % 5];
                assert(k_portableStringStop(s, start) == pos);
                if (pos > start) assert(k_portableStringStop(s, pos + 1) == n);
                s[pos] = old;
            }
        }
        assert(k_portableStringStop(s, ~0ull) == n);
        assert(k_portableStringStop(s, ~0ull - 20) == n);
    }
    for (unsigned c = 0; c < 256; ++c) {
        for (u64 n = 1; n <= 80; ++n) {
            u8 *s = value(text_end, n);
            memset(s, 'x', n);
            for (u64 pos = 0; pos < n; ++pos) {
                s[pos] = (u8)c;
                u64 want = c < 32 || c == '"' || c == '\\' ? pos : n;
                assert(k_portableStringStop(s, 0) == want);
                s[pos] = 'x';
            }
        }
    }
}

// Decode raw as bytes [before, before + n) of a longer text, into a buffer
// with exactly enough room, with a little more and with plenty. The kernel
// takes whole windows once 128 bytes more than the raw ones fit.
static void unescape(const u8 *raw, u64 n, u64 before, u64 after, u64 at) {
    static u8 want[ROOM];
    u64 size = decode(raw, 0, n, want, ROOM, 0);
    u8 *s = value(text_end, before + n + after);
    memset(s, '\\', before);
    memcpy(s + before, raw, n);
    memset(s + before + n, '\\', after);
    const u64 most = size == TRAP ? 0 : n - size + 128;
    const u64 extra[] = {0, 1, 15, 16, 79, 127 + rnd(80), most - 1, most, most + rnd(100)};
    for (unsigned j = 0; j < sizeof extra / sizeof *extra; ++j) {
        if (size == TRAP) break;
        u8 *out = value(out_end, at + size + extra[j]);
        memset(out, 0xa5, at + size + extra[j]);
        u64 calls = delegated;
        assert(k_portableUnescape(s, before, before + n, out, at) == at + size);
        assert(!memcmp(out + at, want, size));
        for (u64 k = 0; k < at; ++k) assert(out[k] == 0xa5);
        // The kernel handles every valid range of an ordinary text.
        assert(delegated == calls || length(s) < 16);
    }
    for (u64 less = 1; size != TRAP && less <= size && less <= 3; ++less) {
        // A buffer that is too small must reach the checked body.
        u8 *out = value(out_end, at + size - less);
        u64 calls = delegated;
        assert(k_portableUnescape(s, before, before + n, out, at) == TRAP);
        assert(delegated == calls + 1);
    }
    if (size == TRAP) {
        u8 *out = value(out_end, at + n);
        assert(k_portableUnescape(s, before, before + n, out, at) == TRAP);
    }
}

static const char *const ESCAPES[] = {
    "\\\"", "\\\\", "\\/", "\\b", "\\f", "\\n", "\\r", "\\t", "\\u0041", "\\u00e9", "\\u4eAC",
    "\\uD83C\\udf0a", "\\\\\\\\\\\"", "\\n\\u0001\\uFFFFu", "\\u07ff\\u0800\\t",
};
enum { KINDS = sizeof ESCAPES / sizeof *ESCAPES };

static u64 plain(u8 *p, u64 n) {
    static const char *const runs[] = {"é", "京", "🌊", "u", "/", "n", "x", " ", "0", "~"};
    u64 i = 0;
    while (i < n) {
        const char *r = runs[rnd(10)];
        u64 k = strlen(r);
        if (i + k > n) { r = "z"; k = 1; }
        memcpy(p + i, r, k);
        i += k;
    }
    return n;
}

// Text after the range, often just enough for whole windows or one byte less.
static u64 rest(void) {
    const u64 after[] = {rnd(8), 80 + rnd(8), 126 + rnd(4), 128 + rnd(100)};
    return after[rnd(4)];
}

// Escapes in close order, with units of every length, pairs, short escapes
// and a little text between them, and now and then one mistake.
static void runs(void) {
    static u8 raw[ROOM];
    static const char *const few[] = {"", " ", ", ", "abc", "é", "0123456789abcdef", "0123456789abcdef!"};
    for (unsigned i = 0; i < 300000; ++i) {
        u64 n = plain(raw, rnd(70)), count = 1 + rnd(rnd(4) ? 14 : 60);
        unsigned other = 1 + (unsigned)rnd(20), mixed = (unsigned)rnd(4);
        for (u64 k = 0; k < count; ++k) {
            char *to = (char *)raw + n;
            unsigned kind = mixed ? (unsigned)rnd(4) : i % 4;
            if (!rnd(other)) n += sprintf(to, "%s", ESCAPES[rnd(8)]);
            else if (kind == 0) n += sprintf(to, "\\u%04x", (unsigned)rnd(128));
            else if (kind == 1) n += sprintf(to, "\\u%04X", 128 + (unsigned)rnd(1920));
            else if (kind == 2) n += sprintf(to, "\\u%04x", 2048 + (unsigned)rnd(63488));
            else n += sprintf(to, "\\uD%X%02x\\ud%x%02X", 8 + (unsigned)rnd(4), (unsigned)rnd(256),
                              12 + (unsigned)rnd(4), (unsigned)rnd(256));
            if (!rnd(other)) n += sprintf((char *)raw + n, "%s", few[rnd(7)]);
        }
        if (!rnd(8)) raw[rnd(n)] = (u8)"\\u\"gG/:@`\x80"[rnd(10)];
        if (!rnd(8)) n -= rnd(12) % n;
        unescape(raw, n, rnd(17), rest(), rnd(17));
    }
}

static void unescapes(void) {
    static u8 raw[ROOM];
    for (u64 n = 0; n <= 300; ++n) unescape(raw, plain(raw, n), rnd(20), rest(), rnd(20));
    for (unsigned k = 0; k < KINDS; ++k) {
        u64 m = strlen(ESCAPES[k]);
        for (u64 pos = 0; pos <= 140; ++pos) {
            for (u64 tail = 0; tail <= 80; tail += pos < 20 ? 1 : 1 + rnd(9)) {
                plain(raw, pos);
                memcpy(raw + pos, ESCAPES[k], m);
                plain(raw + pos + m, tail);
                unescape(raw, pos + m + tail, rnd(17), rest(), rnd(18));
            }
        }
    }
    for (unsigned cp = 0; cp < 65536; ++cp) {
        u64 pos = plain(raw, rnd(70));
        u64 n = pos + sprintf((char *)raw + pos, cp & 1 ? "\\u%04x" : "\\u%04X", cp);
        unescape(raw, n + plain(raw + n, rnd(20)), rnd(16), rest(), rnd(4));
    }
    const unsigned edges[] = {0xd7ff, 0xd800, 0xd801, 0xdbff, 0xdc00, 0xdc01, 0xdfff, 0xe000};
    for (unsigned i = 0; i < 200000; ++i) {
        unsigned hi = i < 64 ? edges[i / 8] : 0xd800 + (unsigned)rnd(1024);
        unsigned lo = i < 64 ? edges[i % 8] : 0xdc00 + (unsigned)rnd(1024);
        u64 pos = plain(raw, rnd(70));
        u64 n = pos + sprintf((char *)raw + pos, "\\u%04X\\u%04x", hi, lo);
        unescape(raw, n + plain(raw + n, rnd(20)), rnd(16), rest(), 0);
    }
    for (unsigned i = 0; i < 200000; ++i) {
        u64 n = 0, density = 1 + rnd(40), limit = rnd(rnd(8) ? 200 : 2000);
        while (n < limit) {
            if (rnd(density)) {
                n += plain(raw + n, 1 + rnd(density));
            } else {
                const char *e = ESCAPES[rnd(KINDS)];
                strcpy((char *)raw + n, e);
                n += strlen(e);
            }
        }
        // Some ranges end inside an escape or contain a damaged one.
        if (!rnd(4)) n -= rnd(n + 1);
        if (!rnd(4) && n) raw[rnd(n)] = "\\u\"n0g"[rnd(6)];
        unescape(raw, n, rnd(33), rnd(2) ? rest() : rnd(200), rnd(40));
    }
}

// Any arguments at all, as an ordinary program may pass them. The kernel
// has to return what the checked body returns, without touching a byte
// outside either value. Both start or end at a protected page.
static u64 argument(u64 n) {
    static const u64 wild[] = {~0ull, ~0ull - 1, ~0ull - 7, ~0ull - 79, 1ull << 63, 1ull << 32, 1ull << 48};
    if (!rnd(5)) return wild[rnd(7)];
    if (!rnd(5)) return ~0ull - rnd(200);
    return rnd(n + 4);
}

static void hostile(void) {
    static u8 want[ROOM], copy[ROOM];
    for (unsigned k = 0; k < KINDS; ++k) {
        // Cut every escape short, at the end of the text and before it.
        u64 m = strlen(ESCAPES[k]);
        for (u64 cut = 1; cut < m; ++cut) {
            for (u64 before = 0; before <= 90; ++before) {
                for (u64 after = 0; after <= 1; ++after) {
                    u64 n = before + cut;
                    u8 *s = value(text_end, n + after * (m - cut));
                    memset(s, 'x', before);
                    memcpy(s + before, ESCAPES[k], after ? m : cut);
                    u8 *out = value(out_end, n);
                    u64 expected = decode(s, 0, n, want, n, 0);
                    assert(k_portableUnescape(s, 0, n, out, 0) == expected);
                    if (expected != TRAP) assert(!memcmp(out, want, expected));
                }
            }
        }
    }
    for (unsigned i = 0; i < 1000000; ++i) {
        u64 n = rnd(rnd(4) ? 40 : 400), room = rnd(rnd(4) ? 40 : 400);
        u8 *s = value(rnd(2) ? text_end : text_start + 8 + n, n);
        u8 *out = value(rnd(2) ? out_end : out_start + 8 + room, room);
        u64 dense = 1 + rnd(30);
        for (u64 j = 0; j < n; ++j) s[j] = rnd(dense) ? 'a' + j % 6 : (u8)"\\\\\\uDd8cCn\"0"[rnd(11)];
        memset(out, 0xa5, room);
        memcpy(copy, s, n);
        u64 start = argument(n), end = argument(n), at = argument(room);
        u64 expected = at;
        if (start < end) {
            expected = end > n || at > room ? TRAP : decode(s, start, end, want, room, at);
        }
        assert(k_portableUnescape(s, start, end, out, at) == expected);
        assert(length(s) == n && length(out) == room && !memcmp(copy, s, n));
        for (u64 j = 0; j < room && j < at; ++j) assert(out[j] == 0xa5);
        if (start >= end) for (u64 j = 0; j < room; ++j) assert(out[j] == 0xa5);
        if (start < end && expected != TRAP) assert(!memcmp(out + at, want + at, expected - at));
    }
}

static Quoted quoted(const u8 *s, u64 n, u64 start) {
    Quoted none = {0, 0};
    if (start >= n || s[start] != '"') return none;
    u64 i = start + 1, size = 0;
    while (i < n && s[i] >= 32) {
        u8 bytes[4];
        unsigned used = 1, k = 1;
        if (s[i] == '"') return (Quoted){i + 1, size};
        if (s[i] == '\\' && !(used = escape(s, i, n, 0, bytes, &k))) break;
        i += used;
        size += k;
    }
    return none;
}

Quoted body_portableQuoted(const u8 *s, u64 start) {
    ++delegated;
    return quoted(s, length(s), start);
}

u64 body_stringEnd(const u8 *s, u64 start) {
    ++delegated;
    return quoted(s, length(s), start).end;
}

static u64 accepted, rejected;

static void token(const u8 *s, u64 start) {
    Quoted want = quoted(s, length(s), start);
    u64 calls = delegated;
    Quoted got = k_portableQuoted(s, start);
    assert(got.end == want.end && got.size == want.size);
    assert(k_stringEnd(s, start) == want.end);
    assert(delegated == calls || length(s) < 64);
    if (want.end) ++accepted; else ++rejected;
}

// Place a raw token after some text, with more behind it or with nothing.
static void placed(const u8 *raw, u64 n) {
    const u64 after[] = {0, rnd(20), 60 + rnd(90)};
    for (unsigned j = 0; j < 3; ++j) {
        u64 before = rnd(3) ? rnd(18) : rnd(90);
        u8 *s = value(text_end, before + n + after[j]);
        memset(s, '"', before);
        memcpy(s + before, raw, n);
        for (u64 k = 0; k < after[j]; ++k) s[before + n + k] = (u8)"\\\" ,x"[rnd(5)];
        token(s, before);
    }
}

static void tokens(void) {
    static u8 raw[ROOM];
    raw[0] = '"';
    // Every byte at every position, closed and unterminated.
    for (unsigned c = 0; c < 256; ++c) {
        for (u64 pos = 0; pos <= 80; ++pos) {
            plain(raw + 1, pos);
            raw[1 + pos] = (u8)c;
            plain(raw + 2 + pos, 20);
            raw[22 + pos] = '"';
            placed(raw, 23 + pos);
            placed(raw, 2 + pos);
        }
    }
    for (u64 n = 0; n <= 300; ++n) {
        plain(raw + 1, n);
        raw[1 + n] = '"';
        placed(raw, 2 + n);
        placed(raw, 1 + n);
    }
    // Runs of backslashes in every phase, before a quote or a letter.
    for (u64 run = 0; run <= 150; ++run) {
        for (u64 pos = 0; pos <= 70; ++pos) {
            memset(raw + 1, 'a', pos);
            memset(raw + 1 + pos, '\\', run);
            memcpy(raw + 1 + pos + run, rnd(2) ? "\"x\"" : "n\"\"", 3);
            placed(raw, 4 + pos + run);
        }
    }
    // Every escape at every position, whole, cut short and followed by text.
    for (unsigned k = 0; k < KINDS; ++k) {
        u64 m = strlen(ESCAPES[k]);
        for (u64 pos = 0; pos <= 80; ++pos) {
            plain(raw + 1, pos);
            memcpy(raw + 1 + pos, ESCAPES[k], m);
            for (u64 tail = 0; tail < 20; ++tail) {
                u64 n = 1 + pos + m + plain(raw + 1 + pos + m, tail);
                raw[n] = '"';
                placed(raw, n + 1);
            }
            for (u64 cut = 0; cut < m; ++cut) {
                u8 *s = value(text_end, 1 + pos + cut);
                memcpy(s, raw, 1 + pos + cut);
                token(s, 0);
                u8 old = raw[1 + pos + cut];
                raw[1 + pos + cut] = '"';
                placed(raw, 2 + pos + cut);
                raw[1 + pos + cut] = old;
            }
        }
    }
    for (unsigned cp = 0; cp < 65536; ++cp) {
        for (unsigned twice = 0; twice < 2; ++twice) {
            u64 n = 1 + plain(raw + 1, rnd(70));
            n += sprintf((char *)raw + n, cp & 1 ? "\\u%04x" : "\\u%04X", cp);
            if (twice) n += sprintf((char *)raw + n, "\\u%04x", cp ^ 0x400);
            n += plain(raw + n, rnd(20));
            raw[n] = '"';
            placed(raw, n + 1);
        }
    }
    const unsigned edges[] = {0, 1, 0xd7ff, 0xd800, 0xd801, 0xdbff, 0xdc00, 0xdc01, 0xdfff, 0xe000, 0xffff};
    for (unsigned i = 0; i < 121 * 130; ++i) {
        u64 n = 1 + plain(raw + 1, i / 121);
        n += sprintf((char *)raw + n, "\\u%04X\\u%04x", edges[i % 11], edges[i / 11 % 11]);
        raw[n] = '"';
        placed(raw, n + 1);
    }
    for (unsigned i = 0; i < 600000; ++i) {
        u64 n = 1, density = 1 + rnd(40), limit = rnd(rnd(8) ? 200 : 2000);
        while (n < limit) {
            if (rnd(density)) {
                n += plain(raw + n, 1 + rnd(density));
            } else {
                const char *e = ESCAPES[rnd(KINDS)];
                strcpy((char *)raw + n, e);
                n += strlen(e);
            }
        }
        raw[n++] = '"';
        for (u64 damage = rnd(3); damage; --damage) raw[rnd(n)] = (u8)"\\\\u\"n0gdD8\x1f\x80"[rnd(12)];
        raw[0] = '"';
        placed(raw, n - (rnd(4) ? 0 : rnd(n)));
    }
    // Any bytes and any offset, next to either protected page.
    for (unsigned i = 0; i < 1000000; ++i) {
        u64 n = rnd(rnd(4) ? 40 : 400), dense = 1 + rnd(60);
        u8 *s = value(rnd(2) ? text_end : text_start + 8 + n, n);
        for (u64 j = 0; j < n; ++j) s[j] = rnd(dense) ? 'a' + j % 6 : (u8)"\\\\\\uDd8cCn\"0\n"[rnd(12)];
        if (n && rnd(2)) s[rnd(n)] = '"';
        u64 start = argument(n);
        token(s, start);
        assert(k_portableStringStop(s, start) == body_portableStringStop(s, start));
    }
}

// With an argument, test only the decoder.
int main(int count, char **args) {
    (void)args;
    text_end = guarded(&text_start);
    out_end = guarded(&out_start);
    unescapes();
    runs();
    hostile();
    if (count > 1) return puts("ok") < 0;
    stops();
    tokens();
    assert(accepted > 100000 && rejected > 100000);
    puts("ok");
}
