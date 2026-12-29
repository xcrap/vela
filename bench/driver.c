// One executable, two clocks, calibrated batches. No process startup.
#ifdef __linux__
#define _POSIX_C_SOURCE 200809L
#endif
#include "blood.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef uint64_t u64;
typedef u64 (*kernel_fn)(u64, u64);
#ifdef __linux__
// Vela ELF symbols are isolated from C runtime and library names.
#define DECLARE(name) extern u64 name(u64 n, u64 seed) __asm__("vx_user." #name)
#else
#define DECLARE(name) extern u64 name(u64 n, u64 seed)
#endif
DECLARE(vela_fib);
DECLARE(vela_lcg);
DECLARE(vela_remainder);
DECLARE(vela_hailstone);
DECLARE(vela_strings);
DECLARE(vela_structs);
DECLARE(vela_heap);
DECLARE(vela_modules);
DECLARE(vela_signed);
DECLARE(vela_smooth);
DECLARE(vela_window);
DECLARE(vela_counts);
DECLARE(vela_packets);
#ifdef __linux__
#undef DECLARE
#define DECLARE(name) extern u64 name(u64 n, u64 seed)
#endif
DECLARE(rust_fib);
DECLARE(rust_lcg);
DECLARE(rust_remainder);
DECLARE(rust_hailstone);
DECLARE(rust_strings);
DECLARE(rust_structs);
DECLARE(rust_heap);
DECLARE(rust_modules);
DECLARE(rust_signed);
DECLARE(rust_smooth);
DECLARE(rust_window);
DECLARE(rust_counts);
DECLARE(rust_packets);

#ifdef __linux__
#define CLOCK_UPTIME_RAW CLOCK_MONOTONIC_RAW
static u64 clock_gettime_nsec_np(clockid_t which) {
    struct timespec ts;
    if (clock_gettime(which, &ts)) abort();
    return (u64)ts.tv_sec * 1000000000 + ts.tv_nsec;
}
#endif

// Independent reference implementations, evaluated outside the timed regions.
static u64 ref_fib(u64 n, u64 seed) {
    u64 a = seed, b = 1;
    while (n--) { u64 old = a; a = b; b += old; }
    return a;
}
static u64 ref_lcg(u64 n, u64 seed) {
    while (n--) seed = 1664525 * seed + 1013904223;
    return seed;
}
static u64 ref_remainder(u64 n, u64 seed) {
    for (u64 k = 0; k < n; k++) seed = (1009 * seed + k) % (257 + k % 4096);
    return seed;
}
static u64 ref_hailstone(u64 n, u64 seed) {
    u64 x = seed % 65536 + 1, hits = 0;
    for (u64 k = 0; k < n; k++) {
        if (x != 1) x = x % 2 ? 3 * x + 1 : x / 2;
        else { x = k % 65536 + 2; hits++; }
    }
    return x + hits;
}

static u64 ref_strings(u64 n, u64 seed) {
    u64 score = 0;
    for (u64 k = 0; k < n; k++) {
        char label[64];
        int bytes = snprintf(label, sizeof label, "Açores / %" PRIu64, seed + k);
        if (bytes < 0 || (size_t)bytes >= sizeof label) abort();
        score += (u64)bytes + (strstr(label, "17") != NULL);
    }
    return score;
}
static u64 ref_structs(u64 n, u64 seed) {
    u64 distance = seed;
    uint16_t speed = (uint16_t)seed;
    while (n--) {
        speed = (uint16_t)(speed + 17 + distance / 512);
        distance += speed;
    }
    return distance ^ speed;
}
static u64 ref_heap(u64 n, u64 seed) {
    uint8_t counts[32768] = {0};
    const u64 length = 256 << (seed % 8);
    while (n--) {
        seed = 1103515245 * seed + 12345;
        counts[(seed / 65536) % length]++;
    }
    u64 score = 0;
    for (u64 j = 0; j < length; j++) score = score * 257 + counts[j];
    return score;
}
static u64 ref_modules(u64 n, u64 seed) {
    u64 total = 0;
    for (u64 i = 0; i < n; i++, seed += 7919) {
        const u64 cents = seed % 32768;
        total += cents < 4000 ? 100 : 1 + (3 * cents - 1) / 100;
    }
    return total;
}

