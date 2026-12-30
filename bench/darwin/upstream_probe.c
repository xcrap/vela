// Check how the three upstream kernels treat memory that C lends them. The
// benchmark driver compares answers only. A kernel that wrote to its input,
// or read past it, could still return the right answer there.
//
// Usage: probe            run every check and print the number of calls
//        probe mismatch   pass a length that disagrees with the length word.
//                         The Vela wrapper has to stop the process.
#define _DARWIN_C_SOURCE
#include <inttypes.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef uint64_t u64;
typedef unsigned __int128 u128;

extern u64 vela_vec_sum_i64(const u64 *, size_t);
extern u64 vela_u64_to_str(const u64 *, size_t);
extern u64 vela_vec_index_write(u64);

enum { PAGES = 4 };
static const u64 PRIME = 0x100000001b3;
static const size_t lengths[] = {0, 1, 2, 3, 7, 8, 9, 63, 64, 65, 585, 586, 2047, 2048, 2049, 4097};
#define COUNT(a) (sizeof(a) / sizeof *(a))

// Writable words between two pages that always fault, and their contents.
static u64 *area, *pristine;
static size_t words, page;
static unsigned long calls;
static const char *volatile current = "setup";

static void die(const char *what) {
    fprintf(stderr, "probe: %s: %s\n", current, what);
    exit(1);
}

static void fault(int sig) {
    static const char text[] = ": touched memory outside its borrowed slice, or wrote to it\n";
    (void)sig;
    (void)!write(2, "probe: ", 7);
    (void)!write(2, current, strlen(current));
    (void)!write(2, text, sizeof text - 1);
    _exit(1);
}

static void protect(int mode) {
    if (mprotect(area, words * sizeof *area, mode)) die("mprotect failed");
}

static u64 mix(u64 x) {
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9;
    x = (x ^ (x >> 27)) * 0x94d049bb133111eb;
    return x ^ (x >> 31);
}

static u64 pattern(unsigned kind, size_t i) {
    static const u64 edges[] = {0, 1, 9, 10, 11, 99, 100, 101, UINT64_MAX, INT64_MAX,
                                UINT64_C(1) << 63, 999999999999999999, 1000000000000000000,
                                9999999999999999999u, 10000000000000000000u, 10000000000000000001u};
    switch (kind) {
        case 0: return mix(i + 1);
        case 1: return UINT64_MAX;
        case 2: return UINT64_C(1) << 63;
        default: return edges[i % COUNT(edges)];
    }
}

