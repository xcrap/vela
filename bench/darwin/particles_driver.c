// Call the pinned Particles row in standalone Vela, Blood and Rust. Each
// implementation comes from its own object, so no call can be hoisted and
// no size can be folded into a kernel.
#include "blood.h"
#include <errno.h>
#include <inttypes.h>
#include <libproc.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

typedef uint64_t u64;
typedef u64 (*kernel)(u64, u64);

extern u64 particles(u64 n, u64 steps);
extern u64 rust_particles(u64 n, u64 steps);
extern u64 particles_reference(u64 n, u64 steps);
#ifdef PARTICLES_MOTION
#define SIX u64 x, u64 y, u64 vx, u64 vy, u64 n, u64 steps
extern u64 motion(SIX);
extern u64 rust_motion(SIX);
extern u64 motion_reference(SIX, int unsigned_wall);
#endif

enum { VELA, BLOOD, RUST, LANGS };
enum { SIZE = 4096, STEPS = 20000 };
static const char *names[] = {"vela", "blood", "rust"};
static const kernel run[] = {particles, blood_particles, rust_particles};
// The same balanced orders as bench/driver.c.
static const int orders[][LANGS] = {
    {VELA, BLOOD, RUST}, {BLOOD, RUST, VELA}, {RUST, VELA, BLOOD},
    {VELA, RUST, BLOOD}, {RUST, BLOOD, VELA}, {BLOOD, VELA, RUST}
};

// A refused Blood call returns zero and leaves a trap code.
static u64 settled(int lang, u64 result) {
    if (lang == BLOOD && blood_last_trap_code() != 0) {
        fprintf(stderr, "Blood trapped, code %d\n", blood_last_trap_code());
        exit(1);
    }
    return result;
}

static u64 call(int lang, u64 n, u64 steps) { return settled(lang, run[lang](n, steps)); }

static void check(int lang, u64 n, u64 steps, u64 expected) {
    const u64 result = call(lang, n, steps);
    if (result == expected) return;
    fprintf(stderr, "%s particles(%" PRIu64 ", %" PRIu64 ") returned %" PRIu64
                    ", expected %" PRIu64 "\n", names[lang], n, steps, result, expected);
    exit(1);
}

static u64 clock_ns(clockid_t id) {
    const u64 t = clock_gettime_nsec_np(id);
    if (!t) abort();
    return t;
}

// Instructions retired by this process, from the kernel. No privileges needed.
static u64 retired(void) {
    struct rusage_info_v4 info;
    if (proc_pid_rusage(getpid(), RUSAGE_INFO_V4, (rusage_info_t *)&info)) abort();
    return info.ri_instructions;
}

static u64 word(const char *s) {
    char *end;
    errno = 0;
    const u64 value = strtoull(s, &end, 10);
    if (errno || end == s || *end) {
        fprintf(stderr, "invalid number %s\n", s);
        exit(1);
    }
    return value;
}

// Odd tails, both sides of small vector widths and the pinned row.
static void preflight(u64 golden) {
    static const u64 sizes[] = {0, 1, 2, 3, 5, 7, 8, 9, 15, 16, 17, 31, 33, 63, 65};
    static const u64 lengths[] = {0, 1, 2, 3, 17, 1024, 4097};
    unsigned count = 0;
    for (size_t i = 0; i < sizeof sizes / sizeof *sizes; i++)
        for (size_t j = 0; j < sizeof lengths / sizeof *lengths; j++) {
            const u64 expected = particles_reference(sizes[i], lengths[j]);
            for (int lang = 0; lang < LANGS; lang++, count++)
                check(lang, sizes[i], lengths[j], expected);
        }
    if (particles_reference(SIZE, STEPS) != golden) {
        fprintf(stderr, "the reference disagrees with the pinned checksum\n");
        exit(1);
    }
    for (int lang = 0; lang < LANGS; lang++, count++) check(lang, SIZE, STEPS, golden);
    printf("verified,%u\n", count);
    fflush(stdout);
}