static u64 ref_signed(u64 n, u64 seed) {
    int64_t cursor = 0;
    u64 distance = 0;
    while (n--) {
        seed = 1664525 * seed + 1013904223;
        const int64_t target = (int64_t)((uint32_t)seed / 65536) - 32768;
        // Compute magnitude first. The signed result must round toward zero.
        const int64_t step = llabs(target - cursor) / 8;
        cursor += target < cursor ? -step : step;
        distance += (u64)step;
    }
    return distance;
}
static u64 ref_smooth(u64 n, u64 seed) {
    double mean = 0;
    u64 checksum = 0;
    while (n--) {
        seed = 1664525 * seed + 1013904223;
        const double sample = (uint32_t)seed / 65536;
        mean += (sample - mean) / 8.0;
        checksum += (u64)(mean * 65536.0);
    }
    return checksum;
}
static u64 ref_window(u64 n, u64 seed) {
    // Sum each term's contribution over all windows that contain it.
    const u64 width = 16 << (seed % 8);
    u64 checksum = 0;
    for (u64 left = n; left > 0; left--) {
        seed = 1664525 * seed + 1013904223;
        checksum += seed * (left < width ? left : width);
    }
    return checksum;
}
static u64 ref_counts(u64 n, u64 seed) {
    // Decimal formatting is injective for IDs 0..511, so direct addressing
    // provides a reference independent of string formatting and hashing.
    u64 freq[512] = {0};
    u64 checksum = 0;
    while (n--) {
        seed = 1664525 * seed + 1013904223;
        u64 id = (seed / 65536) % 512;
        checksum = 31 * checksum + ++freq[id];
    }
    for (size_t i = 0; i < 512; i++) checksum += (freq[i] != 0);
    return checksum;
}

// Stream the generator directly, independently of the implementations that
// allocate a buffer and then parse one packet at a time.
static u64 ref_packets(u64 n, u64 seed) {
    uint32_t state = (uint32_t)seed;
    u64 score = 0, sensor = 0, total = 0;
    for (u64 k = 0; k < n; k++) {
        state = 1664525u * state + 1013904223u;
        uint32_t byte = (state / 65536) % 256;
        if (k % 32 == 0) {
            sensor = byte;
            total = 0;
        } else {
            total += byte;
        }
        if (k % 32 == 31)
            score = 31 * score + (sensor == 255 ? 1 : 2 + sensor * 8192 + total);
    }
    return n % 32 == 0 ? score : 31 * score + 1;
}

enum { VELA, BLOOD, RUST, LANGS };
static const char *names[] = {"vela", "blood", "rust"};
static const int orders[][LANGS] = {
    {VELA, BLOOD, RUST}, {BLOOD, RUST, VELA}, {RUST, VELA, BLOOD},
    {VELA, RUST, BLOOD}, {RUST, BLOOD, VELA}, {BLOOD, VELA, RUST}
};
typedef struct {
    const char *name;
    u64 steps;
    kernel_fn reference;
    kernel_fn run[LANGS];
} workload;
#define WORK(name, steps) {#name, steps, ref_##name, {vela_##name, blood_##name, rust_##name}}
static const workload cases[] = {
    WORK(fib, 8000000), WORK(lcg, 4000000),
    WORK(remainder, 1000000), WORK(hailstone, 2000000),
    WORK(strings, 50000), WORK(structs, 3000000),
    WORK(heap, 2000000), WORK(modules, 2000000),
    WORK(signed, 1000000), WORK(smooth, 1000000),
    WORK(window, 2000000), WORK(counts, 50000), WORK(packets, 1048576)
};
#define LEN(x) (sizeof(x) / sizeof((x)[0]))

