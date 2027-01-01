// Runs the decompression kernel directly on states that no decoder produces.
// The state, the input and the output each end beside an unmapped page, so a
// stray access faults. Results are not checked here. io_inflate.py does that
// against zlib. This checks that the kernel stays within its arguments, makes
// progress, keeps its state usable and refuses what it cannot handle.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <zlib.h>
// The stub behind the kernel's fallback returns 1. The kernel keeps x0.
uint64_t kernel_inflate(uint64_t *state, const void *data, uint8_t *out);
uint64_t kernel_slide(uint8_t *out, uint64_t from, uint64_t count);
uint64_t kernel_whole(const void *data, uint64_t from, uint8_t *out);
enum { WORDS = 6864, PHASE = 1, BITS, COUNT, IN, OUT, BEGIN, FINAL, LENGTH = 11, FIXED = 18, JOINED, MASK, TABLES = 720 };
static uint64_t cell[4];
static uint64_t seed = 88172645463325252u;
static uint64_t next(void) { seed ^= seed << 13; seed ^= seed >> 7; return seed ^= seed << 17; }
static void need(int ok, const char *what) { if (!ok) { printf("%s\n", what); exit(1); } }

static uint8_t *guarded(size_t size) {
    size_t page = 16384, room = (size + 2 * page - 1) / page * page;
    uint8_t *map = mmap(0, room + 2 * page, PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0);
    need(map != MAP_FAILED && !mprotect(map, page, PROT_NONE) && !mprotect(map + page + room, page, PROT_NONE), "mmap");
    return map + page + room;
}
static const void *view(const uint8_t *p, uint64_t n) {
    cell[0] = n; cell[1] = (uint64_t)p; cell[2] = 0;
    return (const void *)((uint64_t)(cell + 1) | 1ull << 63);
}
// Entries close to real ones reach further than random words do.
static uint64_t entry(void) {
    static const uint64_t odd[] = {0, 0x3f00, 0x7f00, 0x1fd0000, 0x1fe3f01, 0x1ff3f07, ~0ull, 0x40, 0xff3f00};
    uint64_t r = next(), extra = next() % 14, bits = next() % 16;
    switch (r % 8) {
    case 0: return next();
    case 1: return odd[next() % 9];
    case 2: case 3: return bits | 0x7f00 | next() << 40;
    case 4: case 5: return (bits + extra) | (r >> 8 & 1) << 6 | (63 - extra) << 8 | (next() & 32767) << 25;
    case 6: return bits | 64 | 0x3f00 | (next() % 300) << 25;
    default: return (bits + extra) | (63 - extra) << 8 | (next() % 4) << 14 | (next() % 512) << 16 | (next() % 700) << 25 | next() << 40;
    }
}
int main(void) {
    enum { INPUT = 9000, OUTPUT = 70000 };
    uint64_t *state = (uint64_t *)guarded((WORDS + 1) * 8) - WORDS;
    uint8_t *in_end = guarded(INPUT), *out_end = guarded(OUTPUT + 8), *copy = malloc(OUTPUT), *plain = malloc(INPUT * 8), *real[24];
    uint64_t *old = malloc(WORDS * 8);
    for (int i = 0; i < 24; i++) {
        for (size_t k = 0; k < INPUT * 8; k++) plain[k] = i % 3 ? "the quick brown fox "[next() % (2 + i % 18)] : k < 9000 ? next() : plain[k - 1 - i * 300];
        real[i] = calloc(INPUT * 9, 1);
        z_stream z = {0};
        need(!deflateInit2(&z, 1 + i % 9, 8, -15, 8, i % 4 == 3 ? Z_FIXED : 0), "deflateInit2");
        z.next_in = plain; z.avail_in = INPUT * 8; z.next_out = real[i]; z.avail_out = INPUT * 9;
        need(deflate(&z, Z_FINISH) == Z_STREAM_END, "deflate");
        deflateEnd(&z);
    }
    long ran = 0, refused = 0, moved = 0;
    for (int turn = 0; turn < 60000; turn++) {
        alarm(20);
        size_t n = next() % 4 ? next() % (turn & 64 ? 40 : 600) : next() % INPUT, m = next() % 4 ? next() % (turn & 128 ? 200 : 2600) : next() % OUTPUT;
        m &= ~7ull;  // the length word before the output is aligned
        uint8_t *in = in_end - n, *out = out_end - m;
        for (size_t i = 0; i < n; i++) in[i] = next();
        int kind = turn % 6;
        if (kind < 3 && n > 100) {  // a real stream, cut off and then damaged
            memcpy(in, real[next() % 24], n);
            for (int i = next() % 4; i > 0; i--) in[next() % (next() % 2 ? n : 90)] ^= 1 << next() % 8;
        }
        for (size_t i = 0; i < m; i++) out[i] = copy[i] = next();
        ((uint64_t *)out)[-1] = m;
        memset(state, 0, WORDS * 8);
        state[-1] = WORDS;
        state[PHASE] = kind < 3 ? 5 : 2;
        if (kind >= 3) {
            for (int i = 24; i < WORDS; i++) state[i] = kind == 3 ? next() : entry();
            if (kind == 5) for (int i = 368; i < TABLES; i++) state[i] = next() % 20;
            state[COUNT] = next() % 57; state[BITS] = next(); state[FIXED] = next() % 3; state[JOINED] = next() % 3;
            state[MASK] = next() % 4 ? (256u << next() % 4) - 1 : 255 + next() % 1793;
            state[LENGTH] = next();
            state[IN] = next() % (n + 1) / (1 + next() % 8);
            state[OUT] = next() % (m + 1) / (1 + next() % 8);
            state[BEGIN] = state[OUT] / (1 + next() % 3);
            if (turn % 5 == 2) {  // in the middle of a stored block
                state[PHASE] = 1; state[COUNT] = next() % 8 ? 0 : 8; state[BITS] = 0; state[FINAL] = next() % 2;
                state[LENGTH] = next() % 8 ? next() % (next() % 2 ? 100 : 65536) : 65536 + (next() >> next() % 64);
            }
        }
        const void *data = view(in, n);
        int bad = turn % 16 == 7 ? 1 + next() % (m ? 10 : 8) : 0;  // no bytes overlap nothing
        uint64_t *s = state; uint8_t *to = out;
        if (bad == 1) state[COUNT] = 57 + (next() >> next() % 64);
        if (bad == 2) state[IN] = n + 1 + (next() >> (1 + next() % 60));
        if (bad == 3) state[OUT] = m + 1 + (next() >> (1 + next() % 60));
        if (bad == 4) state[BEGIN] = state[OUT] + 1 + (next() >> (1 + next() % 60));
        if (bad == 5) state[PHASE] = next() % 2 ? 0 : 6 + (next() >> 1);
        if (bad == 6) state[-1] = next() % WORDS;
        if (bad == 7) s = (uint64_t *)((uint64_t)state | 1ull << 63);
        if (bad == 8) to = (uint8_t *)((uint64_t)out | 1ull << 63);
        if (bad == 9) { cell[1] = (uint64_t)out; cell[0] = m; }
        if (bad && state[PHASE] == 5 && bad == 5) state[PHASE] = 9;
        if (bad == 10) { state[PHASE] = 2; state[MASK] = next() % 2 ? next() % 255 : 2048 + (next() >> next() % 53); }
        memcpy(old, state, WORDS * 8);
        uint64_t start = state[OUT];
        if (kernel_inflate(s, data, to) == 1) {
            refused++;
            need(!memcmp(old, state, WORDS * 8) && !memcmp(copy, out, m), "a refused call changed its arguments");
            continue;
        }
        need(!bad, "accepted a bad argument");
        ran++;
        moved += state[OUT] - start;
        need(state[IN] <= n && state[OUT] <= m && state[OUT] >= start, "position out of range");
        need(state[COUNT] < 64 && (state[COUNT] < 8 || state[IN] == 0), "whole bytes left in the bit buffer");
        need(!(state[BITS] >> state[COUNT]), "stray bits above the count");
        need((state[PHASE] == 1 && state[LENGTH] < 65536) || state[PHASE] == 2 || state[PHASE] == 3 || state[PHASE] == 5, "unknown phase");
        need(!memcmp(copy, out, start), "changed earlier output");
        for (int i = 0; i < 18; i++) if (i == 0 || i == BEGIN || (i > 7 && i != LENGTH)) need(state[i] == old[i], "changed a state word it does not own");
    }
    // Every refused call must come back untouched, every other one must move
    // the bytes that a plain loop moves and nothing beyond them.
    for (int turn = 0; turn < 40000; turn++) {
        size_t m = (turn % 8 ? next() % 400 : next() % OUTPUT) & ~7ull;
        uint8_t *out = out_end - m;
        uint64_t from = next() % (m + 1), count = next() % (m - from + 1);
        if (turn % 4 == 0) count = m - from;
        for (size_t i = 0; i < m; i++) out[i] = copy[i] = next();
        ((uint64_t *)out)[-1] = m;
        int bad = turn % 5 == 1 ? 1 + next() % 4 : 0;
        uint8_t *to = out;
        if (bad == 1) from = m + 1 + (next() >> next() % 64) % (~0ull - m);
        if (bad == 2) count = m - from + 1 + (next() >> next() % 64) % (~0ull - m);
        if (bad == 3) { from = 64 + next() % 64; count = 0 - from; }  // the sum wraps to zero
        if (bad == 4) to = (uint8_t *)((uint64_t)out | 1ull << 63);
        int refused = kernel_slide(to, from, count) == 1;
        need(refused == !!bad, "slide judged its arguments wrongly");
        if (!bad) for (size_t i = 0; i < count; i++) copy[i] = copy[from + i];
        need(!memcmp(copy, out, m), "slide moved the wrong bytes");
    }
    // The kernel for whole streams must decode what zlib decodes and refuse
    // the rest, whatever the sizes of both buffers and the other arguments.
    uint8_t *wanted = malloc(OUTPUT + 1);
    long whole = 0, odd = 0;
    for (int turn = 0; turn < 40000; turn++) {
        alarm(20);
        static uint8_t body[OUTPUT];
        size_t size = next() % (turn % 32 ? 1500 : 60000), room = turn % 4 == 1 ? next() % 1600 : size + (turn & 8 ? next() % 300 : 0);
        for (size_t k = 0; k < size; k++) body[k] = turn % 3 ? "etaoin shrdlu,.\n"[next() % (1 + turn % 16)] : k < 40 ? next() : body[k - 1 - next() % 40];
        // Noise between text makes stored blocks follow coded ones.
        if (turn % 7 == 3) for (size_t k = 0; k < size; k++) if (k / 300 % 2) body[k] = next();
        z_stream z = {0};
        need(!deflateInit2(&z, turn % 10, 8, -15, turn % 7 == 3 ? 1 : 1 + turn % 9, turn % 5 == 2 ? Z_FIXED : turn % 5 == 3 ? Z_HUFFMAN_ONLY : 0), "deflateInit2");
        size_t from = next() % 3 * (next() % 12);
        uint8_t *packed = copy;
        z.next_in = body; z.avail_in = size; z.next_out = packed; z.avail_out = OUTPUT;
        need(deflate(&z, Z_FINISH) == Z_STREAM_END, "deflate");
        size_t n = z.total_out;
        deflateEnd(&z);
        if (turn % 6 == 4) n = next() % n;
        if (turn % 6 == 5) packed[next() % n] ^= 1 << next() % 8;
        if (turn % 50 == 7) for (size_t i = 0; i < n; i++) packed[i] = next();
        size_t spare = next() % 2 * (next() % 20), all = from + n + spare;
        uint8_t *in = in_end - all, *out = out_end - (room + 7 & ~7ull);
        if (all > INPUT) continue;
        for (size_t i = 0; i < all; i++) in[i] = next();
        memcpy(in + from, packed, n);
        room = room + 7 & ~7ull;
        for (size_t i = 0; i < room; i++) out[i] = next();
        ((uint64_t *)out)[-1] = room;
        uint64_t before[16];  // an unmapped page follows out, and these words precede its length
        for (int i = 0; i < 16; i++) before[i] = ((uint64_t *)out)[-2 - i] = next();
        memset(&z, 0, sizeof z);
        need(!inflateInit2(&z, -15), "inflateInit2");
        z.next_in = in + from; z.avail_in = n + spare; z.next_out = wanted; z.avail_out = room + 1;
        int good = inflate(&z, Z_FINISH) == Z_STREAM_END && z.total_out <= room;
        uint64_t read = from + z.total_in, wrote = z.total_out;
        inflateEnd(&z);
        const void *data = view(in, all);
        uint8_t *to = out;
        int bad = turn % 16 == 7 ? 1 + next() % (room ? 5 : 4) : 0;
        uint64_t at = from;
        if (bad == 1) at = all + 1 + (next() >> next() % 64) % (~0ull - all);
        if (bad == 2) to = (uint8_t *)((uint64_t)out | 1ull << 63);
        if (bad == 3) cell[0] = (next() >> next() % 32) | 1ull << 32;
        if (bad == 4) { cell[1] = ~0ull - all + 1; at = all + 1; }
        if (bad == 5) { cell[1] = (uint64_t)out; cell[0] = room; at = 0; }
        uint64_t found = kernel_whole(data, at, to);
        need(!bad || found == 1, "whole accepted a bad argument");
        need(((uint64_t *)out)[-1] == room, "whole changed the length of the output");
        for (int i = 0; i < 16; i++) need(((uint64_t *)out)[-2 - i] == before[i], "whole wrote before the output");
        if (bad) { odd++; continue; }
        if (found == 1) continue;
        need(good && found == (read << 32 | wrote) && !memcmp(out, wanted, wrote), "whole decoded something else than zlib");
        whole++;
    }
    printf("ok %d %d %d\n", ran > 30000 && whole > 20000, refused > 3000 && odd > 2000, moved > 10000000);
}
