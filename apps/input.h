#ifndef APPS_INPUT_H
#define APPS_INPUT_H
#include <simdutf_c.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

// All three text apps read a regular, NUL-free UTF-8 file into memory.
static char *read_text(int argc, char **argv, size_t *length) {
    if (argc != 2) {
        fputs("expected one input path\n", stderr);
        return NULL;
    }
    FILE *f = fopen(argv[1], "rb");
    struct stat s;
    if (!f || fstat(fileno(f), &s) || !S_ISREG(s.st_mode) || s.st_size < 0) {
        if (f) fclose(f);
        fputs("could not open input\n", stderr);
        return NULL;
    }
    size_t n = (size_t)s.st_size;
    char *data = malloc(n + 1);
    bool ok = data && fread(data, 1, n, f) == n && fgetc(f) == EOF && !ferror(f);
    fclose(f);
    if (!ok || memchr(data, 0, n) || !simdutf_validate_utf8(data, n)) {
        free(data);
        fputs("expected NUL-free UTF-8 input\n", stderr);
        return NULL;
    }
    data[n] = 0;
    *length = n;
    return data;
}
#endif
