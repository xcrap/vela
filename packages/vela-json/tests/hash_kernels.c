// Compare the hash kernels with a byte-at-a-time reference written for
// this test. Every object sits against a protected page, at its end or at
// its start, so an access outside it faults. hash_kernels.py links this
// file with the assembly and provides a checked_ function for each kernel,
// which also counts the registers of the caller that changed.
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

typedef struct { u64 value, end; } Scanned;

u64 changed;
void checked_hashSpans(const u8 *, u64 *, u64, u64, u64, u64 *);
void checked_hashSpansBytes(const void *, u64 *, u64, u64, u64, u64 *);
Scanned checked_portableHashRun(const u8 *, u64, u64, u64);
Scanned checked_portableHashSimple(const u8 *, u64, u64, u64, u64 *);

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

// Set where the last span ends behind a backslash, which the body refuses.
static int cut_off;

// Stands in for the Vela body, including its checks. A failure leaves the
// totals alone and ends the call.
static void spans_body(const u8 *doc, u64 *spans, u64 used, u64 seed, u64 factor, u64 *out) {
    u64 hashes = 0, size = 0;
    ++delegated;
    if (cut_off) longjmp(trap, 5);
    if (used > length(spans) || used % 2 || length(out) < 2) longjmp(trap, 1);
    for (u64 i = 0; i < used; i += 2) {
        u64 start = spans[i], n = spans[i + 1] >> 1;
        if (start > length(doc) || n > length(doc) - start) longjmp(trap, 2);
        hashes += reference(doc + start, n, spans[i + 1] & 1, seed, factor, &size);
    }
    out[0] += hashes;
    out[1] += size;
}

// A view is the address of its descriptor with bit 63 set. The descriptor is
// the address of the data and its owner, with the length in front. The owner
// is no address here, so a kernel that follows it faults.
static u64 descriptor[3];
static const void *as_view(const u8 *data) {
    descriptor[0] = length(data);
    descriptor[1] = (u64)data;
    descriptor[2] = 1;
    return (const void *)((u64)(descriptor + 1) | 1ull << 63);
}

// The Vela body for bytes needs valid text around an escape. The kernel has
// to leave that decision to it, so count the calls with such a string.
static u64 unsure, byte_calls;
// Each entry has to continue in its own body.
static int in_bytes;
// The body has to get the very argument of the call, so a view as a view.
static const void *given;
static const void *give(const void *argument) { return given = argument; }
void body_hashSpansBytes(const void *bytes, u64 *spans, u64 used, u64 seed, u64 factor, u64 *out) {
    const u8 *data = bytes;
    assert(in_bytes && bytes == given);
    if ((u64)bytes >> 63) {
        const u64 *at = (const u64 *)((u64)bytes << 1 >> 1);
        assert(at == descriptor + 1);
        data = (const u8 *)at[0];
    }
    if (used <= length(spans) && used % 2 == 0)
        for (u64 i = 0; i < used; i += 2) {
            u64 start = spans[i], n = spans[i + 1] >> 1;
            if (!(spans[i + 1] & 1) || start > length(data) || n > length(data) - start) continue;
            for (u64 j = 0; j < n; ++j)
                if (!data[start + j] || data[start + j] > 127) {
                    ++unsure;
                    break;
                }
        }
    spans_body(data, spans, used, seed, factor, out);
}

void body_hashSpans(const u8 *doc, u64 *spans, u64 used, u64 seed, u64 factor, u64 *out) {
    assert(!in_bytes);
    spans_body(doc, spans, used, seed, factor, out);
}

// Stands in for the Vela decoder, with its checks.
u64 body_hashDecode(const u8 *doc, u64 start, u64 end, u8 *out, u64 at) {
    if (end > length(doc) || end < start || end - start > length(out) - at) longjmp(trap, 3);
    return decode(doc + start, end - start, out + at) + at;
}

