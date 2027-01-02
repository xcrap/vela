// Runs the compression kernels directly on forged state. The input, the output
// and the workspace each lie between unmapped pages, so a stray access faults.
// io_compress.py compares results with the Vela bodies. This program checks
// only memory and registers, with many more cases.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

#define K(name) uint64_t kernel_##name(void);
KERNELS
#undef K
#define K(name) kernel_##name,
static uint64_t (*const kernels[])(void) = {KERNELS};
#undef K
#define K(name) #name,
static const char *const names[] = {KERNELS};
enum { COUNT = sizeof kernels / sizeof *kernels, WORDS = 98328, PAGE = 16384, MARK = 0x5ca1ab1e };

// What a body label does here: report that the kernel declined.
uint64_t handed_over(void) { return MARK; }

// Calls f with eight arguments. Returns a mask of callee-saved registers that
// it failed to keep, and its result through the last argument.
uint64_t guarded(uint64_t (*f)(void), const uint64_t *args, uint64_t *result);
__asm__(".text\n.p2align 2\n_guarded:\n"
    "stp x29, x30, [sp, #-176]!\n stp x19, x20, [sp, #16]\n stp x21, x22, [sp, #32]\n stp x23, x24, [sp, #48]\n"
    "stp x25, x26, [sp, #64]\n stp x27, x28, [sp, #80]\n stp d8, d9, [sp, #96]\n stp d10, d11, [sp, #112]\n"
    "stp d12, d13, [sp, #128]\n stp d14, d15, [sp, #144]\n str x2, [sp, #160]\n mov x29, sp\n mov x16, x0\n"
    ".irp r, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28\n mov x\\r, #(1000 + \\r)\n .endr\n"
    ".irp r, 8, 9, 10, 11, 12, 13, 14, 15\n fmov d\\r, x\\r\n .endr\n"
    ".irp r, 8, 9, 10, 11, 12, 13, 14, 15\n mov x17, #(2000 + \\r)\n fmov d\\r, x17\n .endr\n"
    "ldp x2, x3, [x1, #16]\n ldp x4, x5, [x1, #32]\n ldp x6, x7, [x1, #48]\n ldp x0, x1, [x1]\n blr x16\n"
    "mov x1, #0\n"
    ".irp r, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28\n cmp x\\r, #(1000 + \\r)\n cset x2, ne\n orr x1, x1, x2, lsl #(\\r - 19)\n .endr\n"
    ".irp r, 8, 9, 10, 11, 12, 13, 14, 15\n fmov x3, d\\r\n cmp x3, #(2000 + \\r)\n cset x2, ne\n orr x1, x1, x2, lsl #(\\r + 8)\n .endr\n"
    "mov x3, sp\n cmp x3, x29\n cset x2, ne\n orr x1, x1, x2, lsl #30\n mov sp, x29\n"
    "ldr x2, [sp, #160]\n str x0, [x2]\n mov x0, x1\n"
    "ldp x19, x20, [sp, #16]\n ldp x21, x22, [sp, #32]\n ldp x23, x24, [sp, #48]\n ldp x25, x26, [sp, #64]\n ldp x27, x28, [sp, #80]\n"
    "ldp d8, d9, [sp, #96]\n ldp d10, d11, [sp, #112]\n ldp d12, d13, [sp, #128]\n ldp d14, d15, [sp, #144]\n"
    "ldp x29, x30, [sp], #176\n ret\n");

static uint64_t seed = 88172645463325252u;
static uint64_t draw(void) { seed ^= seed << 13; seed ^= seed >> 7; return (seed ^= seed << 17) >> 5; }

// size bytes that end at an unmapped page and start after one.
static uint8_t *fenced(size_t size) {
    size_t room = (size + PAGE - 1) / PAGE * PAGE;
    uint8_t *map = mmap(0, room + 2 * PAGE, PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0);
    if (map == MAP_FAILED || mprotect(map, PAGE, 0) || mprotect(map + PAGE + room, PAGE, 0)) exit(2);
    return map + PAGE + room - size;
}
static uint64_t nasty(void) {
    switch (draw() % 12) {
    case 0: return 0;
    case 1: return ~0ull;
    case 2: return 1ull << 63;
    case 3: return 1ull << draw() % 64;
    case 4: return (1ull << draw() % 64) - 1;
    case 5: return draw() % 40;
    case 6: return draw() % 70000;
    case 7: return ~(draw() % 70000);
    case 8: return draw() & 1 ? 16384 * (draw() % 6) : WORDS - draw() % 300;
    case 9: return draw() | draw() << 32;
    case 10: return (draw() % 300) << 16;  // a length without a distance
    default: return (draw() % 300) << 16 | draw() % 40000 | (draw() % 20) << 32;
    }
}
static int which(const char *name) {
    for (int i = 0; i < COUNT; i++) if (!strcmp(names[i], name)) return i;
    return -1;
}
static uint64_t ran[COUNT], declined[COUNT];
static uint64_t call(int k, const uint64_t *args) {
    uint64_t result, lost = guarded(kernels[k], args, &result);
    if (lost) { printf("%s lost registers %llx\n", names[k], lost); exit(1); }
    if (result == MARK) declined[k]++; else ran[k]++;
    return result;
}

