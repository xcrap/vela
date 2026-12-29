#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <inttypes.h>

static uint64_t start, values[5], sum;
static unsigned count;
static int active;

static uint64_t now_ns(void) {
#ifdef __APPLE__
    return clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
#else
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts)) abort();
    return (uint64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
#endif
}

uint64_t vx_ext_rounds(void) { return getenv("BVR_CHECK") ? 1 : 5; }
uint64_t vx_ext_opaque(uint64_t x) { return x; }

void vx_ext_begin(void) {
    if (active || count >= vx_ext_rounds()) abort();
    active = 1;
    if (vx_ext_rounds() > 1) start = now_ns();
}
void vx_ext_end(uint64_t checksum) {
    uint64_t stop = start ? now_ns() : 0;
    if (!active || (count && checksum != sum)) abort();
    active = 0;
    sum = checksum;
    values[count++] = stop - start;
}
void vx_ext_finish(const char *row) {
    if (active || count != vx_ext_rounds()) abort();
    for (unsigned i = 1; i < count; ++i) {
        uint64_t t = values[i];
        unsigned j = i;
        while (j && t < values[j-1]) { values[j] = values[j-1]; j--; }
        values[j] = t;
    }
    printf("ROW %s %" PRIu64 " %" PRIu64 "\n", row, sum, values[count / 2]);
}
