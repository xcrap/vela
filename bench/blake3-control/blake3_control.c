// Compare the locked, unmodified C provider at page-relative input offsets.
#include <blake3.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

static uint64_t mix(uint64_t word) {
    uint64_t x = (word ^ (word >> 30)) * UINT64_C(0xbf58476d1ce4e5b9);
    uint64_t y = (x ^ (x >> 27)) * UINT64_C(0x94d049bb133111eb);
    return y ^ (y >> 31);
}

static uint64_t digest(const uint8_t *src, size_t n) {
    uint8_t out[32];
    blake3_hasher h;
    blake3_hasher_init(&h);
    blake3_hasher_update(&h, src, n);
    blake3_hasher_finalize(&h, out, sizeof out);
    uint64_t acc = 0;
    for (size_t j = 0; j < sizeof out; ++j) acc = acc * 257 + out[j];
    return acc;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    char *end;
    unsigned long offset = strtoul(argv[1], &end, 10);
    size_t page = (size_t)getpagesize(), n = 16u * 1024u * 1024u;
    if (*end || end == argv[1] || offset >= page) return 2;
    void *base = NULL;
    if (posix_memalign(&base, page, n + offset)) return 3;
    uint8_t *src = (uint8_t *)base + offset;
    if ((uintptr_t)src % page != offset) return 4;
    for (size_t i = 0; i < n; ++i) src[i] = (uint8_t)mix(i);
    uint64_t ns[5], checksum = 0;
    for (int i = 0; i < 5; ++i) {
        uint64_t start = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
        uint64_t result = digest(src, n);
        uint64_t elapsed = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW) - start;
        if ((i && result != checksum) || !elapsed) return 5;
        checksum = result;
        ns[i] = elapsed;
    }
    free(base);
    printf("CONTROL %lu %" PRIu64, offset, checksum);
    for (int i = 0; i < 5; ++i) printf(" %" PRIu64, ns[i]);
    puts("");
}