static void map_area(void) {
    page = (size_t)getpagesize();
    words = PAGES * page / sizeof *area;
    char *p = mmap(NULL, (PAGES + 2) * page, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (p == MAP_FAILED) die("mmap failed");
    area = (u64 *)(p + page);
    protect(PROT_READ | PROT_WRITE);
}


// Compute with 128 bits and keep the low half, unlike kernels.c.
static u64 wrap(u128 x) { return (u64)x; }

static u64 expected_sum(const u64 *p, size_t n) {
    u128 total = 0;
    while (n--) total += p[n];
    return wrap(total);
}

static u64 expected_text(const u64 *p, size_t n) {
    u64 acc = 0;
    for (size_t i = 0; i < n; ++i) {
        char s[24];
        int len = snprintf(s, sizeof s, "%" PRIu64, p[i]);
        acc = wrap((u128)(acc ^ (u64)len) * PRIME);
        acc = wrap((u128)(acc ^ ((u64)s[0] + (u64)s[len - 1])) * PRIME);
    }
    return acc;
}

static u64 expected_writes(u64 n) {
    u64 v[4096] = {0};
    for (u64 i = 0; i < n; ++i) v[wrap((u128)i * 7) % 4096] = i;
    return v[0] ^ v[4095];
}

static void call(u64 (*fn)(const u64 *, size_t), const u64 *data, size_t n, u64 answer) {
    // Twice, so state left behind by the first call would show.
    for (int i = 0; i < 2; ++i) {
        ++calls;
        if (fn(data, n) != answer) die("wrong answer");
        if (data[-1] != n) die("the length word changed");
    }
}

// Lend area[at .. at + n]. The word before it holds the length for the call.
static void lend(size_t at, size_t n) {
    u64 *data = area + at;
    u64 saved = data[-1];
    u64 sum = expected_sum(data, n), text = expected_text(data, n);
    data[-1] = n;
    // Read-only pages catch any store, even one that keeps the same value.
    // Writable pages match the benchmark driver, so compare every word too.
    for (int locked = 1; locked >= 0; --locked) {
        protect(locked ? PROT_READ : PROT_READ | PROT_WRITE);
        current = locked ? "vec_sum_i64 on read-only pages" : "vec_sum_i64 on writable pages";
        call(vela_vec_sum_i64, data, n, sum);
        current = locked ? "u64_to_str on read-only pages" : "u64_to_str on writable pages";
        call(vela_u64_to_str, data, n, text);
    }
    data[-1] = saved;
    if (memcmp(area, pristine, words * sizeof *area)) die("the input or a neighbouring word changed");
}

static void slices(unsigned kind) {
    // Word 0 follows a guard page, so position 1 also proves that nothing
    // before the length word is read. Position 2 is offset 0 in driver.c.
    static const size_t starts[] = {1, 2, 3, 4, 5, 9, 2046, 2047, 2048, 2049};
    for (size_t i = 0; i < words; ++i) area[i] = pristine[i] = pattern(kind, i);
    for (size_t k = 0; k < COUNT(lengths); ++k) {
        size_t n = lengths[k];
        for (size_t j = 0; j < COUNT(starts); ++j)
            if (starts[j] + n <= words) lend(starts[j], n);
        // The first word after this slice is on the second guard page. For
        // an empty slice the data pointer itself is not readable.
        lend(words - n, n);
    }
}

static void write_loop(u64 n) {
    current = "vec_index_write";
    ++calls;
    if (vela_vec_index_write(n) != expected_writes(n)) die("wrong answer");
}

// Each call allocates 4096 words. Together these ask for 256 MiB from an
// arena of 224 MiB, so they only finish if the runtime reclaims storage.
static void collect(void) {
    u64 n = 2 * words / 3;
    const u64 *data = area + 2;
    area[1] = n;
    protect(PROT_READ);
    u64 sum = expected_sum(data, n), text = expected_text(data, n);
    for (unsigned i = 0; i < 8192; ++i) {
        // An empty loop after a full one shows recycled words that were not cleared.
        write_loop(i % 2 ? 0 : 586 + i % 4096);
        if (i % 512 == 0) {
            current = "vec_sum_i64 between collections";
            call(vela_vec_sum_i64, data, n, sum);
            current = "u64_to_str between collections";
            call(vela_u64_to_str, data, n, text);
        }
    }
    protect(PROT_READ | PROT_WRITE);
    area[1] = pristine[1];
}

int main(int argc, char **argv) {
    signal(SIGBUS, fault);
    signal(SIGSEGV, fault);
    map_area();
    pristine = malloc(words * sizeof *pristine);
    if (!pristine) die("out of memory");
    if (argc == 2 && !strcmp(argv[1], "mismatch")) {
        current = "mismatched length";
        area[1] = 4;
        vela_vec_sum_i64(area + 2, 3);
        puts("returned");
        return 0;
    }
    if (argc != 1) return 1;

    static const u64 loops[] = {0, 1, 2, 585, 586, 4095, 4096, 4097, 4681, 4682, 65537};
    for (size_t i = 0; i < COUNT(loops); ++i) write_loop(loops[i]);
    for (unsigned kind = 0; kind < 4; ++kind) {
        slices(kind);
        collect();
        // Close these pages and use fresh ones. A pointer that a kernel kept
        // from an earlier call then faults. Never unmap the old pages, since
        // the system would hand out the same address again.
        current = "setup";
        protect(PROT_NONE);
        map_area();
    }
    free(pristine);
    printf("%lu\n", calls);
    return 0;
}
