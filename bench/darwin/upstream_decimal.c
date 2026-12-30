// Compare every byte of Vela's unsigned decimal text with two C formatters.
// Reads native 64-bit words from the file in argv[1]. Prints the text that
// Vela produced, one number per line, for a third comparison in Python.
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint64_t u64;

extern u64 vela_decimal_local(u64, u64);
extern u64 vela_decimal_arena(u64, u64);
extern u64 vela_decimal_parse(u64);
extern u64 vela_decimal_fold(const u64 *, size_t);

static size_t divide(u64 x, char *out) {
    char s[20];
    size_t n = 0;
    do s[n++] = (char)('0' + x % 10); while (x /= 10);
    for (size_t i = 0; i < n; ++i) out[i] = s[n - 1 - i];
    return n;
}

static int fail(const char *what, u64 x) {
    fprintf(stderr, "decimal: %s is wrong for %" PRIu64 "\n", what, x);
    return 1;
}

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    FILE *fp = fopen(argv[1], "rb");
    if (!fp || fseek(fp, 0, SEEK_END)) return 1;
    long size = ftell(fp);
    if (size <= 0 || size % (long)sizeof(u64)) return 1;
    rewind(fp);
    size_t count = (size_t)size / sizeof(u64);
    // Vela expects the length in the word before the first number.
    u64 *storage = malloc((count + 1) * sizeof *storage);
    if (!storage || fread(storage + 1, sizeof(u64), count, fp) != count) return 1;
    fclose(fp);
    storage[0] = count;
    const u64 *data = storage + 1;

    u64 acc = 0;
    for (size_t i = 0; i < count; ++i) {
        u64 x = data[i];
        // Unused bytes stay zero here and in the words that Vela returns.
        char want[24] = {0}, check[24] = {0};
        size_t len = divide(x, want);
        if (snprintf(check, sizeof check, "%" PRIu64, x) != (int)len || memcmp(want, check, sizeof want))
            return fail("the C reference", x);
        static const struct { const char *name; u64 (*fn)(u64, u64); } forms[] = {
            {"text in a stack slot", vela_decimal_local}, {"text in the arena", vela_decimal_arena}};
        for (size_t k = 0; k < 2; ++k) {
            u64 parts[3];
            for (u64 part = 0; part < 3; ++part) parts[part] = forms[k].fn(x, part);
            if (forms[k].fn(x, 3) != len || memcmp(parts, want, sizeof parts)) return fail(forms[k].name, x);
            if (k == 0) printf("%.*s\n", (int)len, (const char *)parts);
        }
        if (vela_decimal_parse(x) != x) return fail("the number read back", x);
        acc = (acc ^ len) * 0x100000001b3;
        for (size_t j = 0; j < len; ++j) acc = (acc ^ (unsigned char)want[j]) * 0x100000001b3;
    }
    if (vela_decimal_fold(data, count) != acc) {
        fprintf(stderr, "decimal: the fold over all numbers is wrong\n");
        return 1;
    }
    free(storage);
    return 0;
}
