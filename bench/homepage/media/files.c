// File I/O only. Vela supplies the allocation, offset and capacity.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>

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
