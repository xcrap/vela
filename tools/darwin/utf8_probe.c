// Compare the scalar and vector UTF-8 routines from utf8_probe.py with
// verdicts from Python's strict decoder and with the model below.
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef const uint8_t *bytes;
uint64_t old_text(bytes, uint64_t), new_text(bytes, uint64_t);
uint64_t old_as_text(uint64_t), new_as_text(uint64_t);
uint64_t old_scan(uint64_t, uint64_t, uint64_t), new_scan(uint64_t, uint64_t, uint64_t);
uint64_t new_core(bytes, uint64_t, uint64_t);
typedef uint64_t recorder(uint64_t, uint64_t, uint64_t, uint64_t *);
recorder old_text_registers, new_text_registers, old_as_text_registers, new_as_text_registers;
recorder old_scan_registers, new_scan_registers, new_core_registers;

#define VIEW (1ull << 63)
enum { SHORTEST = 19, PAGE = 16384, ROOM = 4 * PAGE };
static const uint8_t EDGES[] = {
    0x00, 0x01, 0x7f, 0x80, 0x8f, 0x90, 0x9f, 0xa0, 0xbf, 0xc0, 0xc1, 0xc2, 0xdf, 0xe0, 0xe1, 0xec,
    0xed, 0xee, 0xef, 0xf0, 0xf1, 0xf3, 0xf4, 0xf5, 0xf8, 0xff
};
enum { NEDGES = sizeof EDGES };
static _Atomic uint64_t checks;

static void fail(const char *what, bytes p, size_t n, int expected) {
    static atomic_flag once = ATOMIC_FLAG_INIT;
    if (atomic_flag_test_and_set(&once)) for (;;) pause();
    fprintf(stderr, "%s: expected %d for %zu bytes at address %% 64 = %d:",
            what, expected, n, (int)((uintptr_t)p % 64));
    for (size_t i = 0; i < n && i < 700; ++i) fprintf(stderr, " %02x", p[i]);
    fprintf(stderr, "\n");
    _exit(1);
}

// Decode to a scalar value and look at that, unlike any routine under test.
static int model(bytes p, size_t n, int nul) {
    static const uint32_t least[] = {0, 0, 0x80, 0x800, 0x10000};
    for (size_t i = 0; i < n;) {
        uint32_t lead = p[i], value;
        if (lead < 0x80) {
            if (!lead && !nul) return 0;
            ++i;
            continue;
        }
        size_t width = (size_t)__builtin_clz(~(lead << 24));
        if (width < 2 || width > 4 || width > n - i) return 0;
        value = lead & (0x7fu >> width);
        for (size_t j = 1; j < width; ++j) {
            if ((p[i + j] & 0xc0) != 0x80) return 0;
            value = value << 6 | (p[i + j] & 0x3f);
        }
        if (value < least[width] || value > 0x10ffff || value >> 11 == 0x1b) return 0;
        i += width;
    }
    return 1;
}

// Every route to the new code. strict rejects NUL and plain accepts it.
static void check_new(const char *what, bytes p, size_t n, int strict, int plain) {
    uint64_t view[2] = {n, (uint64_t)p};
    uint64_t tagged = (uint64_t)&view[1] | VIEW;
    if ((int)new_text(p, n) != strict) fail(what, p, n, strict);
    if ((int)new_as_text(tagged) != strict) fail(what, p, n, strict);
    if ((int)new_scan(tagged, 0, n) != plain) fail(what, p, n, plain);
    atomic_fetch_add_explicit(&checks, 3, memory_order_relaxed);
}
static void check_old(const char *what, bytes p, size_t n, int strict, int plain) {
    uint64_t view[2] = {n, (uint64_t)p};
    uint64_t tagged = (uint64_t)&view[1] | VIEW;
    if ((int)old_text(p, n) != strict) fail(what, p, n, strict);
    if ((int)old_as_text(tagged) != strict) fail(what, p, n, strict);
    if ((int)old_scan(tagged, 0, n) != plain) fail(what, p, n, plain);
}
static void check(const char *what, bytes p, size_t n) {
    int strict = model(p, n, 0), plain = model(p, n, 1);
    check_new(what, p, n, strict, plain);
    check_old(what, p, n, strict, plain);
}

