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
extern void k_find(void);
static _Atomic word checks, bodies;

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

// Linear time reference, and the fallback of the kernel under test.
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
// .Nfind_body arrives here. Nothing that starts before the new start may match.
word find_body(word ref, word start, bytes needle) {
    size_t n;
    bytes p = resolve(ref, &n);
    atomic_fetch_add_explicit(&bodies, 1, memory_order_relaxed);
    return kmp(p, n, start, needle, ((word *)needle)[-1]);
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

static _Thread_local area hay, pin;
static void areas(void) { if (!hay.low) hay = guarded(ROOM), pin = guarded(ROOM); }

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
// from the beginning. The bound leaves room for the C fallback.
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
        if (used > 40 * (n + m) + 1000000) {
            fprintf(stderr, "find took %llu instructions for kind %d and %zu bytes\n", used, kind, m);
            exit(1);
        }
    }
}

int main(void) {
    parallel("find small", 131, find_small);
    parallel("find last", 131, find_last);
    parallel("find random", 600, find_random);
    find_edges();
    if (!bodies) { fprintf(stderr, "no search reached the Vela body\n"); return 1; }
    find_linear();
    printf("checks %llu\n", checks);
    return 0;
}
