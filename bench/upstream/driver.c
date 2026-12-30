// One executable for all four native implementations. Keep implementations
// in separate translation units so repeated calls cannot be hoisted.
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
#ifdef __linux__
#define CLOCK_UPTIME_RAW CLOCK_MONOTONIC_RAW
static u64 clock_gettime_nsec_np(clockid_t which) {
    struct timespec ts;
    if (clock_gettime(which, &ts)) abort();
    return (u64)ts.tv_sec * 1000000000 + ts.tv_nsec;
}
#endif

typedef u64 (*kernel)(const u64 *, size_t);

static u64 sum(const u64 *p, size_t n) { return blood_vec_sum_i64(p, n, n); }
#define DECL(lang) \
    extern u64 lang##_vec_sum_i64(const u64 *, size_t); \
    extern u64 lang##_u64_to_str(const u64 *, size_t); \
    extern u64 lang##_vec_index_write(u64)
#ifdef __linux__
extern u64 vela_vec_sum_i64(const u64 *, size_t) __asm__("vx_user.vela_vec_sum_i64");
extern u64 vela_u64_to_str(const u64 *, size_t) __asm__("vx_user.vela_u64_to_str");
extern u64 vela_vec_index_write(u64) __asm__("vx_user.vela_vec_index_write");
#else
DECL(vela);
#endif
DECL(rust);
DECL(c);

#define WRITES(lang) \
    static u64 lang##_writes(const u64 *p, size_t n) { (void)p; return lang##_vec_index_write(n); }
WRITES(vela)
WRITES(blood)
WRITES(rust)
WRITES(c)

static const struct { const char *name; kernel f[4]; } rows[] = {
    {"vec_sum_i64", {vela_vec_sum_i64, sum, rust_vec_sum_i64, c_vec_sum_i64}},
    {"u64_to_str", {vela_u64_to_str, blood_u64_to_str, rust_u64_to_str, c_u64_to_str}},
    {"vec_index_write", {vela_writes, blood_writes, rust_writes, c_writes}}
};

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    FILE *fp = fopen(argv[1], "rb");
    if (!fp || fseek(fp, 0, SEEK_END)) return 1;
    long bytes = ftell(fp);
    if (bytes <= 0 || bytes % sizeof(u64)) return 1;
    rewind(fp);
    size_t count = bytes / sizeof(u64);
    // Leave room for the standalone vector length before a borrowed slice.
    // Keep every worker on the same aligned input and set the header off-clock.
    u64 *storage = calloc(count + 2, sizeof(u64));
    if (!storage) return 1;
    u64 *words = storage + 2;
    if (fread(words, sizeof(u64), count, fp) != count) return 1;
    fclose(fp);

    char name[32];
    size_t offset, n;
    unsigned lang, batch;
    u64 expected;
    while (scanf("%31s %u %zu %zu %" SCNu64 " %u", name, &lang, &offset, &n, &expected, &batch) == 6) {
        kernel fn = NULL;
        if (lang >= 4 || offset > count || n > count - offset) return 1;
        for (size_t i = 0; i < sizeof rows / sizeof *rows; ++i)
            if (!strcmp(rows[i].name, name)) fn = rows[i].f[lang];
        if (!fn) return 1;
        u64 *length = words + offset - 1;
        u64 saved = *length;
        if (lang == 0) *length = n;
        // A zero batch is a single untimed check.
        u64 wall = batch ? clock_gettime_nsec_np(CLOCK_UPTIME_RAW) : 0;
        u64 cpu = batch ? clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID) : 0;
        for (unsigned i = 0; i < (batch ? batch : 1); ++i) {
            u64 result = fn(words + offset, n);
            if (lang == 1 && blood_last_trap_code()) {
                fprintf(stderr, "Blood trapped in %s: %s\n", name, blood_last_trap_msg());
                return 1;
            }
            if (result != expected) {
                fprintf(stderr, "%s returned %" PRIu64 ", expected %" PRIu64 "\n", name, result, expected);
                return 1;
            }
        }
        if (batch) {
            cpu = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID) - cpu;
            wall = clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - wall;
        }
        if (lang == 0) *length = saved;
        printf("%" PRIu64 " %" PRIu64 "\n", cpu, wall);
        fflush(stdout);
    }
    free(storage);
    return ferror(stdin) || !feof(stdin);
}
