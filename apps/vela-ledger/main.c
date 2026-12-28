#include "../input.h"
#include <inttypes.h>

int main(int argc, char **argv) {
    size_t n;
    char *data = read_text(argc, argv, &n);
    if (!data) return 1;
    size_t i = 0, entries = 0, credits = 0, debits = 0;
    int64_t balance = 0;
    while (i < n) {
        ++entries;
        bool negative = data[i] == '-';
        if (negative || data[i] == '+') ++i;
        size_t start = i;
        uint64_t value = 0;
        while (i < n && data[i] >= '0' && data[i] <= '9') {
            value = value * 10 + (data[i++] - '0');
        }
        if (i == start || i - start > 18) goto invalid;
        if (i < n) {
            if (data[i] == '\r') ++i;
            if (i == n || data[i++] != '\n') goto invalid;
        }
        int64_t cents = negative ? -(int64_t)value : (int64_t)value;
        credits += cents > 0;
        debits += cents < 0;
        if (__builtin_add_overflow(balance, cents, &balance)) {
            fprintf(stderr, "balance overflow on line %zu\n", entries);
            free(data);
            return 1;
        }
    }
    printf("entries %zu\ncredits %zu\ndebits %zu\nnet_cents %" PRId64 "\n",
           entries, credits, debits, balance);
    free(data);
    return 0;
invalid:
    fprintf(stderr, "invalid amount on line %zu\n", entries);
    free(data);
    return 1;
}
