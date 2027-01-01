// Vela supplies the allocation, offset and capacity.
#ifdef __linux__
#define _DEFAULT_SOURCE
#include <sys/mman.h>
#include <unistd.h>
#endif
#include <stdint.h>
#include <stdio.h>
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

uint64_t vx_ext_loadPart(const char *path, uint8_t *dst, uint64_t cap, uint64_t at) {
    uint64_t n = vx_ext_sizeOfFile(path);
    if (at > cap || n > cap - at) exit(2);
    FILE *f = fopen(path, "rb");
    if (!f || fread(dst + at, 1, n, f) != n || fgetc(f) != EOF || ferror(f) || fclose(f))
        exit(2);
    return n;
}