static void check(const workload *w, int lang, u64 n, u64 seed, u64 result, u64 expected) {
    if (lang == BLOOD && blood_last_trap_code() != 0) {
        fprintf(stderr, "Blood trapped in %s, code %d\n", w->name, blood_last_trap_code());
        exit(1);
    }
    if (result != expected) {
        fprintf(stderr, "%s_%s(%" PRIu64 ", %" PRIu64 ") returned %" PRIu64
                        ", expected %" PRIu64 "\n", names[lang], w->name, n, seed, result, expected);
        exit(1);
    }
}

int main(int argc, char **argv) {
    if (argc > 2 || (argc == 2 && strcmp(argv[1], "--check"))) return 1;
    const u64 lengths[] = {0, 1, 2, 7, 31, 64, 127, 997, 65537};
    const u64 seeds[] = {0, 1, 2, 3, 0xdeadbeef, 0xfedcba9876543210ULL, UINT64_MAX};
    for (size_t i = 0; i < LEN(cases); i++) {
        const workload *w = cases + i;
        for (size_t j = 0; j < LEN(lengths); j++) {
            for (size_t k = 0; k < LEN(seeds); k++) {
                const u64 n = lengths[j], seed = seeds[k], expected = w->reference(n, seed);
                for (int l = 0; l < LANGS; l++)
                    check(w, l, n, seed, w->run[l](n, seed), expected);
            }
        }
    }
    printf("verified,%zu\n", LEN(lengths) * LEN(seeds) * LEN(cases));

    if (argc == 2) return 0;

    // A pilot estimates the calls needed for >= 10 ms of thread CPU time.
    // The resulting batch size stays fixed per implementation and workload.
    const u64 max_batch = 65536, target_ns = 10000000;
    u64 batches[LEN(cases)][LANGS] = {0};
    // First pass warms each implementation. Each of six call orders then occurs
    // four times per workload. Move each workload to a new slot every round.
    for (int round = -1; round < 24; round++) {
        for (size_t slot = 0; slot < LEN(cases); slot++) {
            const size_t idx = (round + 1 + slot) % LEN(cases);
            const workload *w = cases + idx;
            const u64 seed = UINT64_C(0x82ad92c7) + (u64)(round + 1) * UINT64_C(0x100008007);
            // Small offsets exercise nonaligned loop tails, including near 64.
            const u64 n = w->steps + (round < 0 ? 0 : (round * 11 + 1) % 64);
            const u64 expected = w->reference(n, seed);
            const int *order = orders[(round + 1 + idx) % LEN(orders)];
            u64 elapsed[LANGS], cpu[LANGS];
            u64 *batch = batches[idx];
            for (int j = 0; j < LANGS; j++) {
                const int lang = order[j];
                kernel_fn f = w->run[lang];
                u64 calls = round < 0 ? 1 : batch[lang];
                for (;;) {
                    const u64 start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                    const u64 cpu_start = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID);
                    for (u64 k = 0; k < calls; k++)
                        check(w, lang, n, seed, f(n, seed), expected);
                    cpu[lang] = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID) - cpu_start;
                    elapsed[lang] = clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - start;
                    if (round >= 0) break;
                    if (cpu[lang] >= target_ns / 10 || calls == max_batch) {
                        if (cpu[lang] == 0) return 1;
                        u64 target = (target_ns * calls + cpu[lang] - 1) / cpu[lang];
                        batch[lang] = target < max_batch ? target : max_batch;
                        break;
                    }
                    calls *= 4;
                }
            }
            if (round >= 0)
                printf("%s,%d,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%s/%s/%s"
                       ",%" PRIu64 ",%" PRIu64 ",%" PRIu64
                       ",%" PRIu64 ",%" PRIu64 ",%" PRIu64
                       ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 "\n",
                       w->name, round, n, seed, expected,
                       names[order[0]], names[order[1]], names[order[2]],
                       batch[VELA], batch[BLOOD], batch[RUST],
                       cpu[VELA], cpu[BLOOD], cpu[RUST], elapsed[VELA], elapsed[BLOOD], elapsed[RUST]);
        }
    }
    return 0;
}
