// Call Vela from C and compare every answer with C code. The first
// argument picks a group. Groups that must stop the process return 0 here
// if they reach their end, so the test sees a missing trap.
#include <inttypes.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint64_t u64;
u64 t_none(void);
u64 t_one(u64);
u64 t_two(u64, u64);
u64 t_six(u64, u64, u64, u64, u64, u64);
u64 t_fold(const u64 *, size_t);
u64 t_at(const u64 *, size_t);
u64 t_context(u64);
u64 t_words(u64);
u64 t_live(u64, u64);
u64 t_mapped(u64);
u64 t_deep(u64, u64);
u64 t_float(u64);
u64 t_fail(u64);
#ifdef SECOND
u64 s_words(u64);
u64 s_live(u64, u64);
#endif

static int checks;
static void same(const char *what, u64 got, u64 want) {
    checks++;
    if (got == want) return;
    fprintf(stderr, "%s returned %" PRIu64 ", expected %" PRIu64 "\n", what, got, want);
    exit(2);
}

// u64 probe(void *fn, const u64 args[6], u64 *result)
// Fill x19-x28 and d8-d15 with known values, call fn and return a bit
// for each register that changed. Bit 18 is the frame pointer and bit 19
// is sp. The values in x19-x28 are odd so they never look like addresses.
u64 probe(void *fn, const u64 *args, u64 *result);
__asm__(
".text\n.p2align 2\n.globl _probe\n_probe:\n"
"    stp x29, x30, [sp, #-192]!\n    mov x29, sp\n"
"    stp x19, x20, [sp, #16]\n    stp x21, x22, [sp, #32]\n"
"    stp x23, x24, [sp, #48]\n    stp x25, x26, [sp, #64]\n"
"    stp x27, x28, [sp, #80]\n    stp d8, d9, [sp, #96]\n"
"    stp d10, d11, [sp, #112]\n    stp d12, d13, [sp, #128]\n"
"    stp d14, d15, [sp, #144]\n    mov x9, sp\n    stp x2, x9, [sp, #160]\n"
"    mov x16, x0\n    mov x17, x1\n"
".irp n, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28\n"
"    mov x\\n, #(\\n * 2 + 1)\n    movk x\\n, #0xa5a5, lsl #48\n.endr\n"
".irp n, 8, 9, 10, 11, 12, 13, 14, 15\n"
"    mov x9, #(\\n * 2 + 1)\n    movk x9, #0x5a5a, lsl #48\n    fmov d\\n, x9\n.endr\n"
"    ldp x0, x1, [x17]\n    ldp x2, x3, [x17, #16]\n    ldp x4, x5, [x17, #32]\n"
"    blr x16\n"
"    mov x10, #0\n    mov x11, #1\n"
".irp n, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28\n"
"    mov x9, #(\\n * 2 + 1)\n    movk x9, #0xa5a5, lsl #48\n    cmp x\\n, x9\n"
"    csel x12, xzr, x11, eq\n    orr x10, x10, x12\n    lsl x11, x11, #1\n.endr\n"
".irp n, 8, 9, 10, 11, 12, 13, 14, 15\n"
"    mov x9, #(\\n * 2 + 1)\n    movk x9, #0x5a5a, lsl #48\n    fmov x12, d\\n\n    cmp x12, x9\n"
"    csel x12, xzr, x11, eq\n    orr x10, x10, x12\n    lsl x11, x11, #1\n.endr\n"
"    mov x9, sp\n    cmp x29, x9\n    csel x12, xzr, x11, eq\n    orr x10, x10, x12\n"
"    lsl x11, x11, #1\n    ldr x12, [x9, #168]\n    cmp x12, x9\n"
"    csel x12, xzr, x11, eq\n    orr x10, x10, x12\n"
"    ldr x2, [sp, #160]\n    str x0, [x2]\n    mov x0, x10\n"
"    ldp x19, x20, [sp, #16]\n    ldp x21, x22, [sp, #32]\n"
"    ldp x23, x24, [sp, #48]\n    ldp x25, x26, [sp, #64]\n"
"    ldp x27, x28, [sp, #80]\n    ldp d8, d9, [sp, #96]\n"
"    ldp d10, d11, [sp, #112]\n    ldp d12, d13, [sp, #128]\n"
"    ldp d14, d15, [sp, #144]\n    ldp x29, x30, [sp], #192\n    ret\n");

