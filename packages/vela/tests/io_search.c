// Compare the NEON search kernels with plain C loops. io_search.py links the
// kernels with the shims below. Every input ends right before an unreadable
// page or starts right after one, so a stray load stops the test.
#include <libproc.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef const uint8_t *bytes;
typedef uint64_t word;
#define VIEW (1ull << 63)
enum { PAGE = 16384, ROOM = 8 * PAGE };
extern void k_find(void), k_find_byte(void), k_find_last(void), k_count(void), k_equal(void), k_lines(void), k_contains(void);
static _Atomic word checks;

static word rng(word *s) {
    *s ^= *s << 13;
    *s ^= *s >> 7;
    *s ^= *s << 17;
    return *s * 0x2545f4914f6cdd1dull >> 11;
}

// Call a kernel like Vela code does, with known contents in every register
// that it must leave alone, and check them and sp afterwards.
word probe(void *entry, const word *args, word *state);
__asm__(".text\n.p2align 2\n.globl _probe\n_probe:\n"
        "stp x29, x30, [sp, #-176]!\n"
        "stp x19, x20, [sp, #16]\nstp x21, x22, [sp, #32]\nstp x23, x24, [sp, #48]\n"
        "stp x25, x26, [sp, #64]\nstp x27, x28, [sp, #80]\nstp d8, d9, [sp, #96]\n"
        "stp d10, d11, [sp, #112]\nstp d12, d13, [sp, #128]\nstp d14, d15, [sp, #144]\n"
        "str x2, [sp, #160]\nmov x16, x0\nmov x17, x1\nmov x9, x2\n"
        "ldp x19, x20, [x9]\nldp x21, x22, [x9, #16]\nldp x23, x24, [x9, #32]\n"
        "ldp x25, x26, [x9, #48]\nldp x27, x28, [x9, #64]\nldr x29, [x9, #80]\n"
        "ldp d8, d9, [x9, #96]\nldp d10, d11, [x9, #112]\nldp d12, d13, [x9, #128]\n"
        "ldp d14, d15, [x9, #144]\n"
        "ldp x0, x1, [x17]\nldp x2, x3, [x17, #16]\nldp x4, x5, [x17, #32]\n"
        "blr x16\n"
        "ldr x9, [sp, #160]\n"
        "stp x19, x20, [x9]\nstp x21, x22, [x9, #16]\nstp x23, x24, [x9, #32]\n"
        "stp x25, x26, [x9, #48]\nstp x27, x28, [x9, #64]\nstr x29, [x9, #80]\n"
        "stp d8, d9, [x9, #96]\nstp d10, d11, [x9, #112]\nstp d12, d13, [x9, #128]\n"
        "stp d14, d15, [x9, #144]\n"
        "ldp x19, x20, [sp, #16]\nldp x21, x22, [sp, #32]\nldp x23, x24, [sp, #48]\n"
        "ldp x25, x26, [sp, #64]\nldp x27, x28, [sp, #80]\nldp d8, d9, [sp, #96]\n"
        "ldp d10, d11, [sp, #112]\nldp d12, d13, [sp, #128]\nldp d14, d15, [sp, #144]\n"
        "ldp x29, x30, [sp], #176\nret\n");

static word call(void (*entry)(void), word a, word b, word c, word d, word e) {
    word args[6] = {a, b, c, d, e, 0}, state[20], before[20];
    for (int i = 0; i < 20; ++i) before[i] = state[i] = 0x9e3779b97f4a7c15ull * (i + 1);
    word got = probe((void *)entry, args, state);
    if (memcmp(before, state, sizeof state)) { fprintf(stderr, "a saved register changed\n"); _exit(1); }
    return got;
}