// One string, byte by byte, with the letter escapes if asked for.
static Scanned run_reference(const u8 *s, u64 i, u64 h, u64 p, u64 *removed) {
    for (u64 n = length(s); i < n; ++i) {
        u8 c = s[i];
        if (c < 32 || c == '"') break;
        if (c == '\\') {
            const char *from = "\"\\/bfnrt", *to = "\"\\/\b\f\n\r\t", *at;
            if (!removed || i + 1 == n || !s[i + 1] || !(at = strchr(from, s[i + 1]))) break;
            c = (u8)to[at - from];
            ++*removed;
            ++i;
        }
        h = (h ^ c) * p;
    }
    return (Scanned){h, i};
}

Scanned body_portableHashRun(const u8 *s, u64 start, u64 seed, u64 factor) {
    ++delegated;
    return run_reference(s, start, seed, factor, NULL);
}

Scanned body_portableHashSimple(const u8 *s, u64 start, u64 seed, u64 factor, u64 *removed) {
    u64 count = 0;
    ++delegated;
    Scanned r = run_reference(s, start, seed, factor, &count);
    if (count && !length(removed)) longjmp(trap, 4);
    removed[0] += count;
    return r;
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
    static u64 turn;
    u64 doubtful = 0, before = delegated;
    for (u64 i = 0; i < 2 * count; i += 2) {
        if (!(list[i + 1] & 1)) continue;
        for (u64 j = 0; j < list[i + 1] >> 1; ++j)
            if (!doc[list[i] + j] || doc[list[i] + j] > 127) {
                ++doubtful;
                break;
            }
    }
    u64 used = 2 * count, hashes = 0, size = 0;
    u64 *spans = value((u8 *)(spans_high - used), used), *out = value((u8 *)(out_high - 2), 2);
    memcpy(spans, list, 8 * used);
    for (u64 i = 0; i < used; i += 2)
        hashes += reference(doc + list[i], list[i + 1] >> 1, list[i + 1] & 1, seed, factor, &size);
    u64 first = rnd(~0ull), second = rnd(~0ull);
    out[0] = first;
    out[1] = second;
    if (setjmp(trap)) assert(!"valid spans were rejected");
    checked_hashSpans(doc, spans, used, seed, factor, out);
    u64 damaged = changed;
    if (damaged || out[0] - first != hashes || out[1] - second != size) {
        printf("count %llu seed %llx factor %llx: %llx %llu, expected %llx %llu, registers %llx\n", count, seed,
               factor, out[0] - first, out[1] - second, hashes, size, damaged);
        exit(1);
    }
    assert(!memcmp(spans, list, 8 * used));

    // The same through the entry for bytes, as a buffer or as a view. Only
    // strings with escapes that may not be text cost extra calls of the body.
    u64 calls = delegated - before;
    delegated = unsure = 0;
    out[0] = first;
    out[1] = second;
    if (setjmp(trap)) assert(!"valid spans of bytes were rejected");
    in_bytes = 1;
    checked_hashSpansBytes(give(++turn % 2 ? as_view(doc) : doc), spans, used, seed, factor, out);
    in_bytes = 0;
    damaged = changed;
    if (damaged || out[0] - first != hashes || out[1] - second != size || unsure != doubtful) {
        printf("bytes, turn %llu, count %llu seed %llx factor %llx: %llx %llu, expected %llx %llu, registers %llx, %llu of %llu strings checked\n",
               turn, count, seed, factor, out[0] - first, out[1] - second, hashes, size, damaged, unsure, doubtful);
        exit(1);
    }
    assert(!memcmp(spans, list, 8 * used));
    byte_calls = delegated;
    delegated = before + calls;
}

