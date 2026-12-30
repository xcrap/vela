// Time the scalar and vector UTF-8 routines on the same buffers in one
// process. utf8_bench.py builds and runs this. Every call checks its verdict.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef const uint8_t *bytes;
uint64_t old_text(bytes, uint64_t), new_text(bytes, uint64_t);
uint64_t old_as_text(uint64_t), new_as_text(uint64_t);
uint64_t old_scan(uint64_t, uint64_t, uint64_t), new_scan(uint64_t, uint64_t, uint64_t);
#ifdef RUST
uint64_t rust_text(bytes, size_t), rust_scan(bytes, size_t);
#endif

enum { TEXT, AS_TEXT, SCAN, TEXT_RUST, SCAN_RUST };
enum { ROUNDS = 9, LARGEST = 1 << 24 };

static uint64_t validate(int route, int fresh, bytes p, size_t n) {
    uint64_t view[2] = {n, (uint64_t)p};
    uint64_t tagged = (uint64_t)&view[1] | 1ull << 63;
    switch (route) {
        case TEXT: return fresh ? new_text(p, n) : old_text(p, n);
        case AS_TEXT: return fresh ? new_as_text(tagged) : old_as_text(tagged);
        case SCAN: return fresh ? new_scan(tagged, 0, n) : old_scan(tagged, 0, n);
#ifdef RUST
        case TEXT_RUST: return rust_text(p, n);
        case SCAN_RUST: return rust_scan(p, n);
#endif
    }
    abort();
}

static uint64_t cpu(void) { return clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID); }

// Repeat short inputs from rotating offsets of the corpus, so a branch
// predictor cannot learn one string. Ranges start and end on characters.
typedef struct { bytes data; size_t count, size, starts[64]; int valid; } input;

static double once(int route, int fresh, const input *in, size_t calls) {
    uint64_t sum = 0, begin = cpu();
    for (size_t i = 0; i < calls; ++i) {
        size_t k = i % in->count;
        sum += validate(route, fresh, in->data + in->starts[k], in->size);
    }
    uint64_t spent = cpu() - begin;
    if (sum != (in->valid ? calls : 0)) { fprintf(stderr, "wrong verdict\n"); exit(1); }
    return (double)spent / (double)calls;
}

static int order(const void *a, const void *b) {
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

static size_t calls_for(int route, int fresh, const input *in) {
    size_t calls = 1;
    while (once(route, fresh, in, calls) * (double)calls < 4e6) calls *= 2;
    return calls;
}

int main(int argc, char **argv) {
    static const char *const routes[] = {"text", "as_text", "scan_utf8", "rust_from_utf8_and_nul", "rust_from_utf8"};
    static const size_t sizes[] = {12, 24, 100, 1000, 65536, LARGEST};
    int count = 3;
#ifdef RUST
    count = 5;
#endif
    printf("{\"clock\": \"thread CPU\", \"rounds\": %d, \"rows\": [", ROUNDS);
    const char *comma = "";
    for (int file = 1; file < argc; ++file) {
        uint8_t *data = malloc(LARGEST);
        FILE *stream = fopen(argv[file], "rb");
        if (!stream || fread(data, 1, LARGEST, stream) != LARGEST) return 1;
        fclose(stream);
        const char *name = strrchr(argv[file], '/');
        name = name ? name + 1 : argv[file];
        for (size_t s = 0; s < sizeof sizes / sizeof *sizes; ++s) for (int broken = 0; broken < 2; ++broken) {
            input in = {data, sizes[s] == LARGEST ? 1 : 64, sizes[s], {0}, !broken};
            // Invalid input ends in a cut character. Both scan it all.
            if (broken && sizes[s] != LARGEST) continue;
            uint8_t *copy = malloc(in.count * in.size);
            for (size_t k = 0, at = 0; k < in.count; ++k) {
                size_t from = at, n = in.size;
                while ((data[from + n] & 0xc0) == 0x80 && in.count > 1) --n;
                memcpy(copy + k * in.size, data + from, n);
                memset(copy + k * in.size + n, '.', in.size - n);
                at = from + n;
                in.starts[k] = k * in.size;
            }
            if (broken) copy[in.size - 1] = 0xc3;
            in.data = copy;
            for (int route = 0; route < count; ++route) {
                double spent[2][ROUNDS] = {{0}};
                int versions = route < 3 ? 2 : 1;
                size_t calls[2];
                for (int v = 0; v < versions; ++v) calls[v] = calls_for(route, v, &in);
                // Alternate the two routines so drift affects both.
                for (int round = 0; round < ROUNDS; ++round) for (int v = 0; v < versions; ++v) {
                    int fresh = (v + round) % versions;
                    spent[fresh][round] = once(route, fresh, &in, calls[fresh]);
                }
                for (int v = 0; v < versions; ++v) qsort(spent[v], ROUNDS, sizeof(double), order);
                printf("%s\n{\"corpus\": \"%s\", \"bytes\": %zu, \"valid\": %s, \"route\": \"%s\"", comma,
                       name, in.size, in.valid ? "true" : "false", routes[route]);
                comma = ",";
                if (versions == 2) {
                    printf(", \"old_ns\": %.2f, \"new_ns\": %.2f, \"old_min_ns\": %.2f, \"new_min_ns\": %.2f}",
                           spent[0][ROUNDS / 2], spent[1][ROUNDS / 2], spent[0][0], spent[1][0]);
                } else printf(", \"ns\": %.2f, \"min_ns\": %.2f}", spent[0][ROUNDS / 2], spent[0][0]);
                fflush(stdout);
            }
            free(copy);
        }
        free(data);
    }
    printf("\n]}\n");
    return 0;
}