// Make the header as long as possible for each run count. Leave just
// enough room for the kernel's last wide store against a guard page.
static void short_headers(uint64_t *work) {
    uint64_t room = 600;
    uint8_t *out = fenced(room + 8) + 8;
    memcpy(out - 8, &room, 8);
    work[-1] = WORDS;
    work[3200 + 18] = 7;  // seven bits for symbol 18, seven extra
    for (int i = 0; i < 320; i++) work[29232 + i] = 18 | (127 << 8);
    for (uint64_t runs = 0; runs <= 320; runs++) {
        uint64_t bits = 7 + 17 + 3 * 19 + 14 * runs;
        uint64_t args[8] = {(uint64_t)out, (uint64_t)work, 15 << 13, runs};
        work[0] = room - bits / 8 - 8;
        work[1] = 0;
        work[2] = 7;
        if (call(which("packHeader"), args) == MARK || work[0] != room - 8 || work[2] != bits % 8) {
            printf("header failed with %llu runs\n", runs);
            exit(1);
        }
        work[0] = room - bits / 8 + 1;  // one byte too few for the header itself
        work[1] = 0;
        work[2] = 7;
        if (call(which("packHeader"), args) != MARK) {
            printf("accepted a truncated header with %llu runs\n", runs);
            exit(1);
        }
    }
    memset(work, 0, WORDS * 8);
}

