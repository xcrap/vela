// Call the kernels of tools/darwin/native/regex.s directly, with text that
// touches unmapped pages on both sides, and compare them with plain loops.
// Every length up to 130 meets every alignment up to 63.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef uint64_t u64;
typedef struct { u64 last, place; } Walk;
#define NONE (~0ull)
#define VIEW(slot) ((u64)(slot).at | 1ull << 63)

Walk kernel_walk(u64, u64, u64, u64, u64, u64, u64);
Walk kernel_to(u64, u64, u64, u64, u64, u64);
Walk kernel_back(u64, u64, u64, u64, u64, u64);
Walk kernel_lines(u64, u64, u64, u64, u64, u64);
u64 kernel_newline(u64, u64, u64);
u64 kernel_start(u64, u64, u64);
u64 kernel_mark(u64, u64, u64, u64, u64, u64);
u64 kernel_next(u64, u64, u64);
u64 kernel_candidate(u64, u64, u64, u64, u64, u64);

// A read-only view is a pointer to its data behind a length.
typedef struct { u64 count; const void *at[1]; } Slot;

static uint32_t map[512], table[7 * 8];
static unsigned char filters[512];
static u64 state = 88172645463325252ull;
static u64 draw(u64 n) {
    state ^= state << 13; state ^= state >> 7; state ^= state << 17;
    return (state >> 20) % n;
}
static void check(const char *name, u64 mine, u64 right, u64 length, u64 align) {
    if (mine == right) return;
    printf("%s gave %llu, not %llu, for length %llu at %llu\n", name, mine, right, length, align);
    exit(1);
}

static void all(const unsigned char *d, u64 from, u64 stop, u64 length, u64 align) {
    Slot data = {stop, {d}}, m = {512, {map}}, t = {7 * 8, {table}}, f = {512, {filters}};
    static u64 room[200 * 64 + 1];
    u64 *bits = room + 1, words = (stop - from + 63) / 64, *plain = calloc(words + 1, 8), n, i;
    room[0] = words;

    for (i = from; i < stop && d[i] != 10; i++);
    // Empty ranges belong to the Vela body.
    if (from < stop) check("newline", kernel_newline(VIEW(data), from, stop), i, length, align);
    for (i = stop; i > from && d[i - 1] != 10; i--);
    if (from < stop) check("lineStart", kernel_start(VIEW(data), stop, from), i, length, align);

    u64 size = 1 + draw(8), slot = draw(2), right = stop;
    for (i = from; i + size <= stop && right == stop; i++) {
        unsigned groups = 255;
        for (u64 p = 0; p < size; p++) {
            const unsigned char *half = filters + slot * 256 + p * 32;
            groups &= half[d[i + p] & 15] & half[16 + (d[i + p] >> 4)];
        }
        if (groups) right = i;
    }
    u64 shape = size << 24 | draw(size) << 16 | draw(size) << 8 | draw(size);
    check("candidate", kernel_candidate(VIEW(data), from, stop, VIEW(f), slot, shape), right, length, align);

    for (int early = 0; early < 2; early++) {
        u64 first = 7 * draw(8), home = 7 * draw(10), row = first;
        Walk w = {NONE, NONE};
        for (i = from; i <= stop; i++) {
            uint32_t next = table[row + (i < stop ? map[d[i]] : 0)];
            if (next >> 30 & 1) { w.last = i; if (early) break; }
            if (i == stop || next >> 31) break;
            row = next & 0xffffff;
            if (row == home) { w.place = (i + 1) << 24 | row; break; }
        }
        Walk k = kernel_walk(VIEW(data), from, VIEW(m), VIEW(t), first, home, early);
        check("walk", k.last, w.last, length, align);
        check("walk place", k.place, w.place, length, align);
    }
    u64 begin = 7 * draw(8), row = begin, last = NONE;
    for (i = from; i < stop; i++) {
        uint32_t next = table[row + map[d[i]]];
        if (next >> 30 & 1) last = i;
        if (next >> 31) break;
        row = next & 0xffffff;
    }
    Walk reached = kernel_to(VIEW(data), from, stop, VIEW(m), VIEW(t), begin);
    check("walkTo", reached.last, last, length, align);
    check("walkTo place", reached.place, i == stop ? stop << 24 | row : NONE, length, align);

    row = 0, last = NONE;
    for (i = stop;; i--) {
        uint32_t next = table[row + (i ? map[d[i - 1]] : 0)];
        if (next >> 30 & 1) last = i;
        if (i == from || next >> 31) break;
        row = next & 0xffffff;
    }
    if (from == 0) check("walkBack", kernel_back(VIEW(data), stop, from, VIEW(m), VIEW(t), 0).last, last, length, align);

    u64 hit = NONE, place = NONE;
    for (row = 0, i = from; i < stop; i++) {
        uint32_t next = table[row + map[256 + d[i]]];
        if (next >> 30 & 1) { hit = i; break; }
        if (next >> 31) { place = i << 24 | 0xffffff; break; }
        row = next & 0xffffff;
    }
    if (i == stop && i && d[i - 1] != 10 && table[row] >> 30 & 1) hit = i - 1;
    Walk k = kernel_lines(VIEW(data), from, stop, VIEW(m), VIEW(t), 0);
    check("walkLines", k.last, hit, length, align);
    check("walkLines place", k.place, place, length, align);

    if (from == stop) { free(plain); return; }
    for (n = 0, row = 0, i = from; i < stop; i++) {
        uint32_t next = table[row + map[256 + d[i]]];
        if (next >> 24) {
            if (next >> 30 & 1) { plain[(i - from) / 64] |= 1ull << (i - from) % 64; n++; }
            while (i < stop && d[i] != 10) i++;
            next = 0;
        }
        row = next;
    }
    if (i == stop && d[stop - 1] != 10 && table[row] >> 30 & 1) {
        plain[(stop - 1 - from) / 64] |= 1ull << (stop - 1 - from) % 64; n++;
    }
    memset(bits, 255, words * 8);
    check("mark", kernel_mark(VIEW(data), from, stop, VIEW(m), VIEW(t), (u64)bits), n, length, align);
    if (memcmp(bits, plain, words * 8)) { puts("mark set other bits"); exit(1); }
    u64 at = draw(stop - from + 1);
    for (i = at; i < stop - from && !(plain[i / 64] >> i % 64 & 1); i++);
    check("nextBit", kernel_next((u64)bits, at, stop - from), i, length, align);
    free(plain);
}