static void fail(const char *what, bytes p, size_t n, bytes q, size_t m, word start, word got, word want) {
    static atomic_flag once = ATOMIC_FLAG_INIT;
    if (atomic_flag_test_and_set(&once)) for (;;) pause();
    fprintf(stderr, "%s: got %llu, expected %llu, start %llu, address %% 64 = %d\n%zu bytes:", what, got, want,
            start, (int)((uintptr_t)p % 64), n);
    for (size_t i = 0; i < n && i < 400; ++i) fprintf(stderr, " %02x", p[i]);
    fprintf(stderr, "\nneedle of %zu:", m);
    for (size_t i = 0; i < m && i < 200; ++i) fprintf(stderr, " %02x", q[i]);
    fprintf(stderr, "\n");
    _exit(1);
}

// Linear time reference.
static word kmp(bytes p, size_t n, word start, bytes q, size_t m) {
    if (start > n || m > n - start) return n;
    if (!m) return start;
    uint32_t small[256], *prefix = m > 256 ? malloc(m * 4) : small;
    size_t k = 0;
    prefix[0] = 0;
    for (size_t i = 1; i < m; ++i) {
        while (k && q[i] != q[k]) k = prefix[k - 1];
        if (q[i] == q[k]) ++k;
        prefix[i] = (uint32_t)k;
    }
    k = 0;
    word found = n;
    for (size_t i = start; i < n; ++i) {
        while (k && p[i] != q[k]) k = prefix[k - 1];
        if (p[i] == q[k]) ++k;
        if (k == m) { found = i + 1 - m; break; }
    }
    if (prefix != small) free(prefix);
    return found;
}
static word naive(bytes p, size_t n, word start, bytes q, size_t m) {
    if (start > n || m > n - start) return n;
    for (size_t i = start; i + m <= n; ++i) {
        size_t j = 0;
        while (j < m && p[i + j] == q[j]) ++j;
        if (j == m) return i;
    }
    return n;
}

static bytes resolve(word ref, size_t *n) {
    word *d = (word *)(ref & ~VIEW);
    *n = d[-1];
    return ref & VIEW ? (bytes)d[0] : (bytes)d;
}

// The other Vela bodies. Only ranges that do not fit, empty ones and bytes
// above 255 arrive here, so that a kernel that gives up too often shows.
static void refused(const char *what, int expected) {
    if (!expected) { fprintf(stderr, "%s left a valid range to the Vela body\n", what); _exit(1); }
}
word find_body(word ref, word start, bytes needle) {
    size_t n;
    resolve(ref, &n);
    word m = ((word *)needle)[-1];
    refused("find", start > n || m > n - start || !m);
    return start > n || m > n - start ? n : start;
}
word find_byte_body(word ref, word start, word value) {
    size_t n;
    resolve(ref, &n);
    refused("findByte", start >= n || value > 255);
    return n;
}
word find_last_body(word ref, word stop, word value) {
    size_t n;
    resolve(ref, &n);
    refused("findLast", !stop || stop > n || value > 255);
    return n;
}
word count_body(word ref, word start, word stop, word value) {
    size_t n;
    resolve(ref, &n);
    refused("count", start >= stop || stop > n || value > 255);
    return 0;
}
word contains_body(bytes text, bytes needle) {
    word n = ((word *)text)[-1], m = ((word *)needle)[-1];
    refused("contains", !m || m > n);
    return !m;
}
word equal_body(word a, word b) {
    size_t n, m;
    resolve(a, &n);
    resolve(b, &m);
    refused("equal", n != m);
    return 0;
}
// Arrays end at an unreadable page too, and a stray store would change what
// lies in front of them.
static _Thread_local uint8_t *array_end;
// Another process can add line feeds to a mapped file while the kernel runs.
static _Thread_local uint8_t *change;
static _Thread_local size_t change_size;
word *new_array(word count) {
    word *p = (word *)array_end - count;
    p[-1] = count;
    p[-2] = 0x1234567890abcdef;
    for (word i = 0; i < count; ++i) p[i] = ~0ull;
    if (change) memset(change, 10, change_size);
    // The collector may change every register that a call may change.
    __asm__ volatile("movi v0.16b, #1\nmovi v5.16b, #1\nmovi v16.16b, #1\nmovi v17.16b, #1\n"
                     "mov x1, #1\nmov x2, #1\nmov x3, #1\nmov x5, #1\nmov x6, #1\nmov x9, #1\nmov x10, #1\n"
                     "mov x14, #1\nmov x15, #1\nmov x17, #1\n" ::: "v0", "v5", "v16", "v17", "x1", "x2", "x3",
                     "x5", "x6", "x9", "x10", "x14", "x15", "x17");
    return p;
}
word *lines_body(word ref) {
    size_t n;
    resolve(ref, &n);
    refused("lineLengths", !n || change);
    return change ? 0 : new_array(0);
}

