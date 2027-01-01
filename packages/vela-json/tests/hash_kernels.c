// Compare the hash kernels with a byte-at-a-time reference written for
// this test. Every object sits against a protected page, at its end or at
// its start, so an access outside it faults. hash_kernels.py links this
// file with the assembly and provides checked_hashSpans, which also
// verifies the registers that belong to the caller.
#include <assert.h>
#include <setjmp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef uint8_t u8;
typedef uint64_t u64;

u64 checked_hashSpans(const u8 *, u64 *, u64, u64, u64, u64 *);

enum { ROOM = 1 << 18, SPANS = 1 << 13 };
static const u64 BASIS = 14695981039346656037ull, PRIME = 1099511628211ull;
static jmp_buf trap;
static u64 delegated;

static u64 state = 0x9e3779b97f4a7c15;
static u64 rnd(u64 n) {
    state ^= state << 13;
    state ^= state >> 7;
    state ^= state << 17;
    return (state >> 11) % n;
}

// Usable bytes with a protected page on both sides.
static u8 *guarded(size_t n) {
    size_t page = sysconf(_SC_PAGESIZE);
    n = (n + page - 1) / page * page;
    u8 *p = mmap(NULL, n + 2 * page, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
    assert(p != MAP_FAILED && !mprotect(p + page, n, PROT_READ | PROT_WRITE));
    return p + page;
}

// A Vela value points at its data, with the length in the word before.
static void *value(u8 *at, u64 n) {
    memcpy(at - 8, &n, 8);
    return at;
}

static u64 length(const void *p) {
    u64 n;
    memcpy(&n, (const u8 *)p - 8, 8);
    return n;
}

static unsigned hex(u8 c) { return c <= '9' ? c - '0' : (c | 32) - 'a' + 10; }

// Decode n raw bytes. The text of this test holds only valid escapes.
static u64 decode(const u8 *s, u64 n, u8 *out) {
    u8 *first = out;
    for (u64 i = 0; i < n;) {
        u8 c = s[i++];
        if (c == '\\') {
            const char *from = "\"\\/bfnrt", *to = "\"\\/\b\f\n\r\t", *at;
            assert(i < n);
            at = strchr(from, s[i]);
            if (at) {
                c = (u8)to[at - from];
                i += 1;
            } else {
                assert(s[i] == 'u' && i + 5 <= n);
                unsigned v = hex(s[i + 1]) << 12 | hex(s[i + 2]) << 8 | hex(s[i + 3]) << 4 | hex(s[i + 4]);
                i += 5;
                if (v >= 0x800) { *out++ = 0xe0 | v >> 12; *out++ = 0x80 | (v >> 6 & 63); }
                else if (v >= 0x80) *out++ = 0xc0 | v >> 6;
                c = (u8)(v < 0x80 ? v : 0x80 | (v & 63));
            }
        }
        *out++ = c;
    }
    return (u64)(out - first);
}

static u64 reference(const u8 *s, u64 n, int escaped, u64 h, u64 p, u64 *size) {
    static u8 text[1 << 20];
    assert(n <= sizeof text);
    if (escaped) {
        n = decode(s, n, text);
        s = text;
    }
    for (u64 i = 0; i < n; ++i) h = (h ^ s[i]) * p;
    *size += n;
    return h;
}

// Stands in for the Vela body, including its checks. A failure leaves the
// totals alone and ends the call.
void body_hashSpans(const u8 *doc, u64 *spans, u64 used, u64 seed, u64 factor, u64 *out) {
    u64 hashes = 0, size = 0;
    ++delegated;
    if (used > length(spans) || used % 2 || length(out) < 2) longjmp(trap, 1);
    for (u64 i = 0; i < used; i += 2) {
        u64 start = spans[i], n = spans[i + 1] >> 1;
        if (start > length(doc) || n > length(doc) - start) longjmp(trap, 2);
        hashes += reference(doc + start, n, spans[i + 1] & 1, seed, factor, &size);
    }
    out[0] += hashes;
    out[1] += size;
}

// Stands in for the Vela decoder, with its checks.
u64 body_hashDecode(const u8 *doc, u64 start, u64 end, u8 *out, u64 at) {
    if (end > length(doc) || end < start || end - start > length(out) - at) longjmp(trap, 3);
    return decode(doc + start, end - start, out + at) + at;
}

static u8 *text_low, *text_high, *doc;
static u64 *spans_high, *out_high;

// Put a document of n bytes against the page after or before it.
static void document(const u8 *bytes, u64 n, int low) {
    doc = low ? text_low + 8 : text_high - n;
    value(doc, n);
    memcpy(doc, bytes, n);
}

static void check(const u64 *list, u64 count, u64 seed, u64 factor) {
    u64 used = 2 * count, hashes = 0, size = 0;
    u64 *spans = value((u8 *)(spans_high - used), used), *out = value((u8 *)(out_high - 2), 2);
    memcpy(spans, list, 8 * used);
    for (u64 i = 0; i < used; i += 2)
        hashes += reference(doc + list[i], list[i + 1] >> 1, list[i + 1] & 1, seed, factor, &size);
    u64 first = rnd(~0ull), second = rnd(~0ull);
    out[0] = first;
    out[1] = second;
    if (setjmp(trap)) assert(!"valid spans were rejected");
    u64 damaged = checked_hashSpans(doc, spans, used, seed, factor, out);
    if (damaged || out[0] - first != hashes || out[1] - second != size) {
        printf("count %llu seed %llx factor %llx: %llx %llu, expected %llx %llu, registers %llx\n", count, seed,
               factor, out[0] - first, out[1] - second, hashes, size, damaged);
        exit(1);
    }
    assert(!memcmp(spans, list, 8 * used));
}

// A call that the Vela body rejects must fail the same way, with the
// totals untouched.
static void reject(u64 *spans, u64 used, u64 factor, u64 *out, int kind) {
    u64 words = length(out), before[2] = {words > 0 ? out[0] : 0, words > 1 ? out[1] : 0};
    int got = setjmp(trap);
    if (!got) {
        checked_hashSpans(doc, spans, used, BASIS, factor, out);
        assert(!"invalid call was accepted");
    }
    assert(got == kind);
    assert(words < 1 || out[0] == before[0]);
    assert(words < 2 || out[1] == before[1]);
}

static u64 list[2 * SPANS];

static u64 pick(int mix) {
    switch (mix) {
    case 0: return rnd(17);
    case 1: return rnd(40);
    case 2: return rnd(300);
    case 3: return rnd(8) ? rnd(24) : rnd(3000);
    case 4: return rnd(50) ? rnd(200) : rnd(9000);
    case 5: return 16 * rnd(8) + rnd(3);
    default: return 17 + rnd(16);
    }
}

int main(void) {
    static u8 bytes[ROOM];
    text_low = guarded(ROOM + 8);
    text_high = guarded(ROOM + 8) + ROOM + 16384;
    while (((uintptr_t)text_high & 16383) != 0) --text_high;
    spans_high = (u64 *)(guarded(16 * SPANS + 16384) + 16 * SPANS + 16384);
    out_high = (u64 *)(guarded(16384) + 16384);
    const u64 seeds[] = {BASIS, 0, 1, ~0ull, 128, 255, 1ull << 63, 0x8000000000000080};
    const u64 factors[] = {PRIME, 0, 1, 2, 3, 256, ~0ull, ~0ull - 1, 0x93, 1ull << 63, (1ull << 63) | 1, 0xff01};

    for (u64 i = 0; i < ROOM; ++i) bytes[i] = (u8)(1 + rnd(255));
    // Every length up to 300 at every alignment, in batches of one length.
    for (u64 n = 0; n <= 300; ++n)
        for (u64 align = 0; align < 16; ++align) {
            document(bytes + rnd(1000), 8 * (n + 16) + align, align & 1);
            for (u64 i = 0; i < 8; ++i) {
                list[2 * i] = align + i * (n + 16);
                list[2 * i + 1] = 2 * n;
            }
            // The last string ends with the text.
            list[14] = length(doc) - n;
            check(list, 8, BASIS, PRIME);
            check(list, 1 + n % 8, BASIS, PRIME);
        }
    // Extreme seeds and factors, and batches of every small size.
    document(bytes, 20000, 0);
    for (u64 count = 0; count <= 140; ++count)
        for (int mix = 0; mix < 7; ++mix) {
            for (u64 i = 0; i < count; ++i) {
                u64 n = pick(mix);
                list[2 * i] = rnd(20000 - n + 1);
                list[2 * i + 1] = 2 * n;
            }
            check(list, count, BASIS, PRIME);
            check(list, count, seeds[rnd(8)], factors[rnd(12)]);
            check(list, count, rnd(~0ull) * 3, rnd(~0ull) * 5);
        }
    for (int s = 0; s < 8; ++s)
        for (int f = 0; f < 12; ++f) check(list, 140, seeds[s], factors[f]);
    // Bytes that never leave the top bit alone, and constant text.
    for (int c = 1; c < 256; c += 127) {
        memset(bytes, c, 20000);
        document(bytes, 20000, 1);
        check(list, 140, BASIS, PRIME);
    }
    // Large mixed batches in documents of any size, with valid escapes.
    for (int round = 0; round < 3000; ++round) {
        u64 n = round % 3 ? 16 + rnd(600) : 10000 + rnd(ROOM - 10000);
        for (u64 i = 0; i < n; ++i) bytes[i] = (u8)(round & 1 ? 32 + rnd(95) : 1 + rnd(255));
        for (u64 i = 0; i < n; ++i) if (bytes[i] == '\\') bytes[i] = '/';
        u64 count = rnd(round % 10 ? 200 : 2500), mix = rnd(7);
        // Reserve the front of the text for strings with escapes.
        static const char *parts[] = {"\\n", "\\\"", "\\\\", "\\/", "\\u00e9", "\\u4EAC", "\\u001f", "\\t", "a", "bcd"};
        u64 front = 0;
        while (front + 6 < n / 4) {
            const char *part = parts[rnd(10)];
            memcpy(bytes + front, part, strlen(part));
            front += strlen(part);
        }
        document(bytes, n, round & 2);
        for (u64 i = 0; i < count; ++i) {
            u64 size = pick((int)mix), start;
            if (size > n - front) size = rnd(n - front + 1);
            start = front + rnd(n - front - size + 1);
            u64 flag = rnd(12) == 0;
            if (flag && rnd(2)) { start = 0; size = front; }
            list[2 * i] = start;
            list[2 * i + 1] = 2 * size + flag;
        }
        check(list, count, round % 5 ? BASIS : rnd(~0ull), round % 7 ? PRIME : rnd(~0ull));
    }

    // Escaped strings around the size of the scratch buffer, then enough of
    // them to fill it several times.
    for (u64 i = 0; i + 6 <= ROOM; i += 6) memcpy(bytes + i, i % 7 ? "\\nabc\\" : "\\u00e9", 6);
    for (u64 i = 5; i < ROOM; i += 6) if (bytes[i] == '\\') bytes[i] = 'd';
    document(bytes, ROOM, 1);
    for (u64 i = 0; i < 40; ++i) {
        static const u64 sizes[] = {65532, 65538, 65544, 131070, 0, 6, 12, 18, 4080, 4086, 30000};
        list[2 * i] = 6 * rnd(20000);
        list[2 * i + 1] = 2 * sizes[i % 11] + 1;
    }
    for (u64 count = 8; count <= 40; ++count) check(list, count, BASIS, PRIME);
    for (u64 i = 0; i < 2000; ++i) {
        list[2 * i] = 6 * rnd(40000);
        list[2 * i + 1] = 12 * rnd(i % 50 ? 20 : 600) + 1;
    }
    check(list, 2000, BASIS, PRIME);

    // Arguments outside the contract. None may touch memory or the totals.
    document(bytes, 5000, 0);
    for (u64 i = 0; i < 2 * SPANS; i += 2) {
        list[i] = rnd(4000);
        list[i + 1] = 2 * rnd(1000);
    }
    const u64 wild[][2] = {
        {5001, 0}, {5000, 2}, {0, 2 * 5001}, {4999, 4}, {~0ull, 0}, {~0ull, 2}, {~0ull - 7, 32}, {1, ~0ull},
        {1, ~0ull - 1}, {16, 2 * (~0ull >> 1)}, {1ull << 63, 2}, {4990, 2 * 11}, {5000, 1ull << 63}, {~0ull, ~0ull}};
    for (u64 used = 2; used <= 2400; used = used < 40 ? used + 2 : used * 3 / 2 / 2 * 2) {
        u64 *spans = value((u8 *)(spans_high - used), used), *out = value((u8 *)(out_high - 2), 2);
        out[0] = 77;
        out[1] = 88;
        memcpy(spans, list, 8 * used);
        for (unsigned k = 0; k < sizeof wild / sizeof *wild; ++k)
            for (int place = 0; place < 3; ++place) {
                u64 at = place == 0 ? 0 : place == 1 ? used - 2 : 2 * rnd(used / 2);
                spans[at] = wild[k][0];
                spans[at + 1] = wild[k][1];
                reject(spans, used, PRIME, out, 2);
                spans[at] = list[at];
                spans[at + 1] = list[at + 1];
            }
        // Word counts that are odd, too large, or both.
        const u64 counts[] = {used + 1, used + 2, used - 1, 1ull << 61, 1ull << 63, ~0ull, ~0ull - 1};
        for (int k = 0; k < 7; ++k) reject(spans, counts[k], PRIME, out, 1);
        for (u64 words = 0; words < 2; ++words) {
            u64 *tiny = value((u8 *)(out_high - words), words);
            reject(spans, used, PRIME, tiny, 1);
        }
    }
    // Most work must not reach the body.
    document(bytes, 20000, 0);
    for (u64 i = 0; i < 1000; ++i) {
        list[2 * i] = rnd(15000);
        list[2 * i + 1] = 2 * pick(3);
    }
    delegated = 0;
    check(list, 1000, BASIS, PRIME);
    assert(delegated == 0);
    puts("ok");
    return 0;
}
