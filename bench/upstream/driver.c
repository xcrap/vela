// One executable for all four native implementations. Keep implementations
// in separate translation units so repeated calls cannot be hoisted.
#include "blood.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef uint64_t u64;
typedef u64 (*kernel)(const u64 *, size_t);

static u64 sum(const u64 *p, size_t n) { return blood_vec_sum_i64(p, n, n); }
#define DECL(lang) \
    extern u64 lang##_vec_sum_i64(const u64 *, size_t); \
    extern u64 lang##_u64_to_str(const u64 *, size_t); \
    extern u64 lang##_vec_index_write(u64)
DECL(vela);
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
    u64 *words = malloc(bytes);
    if (!words || fread(words, sizeof(u64), count, fp) != count) return 1;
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
        printf("%" PRIu64 " %" PRIu64 "\n", cpu, wall);
        fflush(stdout);
    }
    free(words);
    return ferror(stdin) || !feof(stdin);
}