static void fill(unsigned char *d, u64 n) {
    for (u64 i = 0; i < n; i++) d[i] = draw(30) ? "abcdefgh"[draw(8)] : 10;
}

int main(void) {
    u64 page = getpagesize(), size = 16 * page;
    unsigned char *base = mmap(0, size + 2 * page, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
    unsigned char *low = base + page, *high = low + size;
    if (base == MAP_FAILED || mprotect(low, size, PROT_READ | PROT_WRITE)) return 2;
    for (u64 turn = 0; turn < 40; turn++) {
        for (int i = 0; i < 512; i++) map[i] = 1 + i % 5;
        map[256 + 10] = 6;
        for (int i = 0; i < 7 * 8; i++) {
            u64 kind = draw(40);
            table[i] = (i % 7 == 6 ? 0 : 7 * draw(8)) | (kind < turn % 4 ? 1u << 30 : kind == 5 ? 1u << 31 : 0);
        }
        // From nothing fits to most things do.
        for (int i = 0; i < 512; i++) filters[i] = draw(4) < turn % 4 ? 255 : turn % 8 < 4 ? 0 : 1 << draw(8);
        // Flush with the unmapped page on either side.
        for (u64 length = 0; length <= 130; length++) {
            fill(high - length, length);
            all(high - length, 0, length, length, 0);
            fill(low, length);
            all(low, 0, length, length, 0);
        }
        for (u64 length = 0; length <= 130 && turn < 4; length++)
            for (u64 align = 0; align < 64; align++) {
                fill(low, 400);
                all(low, align, align + length, length, align);
                all(low + align, 0, length, length, align);
            }
        // Six lanes need at least 2 KiB.
        for (int i = 0; i < 20; i++) {
            u64 length = 2000 + draw(i < 15 ? 4000 : size - 2000);
            fill(high - length, length);
            all(high - length, 0, length, length, 0);
        }
    }
    puts("ok");
}