typedef struct { uint8_t *low, *high; } area;   // usable bytes between two unreadable pages
static area guarded(size_t room) {
    uint8_t *p = mmap(0, room + 2 * PAGE, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (p == MAP_FAILED || mprotect(p, PAGE, PROT_NONE) || mprotect(p + PAGE + room, PAGE, PROT_NONE)) abort();
    return (area){p + PAGE, p + PAGE + room};
}
// A plain buffer needs its length in front of the bytes.
static word plain(uint8_t *p, size_t n) { memcpy(p - 8, &n, 8); return (word)p; }

static void check_find(bytes p, size_t n, word start, bytes q, size_t m, word want) {
    word view[3] = {n, (word)p, 0};
    word got = call(k_find, (word)&view[1] | VIEW, start, (word)q, 0, 0);
    if (got != want) fail("find", p, n, q, m, start, got, want);
    atomic_fetch_add_explicit(&checks, 1, memory_order_relaxed);
    // A string has its length in front, which may be just after a guard page.
    if (start || (word)p % 16384 < 8) return;
    word before, size = n;
    memcpy(&before, p - 8, 8);
    memcpy((uint8_t *)p - 8, &size, 8);
    got = call(k_contains, (word)p, (word)q, 0, 0, 0);
    memcpy((uint8_t *)p - 8, &before, 8);
    if (got != (!m || want != n)) fail("contains", p, n, q, m, 0, got, want != n);
    atomic_fetch_add_explicit(&checks, 1, memory_order_relaxed);
}

static struct { _Atomic int next; int count; void (*job)(int); } pool;
static void *worker(void *unused) {
    (void)unused;
    for (int i; (i = atomic_fetch_add(&pool.next, 1)) < pool.count;) pool.job(i);
    return 0;
}
static void parallel(const char *name, int count, void (*job)(int)) {
    pthread_t threads[6];
    word before = checks;
    pool.next = 0;
    pool.count = count;
    pool.job = job;
    for (int i = 0; i < 6; ++i) if (pthread_create(&threads[i], 0, worker, 0)) abort();
    for (int i = 0; i < 6; ++i) pthread_join(threads[i], 0);
    printf("%s %llu\n", name, checks - before);
    fflush(stdout);
}

static _Thread_local area hay, pin, words;
static void areas(void) {
    if (!hay.low) hay = guarded(ROOM), pin = guarded(ROOM), words = guarded(8 * ROOM), array_end = words.high;
}

// The single byte functions, for one range of one buffer.
static void check_bytes(bytes p, size_t n, word start, word stop, int value) {
    word view[3] = {n, (word)p, 0}, ref = (word)&view[1] | VIEW;
    uint8_t c = (uint8_t)value;
    word first = n, last = n, count = 0;
    for (word i = start; i < n; ++i) if (p[i] == c) { first = i; break; }
    if (stop <= n) for (word i = stop; i-- > 0;) if (p[i] == c) { last = i; break; }
    if (start <= stop && stop <= n) for (word i = start; i < stop; ++i) count += p[i] == c;
    word got = call(k_find_byte, ref, start, (word)value, 0, 0);
    if (got != first) fail("findByte", p, n, &c, 1, start, got, first);
    got = call(k_find_last, ref, stop, (word)value, 0, 0);
    if (got != last) fail("findLast", p, n, &c, 1, stop, got, last);
    got = call(k_count, ref, start, stop, (word)value, 0);
    if (got != count) fail("count", p, n, &c, 1, start, got, count);
    atomic_fetch_add_explicit(&checks, 3, memory_order_relaxed);
}
static void check_lines(bytes p, size_t n) {
    word view[3] = {n, (word)p, 0}, next = 0, from = 0;
    word *got = (word *)call(k_lines, (word)&view[1] | VIEW, 0, 0, 0, 0);
    for (word i = 0; i < n; ++i) if (p[i] == 10) {
        if (got[next] != i - from) fail("lineLengths", p, n, p, 0, next, got[next], i - from);
        from = i + 1;
        ++next;
    }
    if (from < n && got[next++] != n - from) fail("last lineLengths", p, n, p, 0, next - 1, got[next - 1], n - from);
    if (got[-1] != next || got[-2] != 0x1234567890abcdef || (n && (uint8_t *)(got + next) != array_end))
        fail("lineLengths count", p, n, p, 0, 0, got[-1], next);
    atomic_fetch_add_explicit(&checks, 1, memory_order_relaxed);
}
static void check_equal(bytes p, bytes q, size_t n, size_t m, word want) {
    word a[3] = {n, (word)p, 0}, b[3] = {m, (word)q, 0};
    word got = call(k_equal, (word)&a[1] | VIEW, (word)&b[1] | VIEW, 0, 0, 0);
    if (got != want) fail("equal", p, n, q, m, 0, got, want);
    atomic_fetch_add_explicit(&checks, 1, memory_order_relaxed);
}

// Every length to 200 at every alignment of the end, and after the guard
// page, with no match, one match at each place, and many.
static void bytes_small(int n) {
    areas();
    word seed = 31 + (word)n;
    for (int align = 0; align < 80; ++align) {
        uint8_t *p = align < 64 ? hay.high - n - align : hay.low + align - 64;
        memset(p - (align < 64 ? 64 : 0), 10, (size_t)n + 64);   // matches outside the range
        memset(p, 'x', (size_t)n);
        check_bytes(p, (size_t)n, 0, (word)n, 10);
        for (int i = 0; i < n; i += align ? 7 : 1) {
            p[i] = 10;
            word a = rng(&seed) % (word)(n + 1), b = rng(&seed) % (word)(n + 1);
            check_bytes(p, (size_t)n, 0, (word)n, 10);
            check_bytes(p, (size_t)n, (word)i, (word)i + 1, 10);
            check_bytes(p, (size_t)n, (word)i + 1, (word)i, 10);
            check_bytes(p, (size_t)n, a < b ? a : b, a < b ? b : a, 10);
            check_lines(p, (size_t)n);
            p[i] = 'x';
        }
        for (int density = 1; density < 9; density += 3) {
            for (int i = 0; i < n; ++i) p[i] = rng(&seed) % (word)density ? 'x' : 10;
            word a = rng(&seed) % (word)(n + 2), b = rng(&seed) % (word)(n + 2);
            check_bytes(p, (size_t)n, a, b, 10);
            check_bytes(p, (size_t)n, b, a, 'x');
            check_bytes(p, (size_t)n, 0, (word)n, 10);
            check_lines(p, (size_t)n);
        }
    }
}
static void equal_small(int n) {
    areas();
    word seed = 99 + (word)n;
    for (int i = 0; i < 64 * 64; i += n % 3 ? 61 : 1) {
        uint8_t *p = hay.high - n - i % 64, *q = pin.high - n - i / 64;
        for (int k = 0; k < n; ++k) p[k] = q[k] = (uint8_t)rng(&seed);
        check_equal(p, q, (size_t)n, (size_t)n, 1);
        if (!n) continue;
        check_equal(p, q, (size_t)n, (size_t)n - 1, 0);
        for (int k = 0; k < (i < 200 ? n : 1); ++k) {
            int at = i < 200 ? k : (int)(rng(&seed) % (word)n);
            q[at] ^= (uint8_t)(1 << rng(&seed) % 8);
            check_equal(p, q, (size_t)n, (size_t)n, 0);
            q[at] = p[at];
        }
    }
}
static void bytes_random(int job) {
    areas();
    word seed = 4242 + (word)job * 131;
    for (int round = 0; round < 12; ++round) {
        size_t n = rng(&seed) % ROOM;
        uint8_t *p = hay.high - n;
        word rare = 1 + rng(&seed) % (round & 1 ? 3 : 5000);
        for (size_t i = 0; i < n; ++i) p[i] = rng(&seed) % rare ? (uint8_t)rng(&seed) : 10;
        word a = rng(&seed) % (n + 1), b = rng(&seed) % (n + 1);
        check_bytes(p, n, a < b ? a : b, a < b ? b : a, 10);
        check_bytes(p, n, 0, n, round & 2 ? 0 : 255);
        check_lines(p, n);
    }
    // Full lanes: every byte matches for longer than a lane can count.
    size_t n = ROOM - rng(&seed) % 300;
    uint8_t *p = hay.high - n;
    memset(p, 10, n);
    check_bytes(p, n, 0, n, 10);
    if (job % 50 == 0) check_lines(p, n);
}
// Ranges that wrap, reversed ranges and values that are not bytes.
static void bytes_edges(void) {
    areas();
    uint8_t *p = hay.high - 90;
    memset(p, 10, 90);
    word bad[] = {0, 1, 89, 90, 91, 1ull << 32, 1ull << 62, 1ull << 63, ~0ull - 90, ~0ull - 89, ~0ull};
    for (size_t i = 0; i < 11; ++i) for (size_t k = 0; k < 11; ++k) {
        word view[3] = {90, (word)p, 0}, ref = (word)&view[1] | VIEW, a = bad[i], b = bad[k];
        check_bytes(p, 90, a, b, 10);
        for (word value = 266; value; value <<= 7) {
            if (call(k_find_byte, ref, a, value, 0, 0) != 90 || call(k_find_last, ref, b, value, 0, 0) != 90 ||
                call(k_count, ref, a, b, value, 0)) fail("wide byte", p, 90, p, 0, a, value, 0);
        }
    }
    check_lines(hay.high, 0);
    // The array has one word, or a few, and ends at an unreadable page.
    for (size_t n = 2; n < 300; ++n) for (size_t lines = 0; lines < 3 && lines + 1 < n; ++lines) {
        uint8_t *q = hay.high - n;
        memset(q, 'x', n);
        memset(q, 10, lines);
        word view[3] = {n, (word)q, 0};
        change = q, change_size = n;
        word got = call(k_lines, (word)&view[1] | VIEW, 0, 0, 0, 0);
        change = 0;
        if (got) fail("changed data", q, n, q, 0, lines, got, 0);
    }
    memset(p, 10, 90);
    check_equal(hay.high, pin.high, 0, 0, 1);
    word view[3] = {90, (word)p, 0};
    memcpy(pin.high - 90, p, 90);
    if (call(k_equal, (word)&view[1] | VIEW, plain(pin.high - 90, 90), 0, 0, 0) != 1 ||
        call(k_count, plain(p, 90), 3, 90, 10, 0) != 87 || call(k_find_last, plain(p, 90), 90, 10, 0, 0) != 89 ||
        call(k_find_byte, plain(p, 90), 5, 10, 0, 0) != 5) fail("plain buffers", p, 90, p, 0, 0, 0, 0);
}

// Every length to 130 at every alignment of the end, and right after the
// guard page. A needle of each length sits at each place, and near misses
// around it differ in one byte.
static void find_small(int n) {
    areas();
    word seed = 77 + (word)n;
    for (int align = 0; align < 64; ++align) for (int m = 0; m <= n + 1 && m <= 70; ++m) {
        int letters = 1 + (int)(rng(&seed) % 4);
        uint8_t *q = pin.high - (m + 7) / 8 * 8;    // aligned like an allocation
        if (align & 1) q = pin.high - m;            // ending at the guard page
        for (int i = 0; i < m; ++i) q[i] = (uint8_t)('a' + rng(&seed) % letters);
        memcpy(q - 8, &(word){(word)m}, 8);
        uint8_t *p = align < 48 ? hay.high - n - align : hay.low + align - 48;
        for (int i = 0; i < n; ++i) p[i] = (uint8_t)('a' + rng(&seed) % letters);
        int kind = (int)(rng(&seed) % 4);
        if (m && m <= n && kind) {
            int at = (int)(rng(&seed) % (word)(n - m + 1));
            memcpy(p + at, q, (size_t)m);
            if (kind == 2) p[at + (int)(rng(&seed) % (word)m)] ^= 128;
        }
        word start = rng(&seed) % 3 ? 0 : rng(&seed) % (word)(n + 3);
        check_find(p, (size_t)n, start, q, (size_t)m, naive(p, (size_t)n, start, q, (size_t)m));
    }
}

// The last possible start, for each needle length and haystack length.
static void find_last(int n) {
    areas();
    for (int m = 1; m <= n; ++m) for (int gap = 0; gap < 2; ++gap) {
        uint8_t *p = hay.high - n - gap, *q = pin.high - m;
        memset(p, 'x', (size_t)n);
        memset(q, 'x', (size_t)m);
        q[m / 2] = 'y';
        memcpy(q - 8, &(word){(word)m}, 8);
        check_find(p, (size_t)n, 0, q, (size_t)m, (word)n);
        memcpy(p + n - m, q, (size_t)m);
        check_find(p, (size_t)n, 0, q, (size_t)m, (word)(n - m));
        check_find(p, (size_t)n, (word)(n - m), q, (size_t)m, (word)(n - m));
        check_find(p, (size_t)n, (word)(n - m) + 1, q, (size_t)m, (word)n);
    }
}

static void find_random(int job) {
    areas();
    word seed = 0x1234567 + (word)job * 977;
    for (int round = 0; round < 60; ++round) {
        size_t n = rng(&seed) % (round % 4 ? 3000 : 60000), m = 1 + rng(&seed) % (round % 3 ? 40 : 700);
        int letters = (int)(1 + rng(&seed) % (round & 1 ? 3 : 200)), period = (int)(1 + rng(&seed) % 90);
        uint8_t *q = pin.high - m, *p = round & 2 ? hay.high - n : hay.low + rng(&seed) % 64;
        for (size_t i = 0; i < n; ++i) p[i] = (uint8_t)(rng(&seed) % letters);
        // Periodic text makes long false matches.
        if (round % 5 == 0) for (size_t i = (size_t)period; i < n; ++i) p[i] = p[i - (size_t)period];
        if (m <= n && round % 7) memcpy(q, p + rng(&seed) % (n - m + 1), m);
        else for (size_t i = 0; i < m; ++i) q[i] = (uint8_t)(rng(&seed) % letters);
        if (round % 11 == 0) q[rng(&seed) % m] ^= 1;
        memcpy(q - 8, &(word){m}, 8);
        word at = rng(&seed) % 2 ? 0 : rng(&seed) % (n + 1);
        for (int hits = 0; hits < 50; ++hits) {
            word want = kmp(p, n, at, q, m);
            check_find(p, n, at, q, m, want);
            if (want == n) break;
            at = want + 1;
        }
    }
}

// Starts and lengths at the limits of a word, an empty buffer and a plain one.
static void find_edges(void) {
    areas();
    uint8_t *q = pin.high - 8, *p = hay.high - 40;
    memset(p, 'a', 40);
    memset(q, 'a', 8);
    for (word m = 0; m <= 8; ++m) {
        memcpy(q - 8, &m, 8);
        check_find(p, 40, ~0ull, q, m, 40);
        check_find(p, 40, 41, q, m, 40);
        check_find(p, 40, 40, q, m, 40);
        check_find(p, 40, 40 - m, q, m, 40 - m);
        check_find(hay.high, 0, 0, q, m, 0);
        for (word start = 0; start < 42; ++start) {
            word want = naive(p, 40, start, q, m), got = call(k_find, plain(p, 40), start, (word)q, 0, 0);
            if (got != want) fail("plain find", p, 40, q, m, start, got, want);
        }
    }
    memcpy(q - 8, &(word){~0ull}, 8);
    check_find(p, 40, 0, q, 8, 40);
}

static word instructions(void) {
    struct rusage_info_v4 info;
    if (proc_pid_rusage(getpid(), RUSAGE_INFO_V4, (rusage_info_t *)&info)) abort();
    return info.ri_instructions;
}
// Repetitive inputs must take a number of instructions that is linear in
// both lengths. These would take billions if each candidate were compared
// from the beginning. 
static void find_linear(void) {
    size_t n = 1 << 21;
    area big = guarded(n), pat = guarded(1 << 20);
    for (int kind = 0; kind < 6; ++kind) for (size_t m = 24; m <= 200000; m = m * 9 + 7) {
        uint8_t *p = big.low, *q = pat.high - m;
        memset(p, 'a', n);
        memset(q, 'a', m);
        if (kind == 0) q[m - 1] = 'b';
        if (kind == 1) q[0] = 'b';
        if (kind == 2) q[m / 2] = 'b';
        if (kind == 3) for (size_t i = m - 1; i < n; i += m) p[i] = 'b';   // a run one byte short each time
        if (kind == 4) { for (size_t i = 1; i < n; i += 2) p[i] = 'b';
                         for (size_t i = 1; i < m; i += 2) q[i] = 'b'; q[m - 2] ^= 3; }
        if (kind == 5) { for (size_t i = 0; i < n; ++i) p[i] = (uint8_t)('a' + __builtin_popcountll(i) % 2);
                         for (size_t i = 0; i < m; ++i) q[i] = (uint8_t)('a' + __builtin_popcountll(i) % 2); q[m - 1] ^= 3; }
        memcpy(q - 8, &(word){m}, 8);
        word want = kmp(p, n, 0, q, m), view[3] = {n, (word)p, 0};
        word before = instructions();
        word got = call(k_find, (word)&view[1] | VIEW, 0, (word)q, 0, 0);
        word used = instructions() - before;
        if (got != want) fail("linear find", p, n, q, m, 0, got, want);
        if (getenv("SHOW")) printf("kind %d needle %zu: %.2f instructions a byte\n", kind, m, (double)used / (double)(n + m));
        if (used > 40 * (n + m) + 1000000) {
            fprintf(stderr, "find took %llu instructions for kind %d and %zu bytes\n", used, kind, m);
            exit(1);
        }
    }
}

// The kernel remembers two bytes of a needle by its address. A later needle at
// the same address must not inherit offsets that suit only the earlier one.
static void find_reused(void) {
    size_t n = 1 << 21;
    uint8_t *p = guarded(n).low, *q = guarded(ROOM).high - 32;
    memset(p, 'a', n);
    memcpy(q - 8, &(word){32}, 8);
    word view[3] = {n, (word)p, 0};
    for (int round = 0; round < 4; ++round) {
        memset(q, 'a', 32);
        if (round & 1) q[31] = 'b'; else q[5] = 'q', q[6] = 'z';
        word before = instructions(), got = call(k_find, (word)&view[1] | VIEW, 0, (word)q, 0, 0);
        word used = instructions() - before;
        if (got != n) fail("reused needle", p, n, q, 32, 0, got, n);
        if (used > n) { fprintf(stderr, "a reused needle took %llu instructions\n", used); exit(1); }
    }
}

int main(void) {
    parallel("find small", 131, find_small);
    parallel("find last", 131, find_last);
    parallel("find random", 600, find_random);
    parallel("bytes small", 201, bytes_small);
    parallel("equal small", 201, equal_small);
    parallel("bytes random", 300, bytes_random);
    find_edges();
    bytes_edges();
    find_linear();
    find_reused();
    printf("checks %llu\n", checks);
    return 0;
}
