// Control for the simdjson driver. Fold several long strings at a time.
//
// On Demand keeps every decoded string in the parser's buffer until the next
// call to iterate, so their hashes can wait until the end of a document. Short
// strings are folded at once. Neighbouring short chains already overlap in the
// processor, and queueing them costs more than it saves.
#include <cstddef>
#include <cstdint>

#ifndef LANES
#define LANES 8
#endif

struct Lanes {
    static constexpr uint64_t BASIS = 14695981039346656037ULL, PRIME = 1099511628211ULL;
    static constexpr size_t COUNT = LANES, CUT = 32, ROOM = 1024;
    const uint8_t *at[ROOM];
    size_t size[ROOM];
    size_t used = 0;

    static uint64_t fold(const uint8_t *p, size_t n, uint64_t h) {
        for (size_t i = 0; i < n; i++) h = (h ^ p[i]) * PRIME;
        return h;
    }

    void add(const char *s, size_t n, uint64_t &sum) {
        const auto *p = reinterpret_cast<const uint8_t *>(s);
        if (n < CUT) {
            sum += fold(p, n, BASIS);
            return;
        }
        at[used] = p;
        size[used++] = n;
        if (used == ROOM) flush(sum);
    }

    void flush(uint64_t &sum) {
        const uint8_t *p[COUNT];
        size_t left[COUNT];
        uint64_t h[COUNT];
        size_t next = 0;
        size_t live = 0;
        for (; live < COUNT && next < used; live++, next++) {
            p[live] = at[next];
            left[live] = size[next];
            h[live] = BASIS;
        }
        while (live == COUNT) {
            size_t n = left[0];
            for (size_t k = 1; k < COUNT; k++) n = left[k] < n ? left[k] : n;
            for (size_t i = 0; i < n; i++)
#pragma clang loop unroll(full) vectorize(disable)
                for (size_t k = 0; k < COUNT; k++) h[k] = (h[k] ^ p[k][i]) * PRIME;
            for (size_t k = 0; k < live; k++) {
                p[k] += n;
                left[k] -= n;
            }
            for (size_t k = 0; k < live;) {
                if (left[k]) {
                    k++;
                    continue;
                }
                sum += h[k];
                if (next < used) {
                    p[k] = at[next];
                    left[k] = size[next++];
                    h[k] = BASIS;
                } else {
                    // No string is left for this lane. Move the last one here.
                    live--;
                    p[k] = p[live];
                    left[k] = left[live];
                    h[k] = h[live];
                }
            }
        }
        for (size_t k = 0; k < live; k++) sum += fold(p[k], left[k], h[k]);
        used = 0;
    }
};