int main(void) {
    enum { SIZES = 40, ROOM = 70000 };
    uint64_t *work = (uint64_t *)fenced(8 * WORDS + 8) + 1;
    short_headers(work);
    size_t sizes[SIZES] = {0, 1, 15, 16, 17, 18, 19, 20, 31, 32, 33, 47, 48, 49, 300, 16383, 16384, 16385, 16399, 16400, 16403, 32768, 32784, 49152, 65536, 65537, 69999};
    for (int i = 27; i < SIZES; i++) sizes[i] = draw() % ROOM;
    uint8_t *whole[SIZES], *bytes;
    uint64_t views[SIZES][4];
    for (int i = 0; i < SIZES; i++) {
        // A heap buffer holds its length in front. A view points elsewhere.
        whole[i] = fenced(sizes[i] + 16) + 16;
        memcpy(whole[i] - 8, &sizes[i], 8);
        bytes = fenced(sizes[i]);
        uint64_t span = 1;
        uint64_t noise = i % 3 ? 0x700 : 0x7ff00;
        for (size_t at = 0; at < sizes[i]; at++) {
            uint64_t x = draw();
            whole[i][at] = at >= span && x & noise ? whole[i][at - span] : 97 + x % 20;
            if (!(x >> 20 & 255)) span = 1 + (x >> 30) % 40000;
        }
        memcpy(bytes, whole[i], sizes[i]);
        views[i][0] = sizes[i]; views[i][1] = (uint64_t)bytes; views[i][2] = 0;
    }
    int further = which("packIndexLong"), deep = which("packDeep");
    int index = which("packIndex"), search = which("packSearch"), greedy = which("packGreedy"), walk = which("packWalk");
    for (int round = 0; round < 400000; round++) {
        int i = draw() % SIZES;
        uint64_t data = draw() & 1 ? (uint64_t)whole[i] : (uint64_t)(views[i] + 1) | 1ull << 63;
        uint64_t size = sizes[i], from = 16384 * (draw() % (size / 16384 + 1)), stride = 1ull << draw() % 3;
        uint64_t count = size - from < 16384 ? size - from : 16384;
        int target = draw() % COUNT;
        // The paired walk needs a full segment behind the first 32 KiB.
        if (target == greedy && size >= 65536 && draw() & 1) { from = 49152; count = 16384; }
        if (count > 200 && draw() % 8 && (target != greedy || draw() & 1)) count = draw() % 200;
        // Forged words are undone after each call, so the state stays real.
        uint64_t *forged[4], was[4];
        int forgeries = 0, tampered = 0;
        work[-1] = WORDS;
        uint64_t near = size - from >= 16 ? size - from - 15 : 0;
        if (near > count) near = count;
        if (near) {
            call(index, (uint64_t[]){data, (uint64_t)work, from, near, stride, 8 * (draw() & 1), 0, 0});
            call(search, (uint64_t[]){data, (uint64_t)work, from, near, stride, 0, 0, 0});
        }
        for (uint64_t k = (near + stride - 1) / stride; k < (count + stride - 1) / stride + 2; k++) work[12800 + k] = 0;
        uint64_t size_hashed = draw() & 1 ? 8 : 5;
        if (near && target == deep) call(further, (uint64_t[]){data, (uint64_t)work, from, near, size_hashed, 0, 0, 0});
        work[3] = from;
        work[4] = draw() % 20;
        uint64_t first = work[4];
        if (strcmp(names[target], "packChoose") && target != greedy && target != walk) call(walk, (uint64_t[]){data, (uint64_t)work, from, from, from + count, size, stride, 0});
        // Prices and codes that are valid but arbitrary.
        for (int k = 0; k < 256; k++) work[976 + k] = (48 + draw() % 800) << 25;
        for (int k = 0; k < 4; k++) work[1232 + k] = 1ull << 61;
        for (int k = 1236; k < 1522; k++) work[k] = (48 + draw() % 1700) << 25;
        for (int k = 0; k < 547; k++) {
            uint64_t bits = draw() % (k < 256 ? 15 : k < 515 ? 20 : 15), code = draw() & ((1ull << bits) - 1);
            work[1536 + k] = k < 515 ? bits | code << 8 : bits | (draw() % 14) << 8 | code << 16;
        }
        // The output has room for the block, or hardly any.
        static uint8_t *outs[3];
        static const uint64_t rooms[3] = {ROOM + 4096, 100, 0};
        int r = draw() % 4 ? 0 : 1 + draw() % 2;
        if (!outs[r]) outs[r] = fenced(rooms[r] + 16) + 16;
        memcpy(outs[r] - 8, &rooms[r], 8);
        work[0] = rooms[r] ? draw() % rooms[r] % 64 : 0;
        work[2] = draw() % 8;
        work[1] = draw() & ((1ull << work[2]) - 1);
        if ((target == greedy || target == walk) && draw() % 4 == 0) work[4] = (draw() & 1 ? 32768 : 27300) - draw() % 6;
        if ((target == greedy || target == walk) && draw() % 3 == 0) work[3] = from + draw() % 9000;
        uint64_t args[8] = {data, (uint64_t)work, from, count, stride, 8 * (draw() & 1)};
        if (target == walk) {
            args[3] = draw() & 1 ? from : from + 4 * (draw() % 2048);
            args[4] = draw() & 1 ? from + count : args[3] + 1 + draw() % 8192;
            args[5] = draw() & 1 ? size : args[4];
            args[6] = stride;
        }
        if (target == greedy || target == walk) {
            // A cursor before the segment, a start beyond the input with a
            // cursor to match, and a full segment where less is left.
            if (draw() % 8 == 0) work[3] = draw() % (from + 1);
            if (draw() % 8 == 0) work[3] = args[2] = size + 4 * (draw() % 9000);
            if (target == walk && args[2] > size) { args[3] = args[2]; args[4] = args[2] + 1 + draw() % 16384; args[5] = draw() & 1 ? size : args[4]; }
            if (target == greedy && draw() % 4 == 0) args[3] = 16384;
            if (target == walk && draw() % 8 == 0) args[3] = args[2] - 4 * (draw() % (args[2] / 4 + 1));
            if (target == walk && draw() % 8 == 0) { args[2] = 0; args[3] = 0; args[4] = args[5] = size; work[3] = 0; }
            work[80752] = MARK;
        }
        if (!strcmp(names[target], "packEntropy")) { args[0] = (uint64_t)work; args[1] = 16; args[2] = 336; }
        if (target == further || target == deep) { args[3] = near; args[4] = target == further ? size_hashed : draw() & 1 ? 6 : draw() % 300; }
        if (!strcmp(names[target], "packLiterals")) args[3] = from + count;
        if (!strcmp(names[target], "packPrice")) {
            args[0] = (uint64_t)work;
            for (int k = 0; k < 320; k++) work[656 + k] = draw() % 3 ? draw() >> (37 + draw() % 22) : 0;
        }
        if (!strcmp(names[target], "packLengths")) {
            int few = draw() & 1;
            uint64_t codes[] = {(uint64_t)work, few ? 29200 : 336, few ? 19 : 288, few ? 7 : 14, few ? 320 : 0, 0, 0, 0};
            memcpy(args, codes, sizeof args);
            for (uint64_t k = 0; k < args[2]; k++) work[args[1] + k] = draw() % 4 ? draw() >> (20 + draw() % 39) : 0;
        }
        // Lengths of codes, and a header made from runs.
        for (int k = 0; k < 320; k++) work[2880 + k] = draw() % 3 ? draw() % 16 : 0;
        for (int k = 3200; k < 3219; k++) work[k] = draw() % 8;
        if (!strcmp(names[target], "packZero")) {
            uint64_t start = draw() % WORDS, ranges[] = {(uint64_t)work, start, start + draw() % (WORDS + 1 - start) % 200};
            memcpy(args, ranges, sizeof ranges);
        }
        if (!strcmp(names[target], "packMerge")) {
            uint64_t ranges[] = {(uint64_t)work, 16 + 320 * (draw() % 3), 16 + 320 * (draw() % 3), (uint64_t[]){0, 1, 63}[draw() % 3]};
            if (draw() % 8 == 0) ranges[1 + draw() % 2] = WORDS - 320;
            memcpy(args, ranges, sizeof ranges);
        }
        if (!strcmp(names[target], "packMeasure") || !strcmp(names[target], "packTables")) { args[0] = (uint64_t)work; args[1] = draw() & 1 ? 2880 : 97136; }
        if (!strcmp(names[target], "packRuns")) { args[0] = (uint64_t)work; args[1] = 257 + draw() % 32; args[2] = draw() % 33; }
        if (!strcmp(names[target], "packHeader")) {
            uint64_t runs = draw() & 1 ? 320 : draw() % 321;
            for (uint64_t k = 0; k < runs; k++) { uint64_t s = draw() % 19; work[29232 + k] = s | (s < 16 ? 0 : draw() % (s == 16 ? 4 : s == 17 ? 8 : 128)) << 8; }
            args[0] = (uint64_t)outs[r]; args[1] = (uint64_t)work; args[2] = draw() % 131072; args[3] = runs;
            if (r == 0 && draw() & 1) work[0] = rooms[0] - 590 - draw() % 20;
        }
        if (!strcmp(names[target], "packWrite")) { args[1] = (uint64_t)outs[r]; args[2] = (uint64_t)work; args[3] = from; args[4] = first; args[5] = work[4]; }
        // Forge words anywhere a kernel reads, its length, or an argument.
        if (draw() % 4) {
            static const int starts[] = {0, 656, 0, 12800, 12800, 29200, 80752, 45600, 976, 1536, 4608, 16, 2880, 29232}, spans[] = {6, 320, 6, 40, 400, 400, 16384, 400, 576, 547, 8192, 320, 340, 320};
            for (int n = draw() % 4; n >= 0; n--) {
                int k = draw() % 14;
                uint64_t *word = work + starts[k] + draw() % spans[k];
                if (word == work + 80752) tampered = 1;
                forged[forgeries] = word;
                was[forgeries++] = *word;
                *word = draw() & 1 ? nasty() : *word ^ 1ull << draw() % 64;
            }
        }
        if (draw() % 3 == 0) {
            int k = draw() % 7;
            // Pointers stay genuine, as they do for any Vela program.
            if (args[k] != data && args[k] != (uint64_t)work && args[k] != (uint64_t)outs[r]) args[k] = draw() & 1 ? nasty() : draw() % 20;
        }
        if (draw() % 40 == 0) work[-1] = draw() % WORDS;
        uint64_t before = work[0];
        uint64_t result = call(target, args), end = work[0];
        while (forgeries) { forgeries--; *forged[forgeries] = was[forgeries]; }
        if (target == greedy || target == walk) {
            work[4] = 0;
            if (work[80752] != MARK && !tampered) { printf("%s wrote past the literals\n", names[target]); return 1; }
            for (int k = 0; k < 320; k++) if (work[78368 + k]) { printf("greedy wrote past the list\n"); return 1; }
        }
        if (!strcmp(names[target], "packWrite") && result != MARK && end != before && end > rooms[r]) { printf("output position beyond the buffer\n"); return 1; }
    }
    uint64_t total = 0;
    for (int i = 0; i < COUNT; i++) {
        if (!ran[i] || !declined[i]) { printf("%s ran %llu times and declined %llu times\n", names[i], ran[i], declined[i]); return 1; }
        total += ran[i] + declined[i];
    }
    printf("ok %llu\n", total);
}
