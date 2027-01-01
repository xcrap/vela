// libc's memmem and memchr for search.vel. This is a library comparison.
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc != 6) return 2;
    int fd = open(argv[2], O_RDONLY);
    struct stat info;
    if (fd < 0 || fstat(fd, &info)) return 1;
    size_t n = (size_t)info.st_size, m = strlen(argv[3]), size = strtoull(argv[5], 0, 10);
    char *data = malloc(n + 1), *end = data + n;
    for (size_t got = 0; got < n;) {
        ssize_t k = read(fd, data + got, n - got);
        if (k <= 0) return 1;
        got += (size_t)k;
    }
    uint64_t count = 0, sum = 0;
    for (uint64_t r = strtoull(argv[4], 0, 10); r--;) {
        if (!strcmp(argv[1], "blocks")) {
            for (char *p = data; (size_t)(end - p) >= size; p += size) {
                char *at = memmem(p, size, argv[3], m);
                if (at) ++count, sum += (uint64_t)(at - data);
            }
            continue;
        }
        if (!strcmp(argv[1], "repeated")) {
            for (size_t i = 1; i < n / size; ++i)
                if (!memcmp(data + (i - 1) * size, data + i * size, size)) ++count, sum += i;
            continue;
        }
        if (!strcmp(argv[1], "contains")) {
            count += memmem(data, n, argv[3], m) != 0;
            continue;
        }
        int lines = !strcmp(argv[1], "lines");
        for (char *at = data; (at = m == 1 ? memchr(at, argv[3][0], (size_t)(end - at))
                                           : memmem(at, (size_t)(end - at), argv[3], m));) {
            ++count, sum += (uint64_t)(at - data);
            at += m;
            if (lines && !(at = memchr(at, '\n', (size_t)(end - at)))) break;
        }
    }
    printf("%llu %llu\n", count, sum);
    return 0;
}
