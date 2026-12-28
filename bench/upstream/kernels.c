#include <inttypes.h>
#include <stddef.h>
#include <stdlib.h>

typedef uint64_t u64;

u64 c_vec_sum_i64(const u64 *words, size_t n) {
    u64 sum = 0;
    for (size_t i = 0; i < n; ++i) sum += words[i];
    return sum;
}

u64 c_u64_to_str(const u64 *words, size_t n) {
    u64 acc = 0;
    for (size_t i = 0; i < n; ++i) {
        char buf[21], *end = buf + 20, *p = end;
        *end = '\0';
        u64 x = words[i];
        do {
            *--p = '0' + x % 10;
            x /= 10;
        } while (x);
        acc = (acc ^ (end - p)) * 0x100000001b3;
        acc = (acc ^ (*p + end[-1])) * 0x100000001b3;
    }
    return acc;
}

u64 c_vec_index_write(u64 n) {
    u64 *v = calloc(4096, sizeof *v);
    if (!v) abort();
    for (u64 i = 0; i < n; ++i) v[(i * 7) & 4095] = i;
    u64 answer = v[0] ^ v[4095];
    free(v);
    return answer;
}
