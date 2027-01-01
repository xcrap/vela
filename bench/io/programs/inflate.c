// C libraries, as a reference for the native programs. Built with -DLIBDEFLATE
// or against Apple's zlib. Usage: inflate raw|gzip|stream|crc32|adler32 FILE SIZE REPEAT [OUTPUT].
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#ifdef LIBDEFLATE
#include <libdeflate.h>
#else
#include <zlib.h>
#endif

int main(int argc, char **argv) {
    if (argc < 5) return 2;
    int fd = open(argv[2], O_RDONLY), gzip = !strcmp(argv[1], "gzip");
    struct stat st;
    if (fd < 0 || fstat(fd, &st)) return 1;
    size_t n = (size_t)st.st_size, have = 0, size = strtoull(argv[3], 0, 10), got = 0;
    long repeat = atol(argv[4]);
    unsigned char *in = malloc(n + 1), *out;
    while (have < n) {
        ssize_t r = read(fd, in + have, n - have);
        if (r <= 0) return 1;
        have += (size_t)r;
    }
    if (strstr(argv[1], "32")) {
        int crc = argv[1][0] == 'c';
        uint32_t sum = !crc;
        for (long i = 0; i < repeat; i++)
#ifdef LIBDEFLATE
            sum = crc ? libdeflate_crc32(sum, in, n) : libdeflate_adler32(sum, in, n);
#else
            sum = (uint32_t)(crc ? crc32_z(sum, in, n) : adler32_z(sum, in, n));
#endif
        printf("%zu %u\n", n, sum);
        return 0;
    }
#ifndef LIBDEFLATE
    if (!strcmp(argv[1], "stream")) {  // pieces of 64 KiB in and out
        enum { PIECE = 65536 };
        z_stream z = {0};
        out = malloc(PIECE);
        if (inflateInit2(&z, 31)) return 1;
        for (long i = 0; i < repeat; i++) {
            size_t at = 0;
            int status = Z_OK;
            inflateReset(&z);
            while (status == Z_OK) {
                if (!z.avail_in) { z.avail_in = (uInt)(n - at < PIECE ? n - at : PIECE); z.next_in = in + at; at += z.avail_in; }
                z.next_out = out; z.avail_out = PIECE;
                status = inflate(&z, Z_NO_FLUSH);
            }
            if (status != Z_STREAM_END) return 1;
            got = z.total_out;
        }
        printf("%zu\n", got);
        return 0;
    }
#endif
    out = calloc(size + 1, 1);
#ifdef LIBDEFLATE
    struct libdeflate_decompressor *d = libdeflate_alloc_decompressor();
    for (long i = 0; i < repeat; i++)
        if (gzip ? libdeflate_gzip_decompress(d, in, n, out, size, &got) : libdeflate_deflate_decompress(d, in, n, out, size, &got)) return 1;
#else
    z_stream z = {0};
    if (inflateInit2(&z, gzip ? 31 : -15)) return 1;
    for (long i = 0; i < repeat; i++) {
        inflateReset(&z);
        z.next_in = in; z.avail_in = (uInt)n; z.next_out = out; z.avail_out = (uInt)size;
        if (inflate(&z, Z_FINISH) != Z_STREAM_END) return 1;
        got = z.total_out;
    }
#endif
    uint32_t h = 0;
    for (size_t i = 0; i < got; i += 1021) h = h * 31 + out[i];
    printf("%zu %u\n", got, h);
    if (argc > 5) {
        FILE *f = fopen(argv[5], "wb");
        if (!f || fwrite(out, 1, got, f) != got || fclose(f)) return 1;
    }
    return 0;
}