// A call that the Vela body rejects must fail the same way, with the
// totals untouched.
static void reject(u64 *spans, u64 used, u64 factor, u64 *out, int kind) {
    u64 words = length(out), before[2] = {words > 0 ? out[0] : 0, words > 1 ? out[1] : 0};
    for (volatile int form = 0; form < 3; ++form) {
        in_bytes = form > 0;
        int got = setjmp(trap);
        if (!got) {
            if (form == 0) checked_hashSpans(doc, spans, used, BASIS, factor, out);
            else checked_hashSpansBytes(give(form == 1 ? doc : as_view(doc)), spans, used, BASIS, factor, out);
            assert(!"invalid call was accepted");
        }
        in_bytes = 0;
        assert(got == kind);
        assert(words < 1 || out[0] == before[0]);
        assert(words < 2 || out[1] == before[1]);
    }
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

// A few strings in a small text against a page. Only \u may reach the body, and
// for bytes also an escape next to a byte that may not be text.
static void few(void) {
    static u8 bytes[4096];
    for (int round = 0; round < 400000; ++round) {
        u64 n = 0, count = rnd(8), unicode = 0, unsure_strings = 0;
        for (u64 i = 0; i < count; ++i) {
            u64 from = n, left = rnd(round % 9 ? 20 : 200);
            int escapes = rnd(3) == 0, kind = (int)rnd(4), six = 0, odd = 0;
            for (u64 j = 0; j < left; ++j) {
                if (escapes && !rnd(5)) {
                    bytes[n++] = '\\';
                    if (rnd(40)) {
                        bytes[n++] = (u8)"\"\\/bfnrt"[rnd(8)];
                    } else {
                        memcpy(bytes + n, "u00e9", 5);
                        n += 5;
                        six = 1;
                    }
                    continue;
                }
                u8 c = (u8)(kind ? 1 + rnd(127) : rnd(256));
                if (escapes && c == '\\') c = '/';
                odd |= !c || c > 127;
                bytes[n++] = c;
            }
            // The mark for escapes is allowed on a string without one.
            escapes |= !rnd(20) && !memchr(bytes + from, '\\', n - from);
            list[2 * i] = from;
            list[2 * i + 1] = 2 * (n - from) + (u64)escapes;
            unicode += six;
            unsure_strings += escapes && odd;
        }
        document(bytes, n, round & 1);
        delegated = 0;
        check(list, count, rnd(3) ? BASIS : rnd(~0ull), rnd(3) ? PRIME : rnd(~0ull));
        assert(delegated == (unicode > 0) && byte_calls == (unicode || unsure_strings));
    }
    // A bad span behind good ones, with and without escapes.
    for (int round = 0; round < 20000; ++round) {
        u64 n = 40 + rnd(40), count = 1 + rnd(7), at = rnd(count), used = 2 * count;
        for (u64 i = 0; i < n; ++i) bytes[i] = (u8)(i % 2 ? 'n' : '\\');
        document(bytes, n, round & 1);
        u64 *spans = value((u8 *)(spans_high - used), used), *out = value((u8 *)(out_high - 2), 2);
        for (u64 i = 0; i < count; ++i) {
            spans[2 * i] = 2 * rnd(10);
            spans[2 * i + 1] = 4 * rnd(10) + rnd(2);
        }
        const u64 wild[][2] = {{n + 1, 0}, {n + 1, 1}, {n, 2}, {n - 2, 7}, {0, 2 * n + 3}, {1ull << 40, 5}, {~0ull, 2}, {4, ~0ull}};
        u64 pick = rnd(8);
        spans[2 * at] = wild[pick][0];
        spans[2 * at + 1] = wild[pick][1];
        out[0] = out[1] = (u64)round;
        reject(spans, used, PRIME, out, 2);
    }
    // An escape that the span or the document cuts off belongs to the body.
    memcpy(bytes, "ab\\", 3);
    for (u64 size = 1; size <= 3; ++size) {
        document(bytes, 3, 0);
        u64 *spans = value((u8 *)(spans_high - 2), 2), *out = value((u8 *)(out_high - 2), 2);
        spans[0] = 3 - size;
        spans[1] = 2 * size + 1;
        out[0] = out[1] = 9;
        delegated = 0;
        if (!setjmp(trap)) {
            cut_off = 1;
            checked_hashSpans(doc, spans, 2, BASIS, PRIME, out);
            assert(!"no trap");
        }
        cut_off = 0;
        assert(delegated == 1 && out[0] == 9 && out[1] == 9);
    }
}

static void check_run(u64 start, u64 seed, u64 factor) {
    u64 want_removed = 5, *removed = value((u8 *)(out_high - 1), 1);
    Scanned want = run_reference(doc, start, seed, factor, NULL);
    Scanned got = checked_portableHashRun(doc, start, seed, factor);
    u64 bad = changed;
    Scanned want_simple = run_reference(doc, start, seed, factor, &want_removed);
    *removed = 5;
    Scanned simple = checked_portableHashSimple(doc, start, seed, factor, removed);
    bad += changed;
    if (bad || got.value != want.value || got.end != want.end || simple.value != want_simple.value ||
        simple.end != want_simple.end || *removed != want_removed) {
        printf("run at %llu of %llu, factor %llx: ends %llu and %llu, expected %llu and %llu, %llu registers\n",
               start, length(doc), factor, got.end, simple.end, want.end, want_simple.end, bad);
        exit(1);
    }
}

static void runs(const u64 *seeds, const u64 *factors) {
    static u8 bytes[ROOM];
    const char *stops = "\"\\\n\x1f";
    delegated = 0;
    // Every length and alignment, ended by a stop or by the text.
    for (u64 n = 0; n <= 1200; ++n)
        for (u64 align = 0; align < 16; ++align)
            for (int after = 0; after < 3; ++after) {
                for (u64 i = 0; i < align + n + 40; ++i)
                    do bytes[i] = (u8)(32 + rnd(224)); while (bytes[i] == '"' || bytes[i] == '\\');
                if (after) bytes[align + n] = (u8)stops[rnd(4)];
                document(bytes, align + n + (after ? 1 + rnd(after == 1 ? 3 : 39) : 0), (int)(n + align) & 1);
                check_run(align, rnd(9) ? rnd(~0ull) : seeds[rnd(8)], rnd(9) ? 2 * rnd(~0ull >> 1) + 1 : factors[rnd(12)]);
                if (n > 400 && align > 2) after = 3;
            }
    // Every byte value next to others, and dense escapes.
    for (int round = 0; round < 40000; ++round) {
        u64 n = 1 + rnd(round % 9 ? 90 : 1500);
        for (u64 i = 0; i < n; ++i) {
            bytes[i] = (u8)rnd(round % 3 ? 224 : 256) + (round % 3 ? 32 : 0);
            if (round % 2 && !rnd(6)) bytes[i] = '\\';
            else if (i && bytes[i - 1] == '\\') bytes[i] = (u8)"\"\\/bfnrtux"[rnd(round % 4 ? 8 : 10)];
        }
        document(bytes, n, round & 1);
        check_run(rnd(4) ? 0 : rnd(n), BASIS, round % 5 ? PRIME : factors[rnd(12)]);
    }
    for (int s = 0; s < 8; ++s)
        for (int f = 0; f < 12; ++f)
            for (int fill = 32; fill < 256; fill += 37) {
                memset(bytes, fill, 3000);
                document(bytes, 270 + rnd(2700), fill & 1);
                check_run(0, seeds[s], factors[f]);
            }
    for (u64 i = 0; i < ROOM; ++i) bytes[i] = (u8)(128 + rnd(128));
    document(bytes, ROOM, 1);
    for (u64 i = 0; i < 20; ++i) check_run(rnd(5000), rnd(~0ull), PRIME);
    // A start at the end, past it, or near the largest number.
    for (u64 n = 0; n < 40; ++n) {
        document(bytes, n, n & 1);
        const u64 wild[] = {n, n + 1, n + 16, 1ull << 63, ~0ull, ~0ull - 15, 0 - n};
        for (int i = 0; i < (n ? 7 : 6); ++i) check_run(wild[i], 7, PRIME);
    }
    assert(delegated == 0);
    // Without a word for the count, only the body may decide.
    u64 *none = value((u8 *)out_high, 0);
    document((const u8 *)"ab\\n", 4, 0);
    if (!setjmp(trap)) {
        checked_portableHashSimple(doc, 0, 1, 3, none);
        assert(!"no trap");
    }
    assert(delegated == 1);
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

    runs(seeds, factors);
    few();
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
    // Texts too small for a vector, with enough spans for the lanes.
    for (u64 n = 0; n <= 40; ++n)
        for (int round = 0; round < 60; ++round) {
            document(bytes + rnd(1000), n, round & 1);
            for (u64 i = 0; i < 30; ++i) {
                list[2 * i] = rnd(n + 1);
                list[2 * i + 1] = 2 * rnd(n - list[2 * i] + 1);
            }
            check(list, 8 + rnd(23), BASIS, PRIME);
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

    // One string with an escape and one byte that may not be text, at every
    // place, in strings of every length and up to the end of the document.
    for (u64 n = 2; n <= 100; ++n)
        for (u64 at = 2; at <= n; ++at) {
            static const u8 odd[] = {0, 1, 127, 128, 255};
            memset(bytes, 'a', 500);
            for (u64 i = 0; i < 10; ++i) {
                list[2 * i] = 30 * i;
                list[2 * i + 1] = 2 * (rnd(30) + 1);
            }
            u64 start = 300 + rnd(20), shape = 2 * n + 1, slot = 2 * rnd(10);
            memcpy(bytes + start, "\\n", 2);
            if (at < n) bytes[start + at] = odd[rnd(5)];
            document(bytes, start + n + (rnd(2) ? 0 : rnd(40)), (int)rnd(2));
            list[slot] = start;
            list[slot + 1] = shape;
            check(list, 10, BASIS, PRIME);
        }

    // Arguments outside the contract. None may touch memory or the totals.
    document(bytes, 5000, 0);
    for (u64 i = 0; i < 2 * SPANS; i += 2) {
        list[i] = rnd(4000);
        list[i + 1] = 2 * rnd(1000);
    }
    const u64 wild[][2] = {
        {5001, 0}, {5000, 2}, {0, 2 * 5001}, {4999, 4}, {~0ull, 0}, {~0ull, 2}, {~0ull - 7, 32}, {1, ~0ull},
        {1, ~0ull - 1}, {16, 2 * (~0ull >> 1)}, {1ull << 63, 2}, {4990, 2 * 11}, {5000, 1ull << 63}, {~0ull, ~0ull},
        // These start well inside the text and have an ordinary size.
        {4984, 2 * 17}, {4900, 2 * 101}, {4000, 2 * 1001}, {1000, 2 * 4001}, {4970, 2 * 31 + 1}};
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
    // Every number of short strings, in one run and mixed with longer ones, so
    // that a queue of each size is hashed. Text and spans end at a page.
    for (u64 i = 0; i < 3000; ++i) bytes[i] = (u8)(1 + rnd(255));
    for (u64 count = 8; count <= 200; ++count)
        for (int round = 0; round < 12; ++round) {
            document(bytes + rnd(100), 300 + rnd(1000), round & 1);
            for (u64 i = 0; i < count; ++i) {
                u64 n = round % 3 && !rnd(5) ? 17 + rnd(200) : rnd(round % 4 ? 17 : 9);
                list[2 * i] = length(doc) - n - (rnd(4) ? rnd(length(doc) - n + 1) : 0);
                list[2 * i + 1] = 2 * n;
            }
            check(list, count, round % 5 ? BASIS : rnd(~0ull), round % 6 ? PRIME : 2 * rnd(~0ull >> 1) + 1);
        }
    // Most work must not reach the body.
    document(bytes, 20000, 0);
    for (u64 i = 0; i < 1000; ++i) {
        list[2 * i] = rnd(15000);
        list[2 * i + 1] = 2 * pick(3);
    }
    delegated = 0;
    check(list, 1000, BASIS, PRIME);
    assert(delegated == 0 && byte_calls == 0);
    // Nor must escapes in ASCII text, which the byte entry copies.
    for (u64 i = 0; i < 20000; ++i) bytes[i] = (u8)(i % 7 ? 'a' + i % 26 : '\\');
    for (u64 i = 1; i < 20000; i += 7) bytes[i] = 'n';
    document(bytes, 20000, 1);
    for (u64 i = 0; i < 1000; ++i) {
        list[2 * i] = 7 * rnd(2000);
        list[2 * i + 1] = 14 * rnd(i % 9 ? 30 : 585) + 1;
    }
    check(list, 1000, BASIS, PRIME);
    assert(delegated == 0 && byte_calls == 0);
    puts("ok");
    return 0;
}
