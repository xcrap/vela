// Vela supplies the allocation, offset and capacity.
#ifdef __linux__
#define _DEFAULT_SOURCE
#include <sys/mman.h>
#endif
#include <stdint.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdlib.h>
#include <sys/stat.h>

// Restrict the hint to complete pages inside the loan. The kernel can
// keep ordinary pages, including when transparent huge pages are disabled.
void vx_ext_preferHugePages(uint8_t *data, uint64_t n) {
#if defined(__linux__) && defined(MADV_HUGEPAGE)
    if (n < 2 * 1024 * 1024) return;
    long page = sysconf(_SC_PAGESIZE);
    if (page <= 0) return;
    size_t skip = (page - (uintptr_t)data % page) % page;
    if (skip >= n) return;
    size_t len = (n - skip) / page * page;
    if (len) (void)madvise(data + skip, len, MADV_HUGEPAGE);
#else
    (void)data;
    (void)n;
#endif
}

uint64_t vx_ext_sizeOfFile(const char *path) {
    struct stat s;
    if (stat(path, &s) || !S_ISREG(s.st_mode) || s.st_size < 0 || s.st_size > 67108864)
        exit(2);
    return (uint64_t)s.st_size;
}

// Read into the caller's span without an intermediate stdio buffer.
// Validate the open file itself and retry interrupted or partial reads.
static ssize_t read_part(int fd, uint8_t *to, size_t count) {
    ssize_t n;
    do { n = read(fd, to, count); } while (n < 0 && errno == EINTR);
    return n;
}

// Inflate checks each original's length but never reuses its contents.
// Read the complete file through the same cache-sized window each time.
// Length and EOF checks still cover the whole input, even after a short read.
static uint64_t load(const char *path, uint8_t *dst, uint64_t cap, uint64_t at, int discard) {
    if (at > cap) exit(2);
    int fd = open(path, O_RDONLY | O_NONBLOCK);
    struct stat s;
    if (fd < 0 || fstat(fd, &s) || !S_ISREG(s.st_mode) || s.st_size < 0 ||
        s.st_size > 67108864 || (uint64_t)s.st_size > cap - at) exit(2);
    size_t n = (size_t)s.st_size;
    const size_t window = 512 * 1024;
    size_t pos = 0;
    while (pos < n) {
        size_t count = n - pos;
        if (discard && count > window) count = window;
        ssize_t got = read_part(fd, dst + at + (discard ? 0 : pos), count);
        if (got <= 0) exit(2);
        pos += (size_t)got;
    }
    uint8_t extra;
    if (read_part(fd, &extra, 1) != 0 || close(fd)) exit(2);
    return n;
}

uint64_t vx_ext_loadPart(const char *path, uint8_t *dst, uint64_t cap, uint64_t at) {
    return load(path, dst, cap, at, 0);
}

uint64_t vx_ext_consumeFile(const char *path, uint8_t *dst, uint64_t cap) {
    return load(path, dst, cap, 0, 1);
}