// Every call runs the complete pinned row, far longer than the 10 ms that
// bench/driver.c batches for. One call is one sample.
static int measure(int rounds, u64 golden) {
    for (int round = -1; round < rounds; round++) {
        const int *order = orders[(round + 1) % 6];
        u64 cpu[LANGS], wall[LANGS], count[LANGS];
        for (int j = 0; j < LANGS; j++) {
            const int lang = order[j];
            const u64 before = retired();
            const u64 start = clock_ns(CLOCK_UPTIME_RAW);
            const u64 cpu_start = clock_ns(CLOCK_THREAD_CPUTIME_ID);
            check(lang, SIZE, STEPS, golden);
            cpu[lang] = clock_ns(CLOCK_THREAD_CPUTIME_ID) - cpu_start;
            wall[lang] = clock_ns(CLOCK_UPTIME_RAW) - start;
            count[lang] = retired() - before;
        }
        // The first pass only warms the three implementations.
        if (round < 0) continue;
        printf("%d,%" PRIu64 ",%s/%s/%s", round, golden,
               names[order[0]], names[order[1]], names[order[2]]);
        const u64 *columns[] = {cpu, wall, count};
        for (int k = 0; k < 3; k++)
            for (int lang = 0; lang < LANGS; lang++) printf(",%" PRIu64, columns[k][lang]);
        printf("\n");
        fflush(stdout);
    }
    return 0;
}

// Subtract a call with no steps to leave out the setup and the digest.
static int count(u64 golden) {
    for (int lang = 0; lang < LANGS; lang++) {
        check(lang, SIZE, STEPS, golden);
        const u64 a = retired();
        call(lang, SIZE, 0);
        const u64 b = retired();
        check(lang, SIZE, STEPS, golden);
        const u64 c = retired();
        printf("%s,%" PRIu64 ",%" PRIu64 "\n", names[lang], b - a, c - b);
    }
    return 0;
}

// A size that cannot be allocated must stop the program. Leave quietly
// instead of writing a crash report for the expected abort.
static void refused(int sig) { _exit(100 + sig); }

static int one(const char *name, u64 n, u64 steps) {
    signal(SIGABRT, refused);
    signal(SIGTRAP, refused);
    signal(SIGILL, refused);
    for (int lang = 0; lang < LANGS; lang++) {
        if (strcmp(name, names[lang])) continue;
        printf("%" PRIu64 "\n", call(lang, n, steps));
        return 0;
    }
    return 1;
}

// Answer probes from the tests. Two words are a row size and a step count.
// Six are a start for motion. Print one line per probe.
static int serve(void) {
    char line[256];
    while (fgets(line, sizeof line, stdin)) {
        u64 v[6];
        int fields = 0;
        for (char *s = strtok(line, " \n"); s; s = strtok(NULL, " \n")) {
            if (fields == 6) return 1;
            v[fields++] = word(s);
        }
        if (fields == 2) {
            for (int lang = 0; lang < LANGS; lang++) printf("%" PRIu64 " ", call(lang, v[0], v[1]));
            printf("%" PRIu64 "\n", particles_reference(v[0], v[1]));
#ifdef PARTICLES_MOTION
        } else if (fields == 6) {
#define ALL v[0], v[1], v[2], v[3], v[4], v[5]
            printf("%" PRIu64 " ", motion(ALL));
            printf("%" PRIu64 " ", settled(BLOOD, blood_motion(ALL)));
            printf("%" PRIu64 " ", rust_motion(ALL));
            printf("%" PRIu64 " %" PRIu64 "\n", motion_reference(ALL, 0), motion_reference(ALL, 1));
#endif
        } else {
            return 1;
        }
        fflush(stdout);
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "serve")) return serve();
    if (argc == 5 && !strcmp(argv[1], "one")) return one(argv[2], word(argv[3]), word(argv[4]));
    if (argc == 3 && !strcmp(argv[1], "check")) {
        preflight(word(argv[2]));
        return 0;
    }
    if (argc == 3 && !strcmp(argv[1], "count")) return count(word(argv[2]));
    if (argc == 4 && !strcmp(argv[1], "time")) {
        const u64 rounds = word(argv[2]);
        if (rounds == 0 || rounds > 600 || rounds % 6) return 1;
        preflight(word(argv[3]));
        return measure((int)rounds, word(argv[3]));
    }
    return 1;
}
