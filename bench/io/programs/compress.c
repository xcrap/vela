// zlib streams from C libraries, as a reference for the native programs.
// Usage: compress LEVEL FILE [OUTPUT [SIZE]]. With SIZE, every SIZE bytes of the
// file become a stream of their own, and the library keeps its state between
// them. An OUTPUT of - writes nothing. Prints the length and CRC-32 of all streams.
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
    size_t piece = argc > 4 ? (size_t)atol(argv[4]) : n;
    FILE *file = argc > 3 && argv[3][0] != '-' ? fopen(argv[3], "wb") : NULL;
    size_t total = 0, at = 0;
#ifdef LIBDEFLATE
    struct libdeflate_compressor *c = libdeflate_alloc_compressor(level);
    size_t room = libdeflate_zlib_compress_bound(c, piece);
    uint32_t crc = 0;
#else
    z_stream z = {0};
    /* A window of 512 bytes is faster to set up and holds a short message. */
    int small = piece <= 512;
    if (deflateInit2(&z, level, Z_DEFLATED, small ? 9 : 15, small ? 3 : 8, Z_DEFAULT_STRATEGY) != Z_OK) return 1;
    size_t room = compressBound(piece);
    uLong crc = 0;
#endif
    unsigned char *out = malloc(room);
    do {
        size_t count = n - at < piece ? n - at : piece;
#ifdef LIBDEFLATE
        size_t size = libdeflate_zlib_compress(c, in + at, count, out, room);
        if (!size) return 1;
        crc = libdeflate_crc32(crc, out, size);
#else
        z.next_in = in + at, z.avail_in = (uInt)count, z.next_out = out, z.avail_out = (uInt)room;
        if (deflate(&z, Z_FINISH) != Z_STREAM_END) return 1;
        size_t size = room - z.avail_out;
        deflateReset(&z);
        crc = crc32(crc, out, (uInt)size);
#endif
        if (file && fwrite(out, 1, size, file) != size) return 1;
        total += size, at += count;
    } while (at < n);
    printf("%zu %u\n", total, (unsigned)crc);
    return file && fclose(file);
}
