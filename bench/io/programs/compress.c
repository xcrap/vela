// zlib streams from C libraries, as a reference for the native programs.
// Usage: compress LEVEL FILE [OUTPUT]. Prints the stream's length and CRC-32.
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <unistd.h>
#ifdef LIBDEFLATE
#include <libdeflate.h>
#else
#include <zlib.h>
#endif

int main(int argc, char **argv) {
    if (argc < 3) return 2;
    int level = atoi(argv[1]), fd = open(argv[2], O_RDONLY);
    struct stat st;
    if (fd < 0 || fstat(fd, &st)) return 1;
    size_t n = (size_t)st.st_size, have = 0;
    unsigned char *in = malloc(n + 1);
    while (have < n) {
        ssize_t got = read(fd, in + have, n - have);
        if (got <= 0) return 1;
        have += (size_t)got;
    }
#ifdef LIBDEFLATE
    struct libdeflate_compressor *c = libdeflate_alloc_compressor(level);
    size_t room = libdeflate_zlib_compress_bound(c, n);
    unsigned char *out = malloc(room);
    size_t size = libdeflate_zlib_compress(c, in, n, out, room);
    unsigned crc = libdeflate_crc32(0, out, size);
    if (!size) return 1;
#else
    uLongf size = compressBound(n);
    unsigned char *out = malloc(size);
    if (compress2(out, &size, in, n, level) != Z_OK) return 1;
    unsigned crc = (unsigned)crc32(0, out, (uInt)size);
#endif
    printf("%zu %u\n", (size_t)size, crc);
    if (argc > 3) {
        FILE *f = fopen(argv[3], "wb");
        if (!f || fwrite(out, 1, size, f) != size || fclose(f)) return 1;
    }
    return 0;
}
