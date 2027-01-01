// Runs the checksum kernels directly. Every range ends or starts beside an
// unmapped page, so a stray load faults. zlib supplies the expected values.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <zlib.h>
uint64_t kernel_crc32(const void *data, uint64_t start);
uint64_t kernel_adler32(const void *data, uint64_t start);
static uint64_t cell[4];
static uint64_t seed = 88172645463325252u;
static uint64_t next(void) { seed ^= seed << 13; seed ^= seed >> 7; return seed ^= seed << 17; }

// A read-only view is [length, address, owner] with bit 63 set on its pointer.
static const void *view(const uint8_t *p, uint64_t n) {
    cell[0] = n; cell[1] = (uint64_t)p; cell[2] = 0;
    return (const void *)((uint64_t)(cell + 1) | 1ull << 63);
}
static uint32_t adler(uint64_t start, const uint8_t *p, uint64_t n) {
    uint64_t a = (start & 65535) % 65521, b = (start >> 16 & 65535) % 65521;
    for (uint64_t i = 0; i < n; i++) { a = (a + p[i]) % 65521; b = (b + a) % 65521; }
    return (uint32_t)(b << 16 | a);
}
static void check(const uint8_t *p, uint64_t n, uint64_t start) {
    if (kernel_crc32(view(p, n), start) != crc32_z((uint32_t)start, p, n) ||
        kernel_adler32(view(p, n), start) != adler(start, p, n)) {
        printf("wrong checksum for %llu bytes from %llu\n", n, start);
        exit(1);
    }
}
int main(void) {
    size_t page = 16384, size = 40 * page, count = 0;
    uint8_t *map = mmap(0, size + 2 * page, PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0);
    if (map == MAP_FAILED || mprotect(map, page, 0) || mprotect(map + page + size, page, 0)) return 2;
    uint8_t *data = map + page, *end = data + size;
    // Starts that no checksum produces must act like their low 32 bits.
    uint64_t starts[] = {0, 1, ~0ull, 1ull << 32, 1ull << 63, 0xfff0fff0, 0xfff1fff1, 0xffffffff, 0xdeadbeef00000001};
    for (int fill = 0; fill < 3; fill++) {
        for (size_t i = 0; i < size; i++) data[i] = fill == 0 ? next() : fill == 1 ? 255 : i * 7 + (i >> 8);
        for (size_t n = 0; n <= 700; n++) {
            for (int i = 0; i < 9; i++) { check(data, n, starts[i]); check(end - n, n, starts[i]); }
            if (n <= 130 || n % 64 < 2) for (size_t at = 1; at < 64; at++) { check(data + at, n, next()); check(end - n - at, n, next()); }
        }
        for (int i = 0; i < 60; i++) { size_t n = next() % size, at = next() % (size - n + 1); check(data + at, n, next()); }
        for (int i = 0; i < 9; i++) check(data, size, starts[i]);
        count++;
    }
    printf("ok %zu\n", count);
}
