// Diagnostic wrappers linked only by codec_costs.py. Keep the providers,
// buffer allocations, timer and checksum validation in the measured program.
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <time.h>

void probe_begin(void);
void probe_end(uint64_t);
void probe_digest256(const uint8_t *, size_t, uint8_t *, size_t, uint64_t);
uint64_t probe_decompress(const uint8_t *, size_t, size_t, uint8_t *, size_t);

static uint64_t times[4];
static long faults[4];

static void mark(int index) {
    struct rusage usage;
    if (getrusage(RUSAGE_SELF, &usage)) abort();
    times[index] = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
    faults[index] = usage.ru_minflt;
}

void vx_ext_begin(void) {
    probe_begin();
    mark(0);
}

void vx_ext_digest256(const uint8_t *src, size_t n, uint8_t *dst, size_t cap, uint64_t mode) {
    mark(1);
    probe_digest256(src, n, dst, cap, mode);
    mark(2);
}

uint64_t vx_ext_decompress(const uint8_t *src, size_t cap, size_t n, uint8_t *dst, size_t limit) {
    mark(1);
    uint64_t result = probe_decompress(src, cap, n, dst, limit);
    mark(2);
    return result;
}

void vx_ext_end(uint64_t checksum) {
    mark(3);
    probe_end(checksum);
    for (int i = 1; i < 4; ++i)
        fprintf(stderr, "%" PRIu64 " %ld%c", times[i] - times[i-1],
                faults[i] - faults[i-1], i == 3 ? '\n' : ' ');
}