static u64 digits(u64 n) {
    u64 count = 1;
    while (n >= 10) { n /= 10; count++; }
    return count;
}
static u64 garbage(u64 n) {
    u64 size = 0;
    for (u64 i = 0; i < n; i++) size += 10 + digits(i);
    return size;
}
static u64 words(u64 steps) { return steps * (steps + 1) / 2; }
static u64 live(u64 n, u64 noise) {
    u64 score = 0;
    for (u64 i = 0; i < n; i++) score = score * 31 + i + 1 + i * i + 5 + digits(i * 7919);
    return score + garbage(noise);
}
static u64 deep(u64 n, u64 seed) {
    u64 total = garbage(seed);
    for (u64 i = 1; i <= n; i++) total += 6 + digits(i);
    return total;
}
static u64 floats(u64 n) {
    volatile double x = 1.0;
    for (u64 i = 0; i < n; i++) { double y = x * 1.5; x = y - 0.25; }
    double last = x;
    u64 bits;
    memcpy(&bits, &last, sizeof bits);
    return bits;
}
static u64 fold(const u64 *p, size_t n) {
    u64 acc = n;
    for (size_t i = 0; i < n; i++) acc = acc * 31 + p[i];
    return acc;
}

static void scalars(void) {
    const u64 edge[] = {0, 1, 2, 0x7fffffffffffffff, 0x8000000000000000, 0xfedcba9876543210, UINT64_MAX};
    enum { E = sizeof edge / sizeof *edge };
    same("t_none", t_none(), 0x8000000000000001);
    for (int i = 0; i < E; i++) {
        same("t_one", t_one(edge[i]), ~edge[i]);
        same("t_context", t_context(edge[i]), 0);
        for (int j = 0; j < E; j++) same("t_two", t_two(edge[i], edge[j]), edge[i] - edge[j]);
        u64 v[6];
        for (int j = 0; j < 6; j++) v[j] = edge[(i + j) % E];
        same("t_six", t_six(v[0], v[1], v[2], v[3], v[4], v[5]),
             v[0] + v[1] * 3 + v[2] * 5 + v[3] * 7 + v[4] * 11 + v[5] * 13);
        same("t_float", t_float((u64)i * 9), floats((u64)i * 9));
    }
}

static void arrays(void) {
    enum { N = 4096 };
    u64 *store = calloc(N + 2, sizeof *store), *copy = calloc(N + 2, sizeof *store);
    if (!store || !copy) exit(1);
    u64 x = 1;
    for (int i = 0; i < N + 2; i++) copy[i] = store[i] = x = x * 6364136223846793005 + 1442695040888963407;
    const size_t lengths[] = {0, 1, 2, 3, 63, 64, 65, 1000, N};
    for (size_t i = 0; i < sizeof lengths / sizeof *lengths; i++) {
        // Start at an odd and an even word. The header replaces a data word.
        for (size_t at = 1; at < 3; at++) {
            size_t n = lengths[i];
            if (at + n > N + 2) continue;
            u64 saved = store[at - 1];
            store[at - 1] = n;
            same("t_fold", t_fold(store + at, n), fold(copy + at, n));
            store[at - 1] = saved;
        }
    }
    same("borrowed storage", (u64)memcmp(store, copy, (N + 2) * sizeof *store), 0);
    store[0] = 4;
    same("t_at", t_at(store + 1, 4), copy[4]);
    free(store);
    free(copy);
}