// Whole characters only, exactly n bytes. Any shorter ones come first, so
// that four-byte characters touch whatever follows.
static void filler(uint8_t *p, size_t n, int wide) {
    static const char *const text[] = {"", "x", "\xc3\xa9", "\xe4\xba\xac", "\xf0\x9f\x9a\xa2"};
    if (!wide) { memset(p, 'a', n); return; }
    for (size_t i = 0; i < n;) {
        size_t width = (n - i) % 4 ? (n - i) % 4 : 4;
        memcpy(p + i, text[width], width);
        i += width;
    }
}

// A range can end right before an unreadable page or start right after one.
static uint8_t *guarded(void) {
    uint8_t *p = mmap(0, ROOM + 2 * PAGE, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (p == MAP_FAILED || mprotect(p, PAGE, PROT_NONE) || mprotect(p + PAGE + ROOM, PAGE, PROT_NONE)) abort();
    return p + PAGE;
}

static struct { _Atomic int next; int count; void (*job)(int); } pool;
static void *worker(void *unused) {
    (void)unused;
    for (int i; (i = atomic_fetch_add(&pool.next, 1)) < pool.count;) pool.job(i);
    return 0;
}
static void parallel(int count, void (*job)(int)) {
    pthread_t threads[8];
    pool.next = 0;
    pool.count = count;
    pool.job = job;
    // A busy machine may want fewer than eight.
    const char *some = getenv("UTF8_THREADS");
    int n = some && *some >= '1' && *some <= '8' ? *some - '0' : 8;
    for (int i = 0; i < n; ++i) if (pthread_create(&threads[i], 0, worker, 0)) abort();
    for (int i = 0; i < n; ++i) pthread_join(threads[i], 0);
}

// One bit per sequence, set when Python's strict decoder accepts it.
static uint8_t *verdicts;
enum { TWO = 1 << 8, THREE = TWO + (1 << 16), FOUR = THREE + (1 << 24), WHOLE = FOUR + 8192 * NEDGES * NEDGES, PAIRS = 256 };
static int accepted(size_t i) { return verdicts[i / 8] >> i % 8 & 1; }

static int has_nul(bytes p, int n) {
    for (int i = 0; i < n; ++i) if (!p[i]) return 1;
    return 0;
}

// Fill n bytes except for a gap of the given width.
static void around(uint8_t *p, size_t n, size_t at, size_t width, int wide) {
    filler(p, at, wide);
    filler(p + at + width, n - at - width, wide);
}

// Put one sequence at every offset from 0 to 63 of a 96-byte range.
static void embed(bytes seq, int width, int plain) {
    static _Thread_local uint8_t text[4][2][64][96];
    static _Thread_local int ready;
    if (!ready) {
        for (size_t w = 1; w <= 4; ++w) for (int wide = 0; wide < 2; ++wide) for (size_t at = 0; at < 64; ++at)
            around(text[w - 1][wide][at], 96, at, w, wide);
        ready = 1;
    }
    int strict = plain && !has_nul(seq, width);
    for (int wide = 0; wide < 2; ++wide) for (int at = 0; at < 64; ++at) {
        uint8_t *p = text[width - 1][wide][at];
        memcpy(p + at, seq, (size_t)width);
        if ((int)new_core(p, 96, 1) != strict) fail("embedded", p, 96, strict);
        // The two rules differ only on NUL. Test both everywhere for those
        // sequences, and allowing NUL at every seventh offset for others.
        if (strict == plain && at % 7) continue;
        if ((int)new_core(p, 96, 0) != plain) fail("embedded with NUL", p, 96, plain);
    }
    atomic_fetch_add_explicit(&checks, strict == plain ? 148 : 256, memory_order_relaxed);
}

static void alone(bytes seq, int width, int plain) {
    int strict = plain && !has_nul(seq, width);
    if (model(seq, (size_t)width, 1) != plain || model(seq, (size_t)width, 0) != strict)
        fail("model and Python", seq, (size_t)width, plain);
    check_old("scalar and Python", seq, (size_t)width, strict, plain);
    check_new("short and Python", seq, (size_t)width, strict, plain);
}

static void exhaustive(int a) {
    uint8_t seq[4] = {(uint8_t)a};
    alone(seq, 1, accepted((size_t)a));
    embed(seq, 1, accepted((size_t)a));
    for (int b = 0; b < 256; ++b) {
        seq[1] = (uint8_t)b;
        size_t two = (size_t)a << 8 | (size_t)b;
        alone(seq, 2, accepted(TWO + two));
        embed(seq, 2, accepted(TWO + two));
        for (int c = 0; c < 256; ++c) {
            seq[2] = (uint8_t)c;
            int ok = accepted(THREE + (two << 8 | (size_t)c));
            alone(seq, 3, ok);
            embed(seq, 3, ok);
        }
        if (a < 0xe0) continue;
        for (int c = 0; c < NEDGES; ++c) for (int d = 0; d < NEDGES; ++d) {
            seq[2] = EDGES[c]; seq[3] = EDGES[d];
            int ok = accepted(FOUR + ((two - 0xe000) * NEDGES + (size_t)c) * NEDGES + (size_t)d);
            alone(seq, 4, ok);
            embed(seq, 4, ok);
        }
    }
}

// scan.utf8 has its own path for the shortest ranges. Put a sequence at
// every place of each of them. turn moves the range between the end of a
// page, the start of one and every alignment in the middle. An unreadable
// page follows or precedes the first two, and the bytes around the others
// would complete or spoil a character.
static void everywhere(uint8_t *page, bytes seq, size_t width, int plain, unsigned turn, int both) {
    static const uint8_t outside[] = {0x80, 0xbf, 0xc3, 0xe2, 0xf0, 0xff, 0x00, 'a'};
    uint64_t count = 0;
    for (size_t n = width; n < SHORTEST; ++n) for (size_t at = 0; at + width <= n; ++at) for (int k = 0; k <= both; ++k) {
        int wide = (int)((turn + at + (unsigned)k) & 1);
        unsigned way = (turn + (unsigned)at + (unsigned)k) % 3;
        uint8_t *p = way == 0 ? page + ROOM - n : way == 1 ? page : page + 1024 + (turn + n) % 64;
        if (way == 2) { memset(p - 8, outside[turn % 8], 8); memset(p + n, outside[(turn + n) % 8], 8); }
        around(p, n, at, width, wide);
        memcpy(p + at, seq, width);
        uint64_t view[2] = {n, (uint64_t)p};
        if ((int)new_scan((uint64_t)&view[1] | VIEW, 0, n) != plain) fail("short range", p, n, plain);
        ++count;
    }
    atomic_fetch_add_explicit(&checks, count, memory_order_relaxed);
}

static void places(int a) {
    uint8_t *page = guarded(), seq[4] = {(uint8_t)a};
    unsigned turn = (unsigned)a * 7;
    everywhere(page, seq, 1, accepted((size_t)a), turn, 1);
    for (int b = 0; b < 256; ++b) {
        seq[1] = (uint8_t)b;
        size_t two = (size_t)a << 8 | (size_t)b;
        everywhere(page, seq, 2, accepted(TWO + two), ++turn, 1);
        for (int c = 0; c < 256; ++c) {
            seq[2] = (uint8_t)c;
            everywhere(page, seq, 3, accepted(THREE + (two << 8 | (size_t)c)), ++turn, 0);
        }
    }
    munmap(page - PAGE, ROOM + 2 * PAGE);
}

// Python decoded every sequence of four bytes that starts with one of the
// 256 pairs which a character of that length can have. They come first.
static void fours(int i) {
    uint8_t *page = guarded(), seq[4];
    unsigned turn = (unsigned)i;
    seq[0] = (uint8_t)(i < 48 ? 0xf0 : 0xf1 + (i - 48) / 64);
    seq[1] = (uint8_t)(i < 48 ? 0x90 + i : 0x80 + (i - 48) % 64);
    for (int rest = 0; rest < 1 << 16; ++rest) {
        seq[2] = (uint8_t)(rest >> 8);
        seq[3] = (uint8_t)rest;
        everywhere(page, seq, 4, accepted(WHOLE + ((size_t)i << 16 | (size_t)rest)), ++turn, 0);
    }
    munmap(page - PAGE, ROOM + 2 * PAGE);
}

// Any four boundary bytes, which may also be parts of two or three characters.
static void edges(int i) {
    uint8_t *page = guarded(), seq[4] = {EDGES[i]};
    unsigned turn = (unsigned)i;
    for (int k = 0; k < NEDGES * NEDGES * NEDGES; ++k) {
        seq[1] = EDGES[k / NEDGES / NEDGES];
        seq[2] = EDGES[k / NEDGES % NEDGES];
        seq[3] = EDGES[k % NEDGES];
        everywhere(page, seq, 4, model(seq, 4, 1), ++turn, 1);
    }
    munmap(page - PAGE, ROOM + 2 * PAGE);
}

// Python's verdict on any four bytes: one character, or shorter texts that
// it accepted by themselves.
static int four(size_t s) {
    size_t a = s >> 24, pair = s >> 16;
    if (pair >= 0xf090 && pair < 0xf490 && (pair & 0xc0) == 0x80) {
        size_t i = pair < 0xf100 ? pair - 0xf090 : 48 + 64 * (a - 0xf1) + (pair & 63);
        return accepted(WHOLE + (i << 16 | (s & 0xffff)));
    }
    return (accepted(a) && accepted(THREE + (s & 0xffffff))) ||
           (accepted(TWO + pair) && accepted(TWO + (s & 0xffff))) ||
           (accepted(THREE + (s >> 8)) && accepted(s & 255));
}

// All 2^32 sequences of four bytes, each at one of the 120 places that the
// ranges of 4 to 18 bytes have. UTF8_ALL=1 asks for this longer run.
static void all(int a) {
    uint8_t *page = guarded();
    size_t length[120], place[120], count = 0;
    for (size_t n = 4; n < SHORTEST; ++n) for (size_t at = 0; at + 4 <= n; ++at) { length[count] = n; place[count++] = at; }
    if (count != 120) abort();
    for (size_t k = 0; k < 1 << 24; ++k) {
        size_t s = (size_t)a << 24 | k, n = length[s % 120], at = place[s % 120];
        uint32_t seq = __builtin_bswap32((uint32_t)s);
        uint8_t *p = k >> 8 & 1 ? page : page + ROOM - n;
        around(p, n, at, 4, k >> 9 & 1);
        memcpy(p + at, &seq, 4);
        uint64_t view[2] = {n, (uint64_t)p};
        int plain = four(s);
        if ((int)new_scan((uint64_t)&view[1] | VIEW, 0, n) != plain) fail("any four bytes", p, n, plain);
    }
    atomic_fetch_add_explicit(&checks, 1 << 24, memory_order_relaxed);
    munmap(page - PAGE, ROOM + 2 * PAGE);
}

// The same boundary sequences across the 64-byte and 256-byte loops, with
// long enough surroundings to enter, repeat and leave both of them.
static void loops(int at) {
    enum { LONG = 900 };
    uint8_t *p = guarded() + ROOM - LONG, seq[4];
    for (int width = 1; width <= 4; ++width) for (int wide = 0; wide < 2; ++wide) {
        around(p, LONG, (size_t)at, (size_t)width, wide);
        int count = 1;
        for (int i = 0; i < width; ++i) count *= NEDGES;
        // Every fifth of the longest ones, starting at a different place.
        for (int k = width == 4 ? at % 5 : 0; k < count; k += width == 4 ? 5 : 1) {
            for (int i = 0, rest = k; i < width; ++i, rest /= NEDGES) seq[i] = EDGES[rest % NEDGES];
            memcpy(p + at, seq, (size_t)width);
            int plain = model(seq, (size_t)width, 1), strict = plain && !has_nul(seq, width);
            if ((int)new_core(p, LONG, 1) != strict) fail("loops", p, LONG, strict);
            if ((int)new_core(p, LONG, 0) != plain) fail("loops with NUL", p, LONG, plain);
            atomic_fetch_add_explicit(&checks, 2, memory_order_relaxed);
        }
    }
}

static const char *const VALID[] = {
    "\xc2\x80", "\xc3\xa9", "\xdf\xbf", "\xe0\xa0\x80", "\xe4\xba\xac", "\xed\x9f\xbf", "\xee\x80\x80",
    "\xef\xbf\xbf", "\xf0\x90\x80\x80", "\xf0\x9f\x9a\xa2", "\xf4\x8f\xbf\xbf"
};
enum { NVALID = sizeof VALID / sizeof *VALID };

// Every order of ASCII and other 64-byte blocks, so that the vector code
// takes each route between its loops. Damage the text around every border
// between blocks, where one loop hands over to the next. After a wide
// start the blocks follow the first vector, and after an ASCII start they
// follow the widest loop.
static void switches(int pattern) {
    enum { BLOCKS = 8 };
    static const size_t tails[] = {0, 5, 37};
    uint8_t *page = guarded(), whole[128 + 64 * BLOCKS + 37];
    for (int wide = 0; wide < 2; ++wide) {
        size_t lead = wide ? 16 : 128, tail = tails[pattern % 3], n = lead + 64 * BLOCKS + tail;
        uint8_t *p = page + ROOM - n;
        filler(whole, lead, wide);
        for (size_t i = 0; i < BLOCKS; ++i) filler(whole + lead + 64 * i, 64, pattern >> i & 1);
        filler(whole + lead + 64 * BLOCKS, tail, pattern & 1);
        memcpy(p, whole, n);
        for (size_t i = 0; i < BLOCKS; ++i) for (size_t back = 0; back < 6; ++back) {
            size_t at = lead + 64 * i - 4 + back;
            for (int k = 0; k < NEDGES * NEDGES + NVALID; ++k) {
                uint8_t pair[2] = {EDGES[k / NEDGES % NEDGES], EDGES[k % NEDGES]};
                const void *seq = pair;
                size_t width = 2;
                if (k >= NEDGES * NEDGES) {
                    seq = VALID[k - NEDGES * NEDGES];
                    width = strlen(seq);
                }
                memcpy(p + at, seq, width);
                int strict = model(p, n, 0), plain = strict || model(p, n, 1);
                if ((int)new_core(p, n, 1) != strict) fail("switches", p, n, strict);
                if ((int)new_core(p, n, 0) != plain) fail("switches with NUL", p, n, plain);
                memcpy(p + at, whole + at, width);
            }
        }
        atomic_fetch_add_explicit(&checks, BLOCKS * 6 * 2 * (NEDGES * NEDGES + NVALID), memory_order_relaxed);
    }
    munmap(page - PAGE, ROOM + 2 * PAGE);
}

// End at an unreadable page. Cut each character after every byte. Then let
// the missing bytes follow the range, where they must not complete it.
static void truncated(void) {
    uint8_t *page = guarded();
    for (int wide = 0; wide < 2; ++wide) for (int s = 0; s < NVALID; ++s) {
        size_t width = strlen(VALID[s]);
        for (size_t n = 1; n <= 700; ++n) for (size_t keep = 1; keep <= width && keep <= n; ++keep) {
            uint8_t *p = page + ROOM - n;
            filler(p, n - keep, wide);
            memcpy(p + n - keep, VALID[s], keep);
            check_new("cut at a page end", p, n, keep == width, keep == width);
            check_old("cut at a page end", p, n, keep == width, keep == width);
            p = page + 64;
            filler(p, n - keep, wide);
            memcpy(p + n - keep, VALID[s], width);
            check_new("completed outside", p, n, keep == width, keep == width);
            // Start inside the character, right after the unreadable page.
            memcpy(page, VALID[s] + width - keep, keep);
            filler(page + keep, n - keep, wide);
            check_new("cut at the start", page, n, keep == width, keep == width);
            // The rest of it directly before the range must not help.
            memcpy(p, VALID[s], width);
            p += width - keep;
            filler(p + keep, n - keep, wide);
            check_new("started outside", p, n, keep == width, keep == width);
        }
    }
}

static void bounds(void) {
    static const uint8_t outside[] = {0x00, 0x80, 0xbf, 0xc3, 0xe2, 0xf0, 0xff, 'a'};
    uint8_t *page = guarded();
    for (int wide = 0; wide < 2; ++wide) for (size_t n = 0; n <= 600; ++n) {
        filler(page, n, wide);
        check("after a page", page, n);
        for (size_t shift = 0; shift < 16; ++shift) {
            uint8_t *p = page + ROOM - n - shift;
            filler(p, n, wide);
            memset(p + n, 0xff, shift);
            check_new("before a page", p, n, 1, 1);
        }
        for (size_t shift = 0; shift < 128; shift += n < 200 ? 1 : 13) {
            uint8_t *p = page + 256 + shift;
            filler(p, n, wide);
            for (size_t k = 0; k < sizeof outside; ++k) {
                memset(p - 64, outside[k], 64);
                memset(p + n, outside[k], 64);
                check_new("unrelated neighbours", p, n, 1, 1);
            }
        }
    }
}

static void nuls(void) {
    uint8_t *page = guarded();
    for (int wide = 0; wide < 2; ++wide) for (size_t n = 1; n <= 600; ++n) {
        uint8_t *p = page + ROOM - n;
        for (size_t at = 0; at < n; ++at) {
            filler(p, at, wide);
            p[at] = 0;
            filler(p + at + 1, n - at - 1, wide);
            check_new("NUL", p, n, 0, 1);
            if (n < 100) check_old("NUL", p, n, 0, 1);
        }
    }
}

static uint64_t random_word(uint64_t *state) {
    *state ^= *state << 13;
    *state ^= *state >> 7;
    *state ^= *state << 17;
    return *state * 0x2545f4914f6cdd1dull;
}

static size_t compose(uint8_t *p, size_t n, uint64_t *seed) {
    size_t at = 0;
    while (at < n) {
        size_t run = random_word(seed) % 3 ? random_word(seed) % 12 : random_word(seed) % 400;
        uint64_t kind = random_word(seed) % 5;
        for (size_t i = 0; i < run && at < n; ++i) {
            const char *s = VALID[random_word(seed) % NVALID];
            char one[2] = {(char)(1 + random_word(seed) % 127), 0};
            if (kind < 2 || (kind == 2 && random_word(seed) % 8)) s = one;
            size_t width = strlen(s);
            if (at + width > n) { memset(p + at, '!', n - at); return n; }
            memcpy(p + at, s, width);
            at += width;
        }
    }
    return n;
}

static void fuzz(int job) {
    uint64_t seed = 0x9e3779b97f4a7c15ull * (uint64_t)(job + 1);
    uint8_t *page = guarded();
    uint64_t *plain = malloc(ROOM + 8);
    for (int round = 0; round < 30000; ++round) {
        size_t n = random_word(&seed) % (round % 4 ? 160 : 1800);
        uint8_t *p = round & 1 ? page + random_word(&seed) % 256 : page + ROOM - n;
        compose(p, n, &seed);
        if (model(p, n, 0) != 1) fail("composed text", p, n, 1);
        for (int change = 0; change < 4; ++change) {
            check("fuzz", p, n);
            // Plain buffers, inner ranges and ranges outside the data.
            plain[0] = n;
            memcpy(plain + 1, p, n);
            uint64_t view[2] = {n, (uint64_t)p}, tagged = (uint64_t)&view[1] | VIEW;
            uint64_t start = random_word(&seed) % (n + 3), stop = random_word(&seed) % (n + 3);
            int inside = start <= stop && stop <= n && model(p + start, stop - start, 1);
            if ((int)new_scan(tagged, start, stop) != inside || (int)old_scan(tagged, start, stop) != inside ||
                (int)new_scan((uint64_t)(plain + 1), start, stop) != inside) fail("inner range", p, n, inside);
            if ((int)new_as_text((uint64_t)(plain + 1)) != model(p, n, 0)) fail("plain buffer", p, n, 0);
            if (new_scan(tagged, 0, n + 1) || new_scan(tagged, ~0ull, ~0ull) || new_scan(tagged, 0, ~0ull) ||
                new_scan(tagged, 1, 0)) fail("invalid range", p, n, 0);
            if (!n) break;
            p[random_word(&seed) % n] = random_word(&seed) % 3 ? (uint8_t)random_word(&seed)
                                                               : EDGES[random_word(&seed) % NEDGES];
        }
    }
    free(plain);
}

// Each record is a length, Python's verdict and the bytes.
static void corpus(const char *path) {
    FILE *file = fopen(path, "rb");
    uint8_t *page = guarded(), head[3];
    size_t count = 0;
    if (!file) abort();
    while (fread(head, 1, 3, file) == 3) {
        size_t n = head[0] | (size_t)head[1] << 8;
        uint8_t *p = page + ROOM - n;
        if (fread(p, 1, n, file) != n) abort();
        int strict = head[2] && !memchr(p, 0, n);
        check_new("Python corpus", p, n, strict, head[2]);
        check_old("Python corpus", p, n, strict, head[2]);
        ++count;
    }
    fclose(file);
    printf("corpus %zu\n", count);
}

enum { WORDS = 32 + 64 };
static uint32_t general[7], vectors[7];

// Record which registers a routine changes. The low halves of v8 to v15
// belong to a C caller, but no routine should touch any part of them.
static void record(int id, recorder *run, uint64_t a, uint64_t b, uint64_t c, uint64_t expected, bytes p, size_t n) {
    uint64_t before[WORDS], state[WORDS];
    static uint64_t seed = 77;
    for (int i = 0; i < WORDS; ++i) state[i] = random_word(&seed);
    memcpy(before, state, sizeof state);
    run(a, b, c, state);
    if ((uint32_t)state[0] != expected) fail("recorded verdict", p, n, (int)expected);
    if (state[30] != state[31]) fail("stack pointer", p, n, (int)expected);
    if (id < 2 && (state[1] != (uint64_t)p || state[2] != n)) fail("x1 and x2", p, n, (int)expected);
    if (id >= 2 && id < 4 && expected && (state[1] != (uint64_t)p || state[2] != n)) fail("copy range", p, n, 1);
    for (int i = 3; i < 30; ++i) if (i != 18 && state[i] != before[i]) general[id] |= 1u << i;
    for (int i = 0; i < 32; ++i) if (memcmp(state + 32 + 2 * i, before + 32 + 2 * i, 16)) vectors[id] |= 1u << i;
}

static void registers(void) {
    uint64_t seed = 4242;
    uint8_t *page = guarded();
    for (int round = 0; round < 40000; ++round) {
        size_t n = random_word(&seed) % (round % 4 ? 130 : 1300);
        uint8_t *p = page + ROOM - n;
        compose(p, n, &seed);
        if (n && round & 1) p[random_word(&seed) % n] = (uint8_t)random_word(&seed);
        uint64_t view[2] = {n, (uint64_t)p}, tagged = (uint64_t)&view[1] | VIEW;
        uint64_t strict = (uint64_t)model(p, n, 0), plain = (uint64_t)model(p, n, 1);
        record(0, old_text_registers, (uint64_t)p, n, 0, strict, p, n);
        record(1, new_text_registers, (uint64_t)p, n, 0, strict, p, n);
        record(2, old_as_text_registers, tagged, 0, 0, strict, p, n);
        record(3, new_as_text_registers, tagged, 0, 0, strict, p, n);
        record(4, old_scan_registers, tagged, 0, n, plain, p, n);
        record(5, new_scan_registers, tagged, 0, n, plain, p, n);
        if (n >= SHORTEST) record(6, new_core_registers, (uint64_t)p, n, 1, strict, p, n);
    }
    static const char *const names[] = {
        "old_text", "new_text", "old_as_text", "new_as_text", "old_scan", "new_scan", "new_core"
    };
    for (int i = 0; i < 7; ++i) printf("registers %s %08x %08x\n", names[i], general[i], vectors[i]);
}

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    FILE *file = fopen(argv[1], "rb");
    size_t size = (WHOLE + ((size_t)PAIRS << 16) + 7) / 8;
    verdicts = malloc(size);
    if (!file || fread(verdicts, 1, size, file) != size) return 2;
    fclose(file);
    struct { const char *name; int count; void (*job)(int); void (*whole)(void); } groups[] = {
        {"truncated", 0, 0, truncated}, {"bounds", 0, 0, bounds}, {"nul", 0, 0, nuls},
        {"places", 256, places, 0}, {"fours", PAIRS, fours, 0}, {"edges", NEDGES, edges, 0},
        {"exhaustive", 256, exhaustive, 0}, {"loops", 600, loops, 0}, {"switches", 256, switches, 0}, {"fuzz", 16, fuzz, 0},
    };
    if (getenv("UTF8_ALL")) { parallel(256, all); printf("all %llu\n", (unsigned long long)checks); fflush(stdout); }
    for (size_t i = 0; i < sizeof groups / sizeof *groups; ++i) {
        checks = 0;
        if (groups[i].job) parallel(groups[i].count, groups[i].job);
        else groups[i].whole();
        printf("%s %llu\n", groups[i].name, (unsigned long long)checks);
        fflush(stdout);
    }
    corpus(argv[2]);
    registers();
    return 0;
}
