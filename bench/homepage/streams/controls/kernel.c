// Control for every rival. Hash strings with Vela's own json.hashSpans kernel.
//
// controls.py assembles packages/vela-json/src/arm64/hash.s next to this file.
// The kernel returns the sum over a batch, which takes less work than folding
// each string on its own, so eight interleaved chains alone would not give the
// rivals the same advantage. They collect decoded strings in a buffer and hash
// them here in batches.
#include <stdint.h>
#include <stdlib.h>

enum { HEADER = 8, SPARE = 16 };

void control_kernel(const uint8_t *text, uint64_t *spans, uint64_t used, uint64_t seed, uint64_t factor, uint64_t *out);

// The kernel hands unusual calls to the Vela body. Batches here contain no
// escapes, so this replacement only has to fold plain bytes.
__attribute__((used)) void control_body(const uint8_t *text, uint64_t *spans, uint64_t used, uint64_t seed,
                                        uint64_t factor, uint64_t *out) {
    for (uint64_t i = 0; i < used; i += 2) {
        if (spans[i + 1] & 1) abort();
        const uint8_t *p = text + spans[i];
        uint64_t n = spans[i + 1] >> 1, h = seed;
        for (uint64_t k = 0; k < n; k++) h = (h ^ p[k]) * factor;
        out[0] += h;
        out[1] += n;
    }
}

// Both buffers start with eight bytes of room, because Vela keeps the length
// in front of its data. The text needs 16 spare bytes at the end, so the last
// short string can be read as a whole vector. ends holds the end of every
// string, counted from the first byte of text after the room.
uint64_t control_fold(uint8_t *text, uint64_t size, const uint64_t *ends, uint64_t count) {
    static uint64_t spans[1 + 2 * 1024], out[3];
    uint64_t start = 0;
    *(uint64_t *)text = size + SPARE;
    out[0] = 2;
    out[1] = 0;
    while (count) {
        uint64_t n = count < 1024 ? count : 1024;
        spans[0] = 2 * n;
        for (uint64_t i = 0; i < n; i++) {
            spans[1 + 2 * i] = start;
            spans[2 + 2 * i] = (ends[i] - start) << 1;
            start = ends[i];
        }
        control_kernel(text + HEADER, spans + 1, 2 * n, 14695981039346656037ULL, 1099511628211ULL, out + 1);
        ends += n;
        count -= n;
    }
    return out[1];
}