static void registers(void) {
    static u64 list[] = {3, 11, 22, 33};
    const struct { const char *name; void *fn; u64 args[6], want; } calls[] = {
        {"t_none", (void *)t_none, {0}, 0x8000000000000001},
        {"t_six", (void *)t_six, {1, 2, 3, 4, 5, 6}, 1 + 6 + 15 + 28 + 55 + 78},
        {"t_fold", (void *)t_fold, {(u64)(list + 1), 3}, fold(list + 1, 3)},
        {"t_float", (void *)t_float, {50}, floats(50)},
        {"t_words", (void *)t_words, {20000}, words(20000)},
        {"t_mapped", (void *)t_mapped, {300}, 300 * 5 + 9},
        {"t_live", (void *)t_live, {500, 2000000}, live(500, 2000000)},
        {"t_deep", (void *)t_deep, {200, 100000}, deep(200, 100000)},
    };
    for (size_t i = 0; i < sizeof calls / sizeof *calls; i++) {
        u64 result = 0;
        same(calls[i].name, probe(calls[i].fn, calls[i].args, &result), 0);
        same(calls[i].name, result, calls[i].want);
    }
}

static __attribute__((noinline)) u64 from_depth(int depth, u64 n, u64 noise) {
    volatile u64 pad[64];
    pad[depth % 64] = n;
    u64 result = depth ? from_depth(depth - 1, n, noise) : t_live(n, noise);
    return result + pad[depth % 64] - n;
}

// The first call comes from about 1 MiB further down the stack. A scan limit
// kept from that call would hide the roots of the calls that follow it.
static void depth(void) {
    for (int i = 0; i < 4; i++)
        same("t_live", from_depth(i % 2 ? 0 : 2000, 200, 1000000), live(200, 1000000));
}

// Fill a C frame with addresses inside the Vela arena, one for each 16 KiB.
// If the collector read this frame, it would keep every block. The arena
// would fill, and each step would trap or need a collection of its own, far
// past the time limit of the test. The test passes the address from nm.
static __attribute__((noinline)) void frame(const char *address) {
    enum { STEP = 16384, COUNT = 234881024 / STEP };
    volatile u64 roots[COUNT];
    u64 arena = strtoull(address, NULL, 16) + (u64)_dyld_get_image_vmaddr_slide(0);
    for (u64 i = 0; i < COUNT; i++) roots[i] = arena + i * STEP + 64;
    same("t_words", t_words(20000), words(20000));
    for (u64 i = 0; i < COUNT; i++) same("root", roots[i], arena + i * STEP + 64);
}

static void collection(void) {
    // One call allocates 655 MB of words, almost three times the arena.
    same("t_words", t_words(20000), words(20000));
    // Many short calls allocate the same amount in total.
    for (u64 i = 0; i < 2000; i++) same("t_words", t_words(10), words(10));
    // Text goes through the small allocator, with live roots in the frame.
    same("t_live", t_live(2000, 6000000), live(2000, 6000000));
    same("t_deep", t_deep(1000, 1000000), deep(1000, 1000000));
    // One call maps 6 GB of large buffers, above the limit of 4 GiB.
    same("t_mapped", t_mapped(3000), 3000 * 5 + 9);
#ifdef SECOND
    for (u64 i = 0; i < 3; i++) {
        same("s_words", s_words(9000 + i), words(9000 + i));
        same("t_live", t_live(300, 1000000), live(300, 1000000));
        same("s_live", s_live(400, 1000000), live(400, 1000000));
        same("t_words", t_words(9000 + i), words(9000 + i));
    }
#endif
}

int main(int argc, char **argv) {
    const char *group = argc > 1 ? argv[1] : "";
    u64 list[] = {2, 5, 6};
    if (!strcmp(group, "scalars")) scalars();
    else if (!strcmp(group, "arrays")) arrays();
    else if (!strcmp(group, "registers")) registers();
    else if (!strcmp(group, "collection")) collection();
    else if (!strcmp(group, "depth")) depth();
    else if (!strcmp(group, "frame") && argc == 3) { t_none(); frame(argv[2]); }
    else if (!strcmp(group, "short")) return (int)(t_fold(list + 1, 1) & 0);
    else if (!strcmp(group, "long")) return (int)(t_fold(list + 1, 3) & 0);
    else if (!strcmp(group, "bounds")) return (int)(t_at(list + 1, 2) & 0);
    else if (!strcmp(group, "fail")) return (int)(t_fail(1) & 0);
    else return 1;
    printf("%d\n", checks);
    return 0;
}
