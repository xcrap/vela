// A stand-in for a flagged Vela program: its own kernel table, its own Metal
// source and the same loops in C. bridge_test.py builds and runs it.
#import <Foundation/Foundation.h>
#include <mach/mach.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include "vela_gpu.h"

#define STR(...) #__VA_ARGS__
#ifdef BROKEN_SOURCE
const char vela_gpu_source[] = "kernel void nothing( {\n";
#else
const char vela_gpu_source[] =
"#include <metal_stdlib>\nusing namespace metal;\n"
"#define CALL constant ulong *args [[buffer(0)]], device atomic_uint *fault [[buffer(1)]]\n"
"#define FAIL(code) { atomic_store_explicit(fault, code, memory_order_relaxed); return; }\n"
// work, start, end, scalars, out. Keeps the word behind its last argument.
"#define SPARE(name, count) kernel void name(CALL, device ulong *out [[buffer(2)]], "
"uint at [[thread_position_in_grid]]) { out[args[1] + at] = args[count]; }\n"
STR(
// work, start, end, factor, in, out
kernel void scale(CALL, device const uint *in [[buffer(2)]], device uint *out [[buffer(3)]],
                  uint at [[thread_position_in_grid]]) {
    ulong i = args[1] + at;
    if (i >= args[4] || i >= args[5]) FAIL(1)
    out[i] = in[i] * uint(args[3]) + uint(i);
}
// work, start, end, a, b, out
kernel void fuse(CALL, device const float *a [[buffer(2)]], device const float *b [[buffer(3)]],
                 device float *out [[buffer(4)]], uint at [[thread_position_in_grid]]) {
    ulong i = args[1] + at;
    out[i] = a[i] * b[i] + a[i];
}
// work, start, end, trap at, code, values
kernel void trap(CALL, device ulong *values [[buffer(2)]], uint at [[thread_position_in_grid]]) {
    // Generated kernels do the same if they might run for long after a fault.
    if (*(device const uint *)fault) return;
    ulong i = args[1] + at;
    values[i] = values[i] + 1;
    if (i == args[3]) FAIL(uint(args[4]))
}
// work, first row, last row, first column, last column, width, in, out
kernel void plane(CALL, device const uchar *in [[buffer(2)]], device uint *out [[buffer(3)]],
                  uint2 at [[thread_position_in_grid]]) {
    ulong row = args[1] + at.y; ulong column = args[3] + at.x;
    out[row * args[5] + column] = uint(in[row * args[5] + column]) + uint(row * 1000 + column);
}
// work, start, end, most, out. The cost of an iteration rises in the middle.
kernel void spin(CALL, device uint *out [[buffer(2)]], uint at [[thread_position_in_grid]]) {
    ulong i = args[1] + at; ulong half_way = args[4] / 2;
    ulong turns = args[3] * (i < half_way ? i : args[4] - i) / half_way;
    uint x = uint(i);
    for (ulong k = 0; k < turns * turns / args[3]; k++) x = x * 1664525u + 1013904223u;
    out[i] = x;
}
SPARE(few, 5) SPARE(many, 32) SPARE(most, 511)
);
#endif
const uint64_t vela_gpu_source_size = sizeof vela_gpu_source - 1;
// Both libraries hold every kernel, and the bridge may take any of the two.
const struct vela_gpu_piece vela_gpu_pieces[] = {{ sizeof vela_gpu_source - 1, 3 }};
const uint64_t vela_gpu_piece_count = 1;

enum { U8 = 0 << VELA_GPU_SIZE_SHIFT, U32 = 2 << VELA_GPU_SIZE_SHIFT, U64 = 3 << VELA_GPU_SIZE_SHIFT };
static const uint8_t scale_roles[] = { 0, 0, 0, 0, U32 | VELA_GPU_READ, U32 | VELA_GPU_WRITE };
static const uint8_t fuse_roles[] = { 0, 0, 0, U32 | VELA_GPU_READ, U32 | VELA_GPU_READ, U32 | VELA_GPU_WRITE };
static const uint8_t trap_roles[] = { 0, 0, 0, 0, 0, U64 | VELA_GPU_READ_WRITE };
static const uint8_t plane_roles[] = { 0, 0, 0, 0, 0, 0, U8 | VELA_GPU_READ, U32 | VELA_GPU_WRITE };
// work, first step, last step, a, b, c and then 0, 0, verdict
static const uint8_t begin_roles[] = { 0, 0, 0, U32 | VELA_GPU_READ_WRITE, U32 | VELA_GPU_READ_WRITE, U64 | VELA_GPU_READ_WRITE };
static const uint8_t end_roles[] = { 0, 0, 0 };
static const uint8_t spin_roles[] = { 0, 0, 0, 0, U32 | VELA_GPU_WRITE };
static const uint8_t few_roles[5] = { [4] = U64 | VELA_GPU_WRITE };
static const uint8_t many_roles[32] = { [31] = U64 | VELA_GPU_WRITE };
static const uint8_t most_roles[511] = { [510] = U64 | VELA_GPU_WRITE };
static const uint8_t over_roles[512] = { [511] = U64 | VELA_GPU_WRITE };
enum { SCALE, FUSE, TRAP, PLANE, BEGIN, END, SPIN, ABSENT, BOUNDED, TWICE, GRID, BEGUN, LATER, FEW, MANY, MOST, OVER, LINEAR };
// A turn of the inner loop of the last one has 3 operations and all else 7.
const struct vela_gpu_kernel vela_gpu_kernels[] = {
    { "scale", "scaled", scale_roles, sizeof scale_roles, 1, VELA_GPU_MAY_FAULT, 0, 120, 0 },
    { "fuse", "fused", fuse_roles, sizeof fuse_roles, 1, 0, 0, 120, 0 },
    { "trap", "trapped", trap_roles, sizeof trap_roles, 1, VELA_GPU_MAY_FAULT, 0, 120, 0 },
    { "plane", "planes", plane_roles, sizeof plane_roles, 2, 0, 0, 120, 0 },
    { "", "steps", begin_roles, sizeof begin_roles, 1, VELA_GPU_BEGIN, 0, 120, 0 },
    { "", "steps", end_roles, sizeof end_roles, 1, VELA_GPU_END, 0, 120, 0 },
    { "spin", "spun", spin_roles, sizeof spin_roles, 1, 0, 0, 120, 0 },
    { "absent", "missing", scale_roles, sizeof scale_roles, 1, 0, 0, 120, 0 },
    { "spin", "bounded", spin_roles, sizeof spin_roles, 1, VELA_GPU_BOUNDED, 0, 120, 0 },
    { "spin", "twice", spin_roles, sizeof spin_roles, 1, VELA_GPU_BOUNDED | VELA_GPU_TWICE, 0, 120, 0 },
    { "plane", "grid", plane_roles, sizeof plane_roles, 2, VELA_GPU_BOUNDED, 0, 120, 0 },
    { "scale", "begun", scale_roles, sizeof scale_roles, 1, VELA_GPU_BOUNDED, 50000000, 60, 0 },
    { "spin", "later", spin_roles, sizeof spin_roles, 1, 0, 90000000, 0, 0 },
    { "few", "spare5", few_roles, sizeof few_roles, 1, 0, 0, 120, 0 },
    { "many", "spare32", many_roles, sizeof many_roles, 1, 0, 0, 120, 0 },
    { "most", "spare511", most_roles, sizeof most_roles, 1, 0, 0, 120, 0 },
    { "most", "spare512", over_roles, sizeof over_roles, 1, 0, 0, 120, 0 },
    { "scale", "linear", scale_roles, sizeof scale_roles, 1, VELA_GPU_BOUNDED | 3 << VELA_GPU_TURN_SHIFT | 7 << VELA_GPU_OUTSIDE_SHIFT, 0, 120, 0 },
};
const uint64_t vela_gpu_kernel_count = 18;

// Call as the compiler does: one 16-byte slot per argument, pushed in order.
static uint64_t offer(uint64_t kernel, const uint64_t *values) {
    uint64_t count = vela_gpu_kernels[kernel].count;
    uint64_t stack[2 * 512] = { 0 };
    for (uint64_t i = 0; i < count; i++) stack[2 * (count - 1 - i)] = values[i];
    return vela_gpu_run(kernel, &stack[2 * (count - 1)]);
}
#define OFFER(kernel, ...) offer(kernel, (uint64_t[]){ __VA_ARGS__ })

// The element count is in the word before the payload, as in the runtime.
// Guard words after the payload show a store outside the array.
enum { HEAD = 16, GUARD = 64 };
static size_t extent(uint64_t bytes) { return (HEAD + bytes + GUARD + 16383) & ~(size_t)16383; }
static void *array(uint64_t count, uint64_t size) {
    char *base = mmap(NULL, extent(count * size), PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0);
    if (base == MAP_FAILED) abort();
    memcpy(base + HEAD - 8, &count, 8);
    memset(base + HEAD + count * size, 0xa5, GUARD);
    return base + HEAD;
}
static void release(void *payload, uint64_t size) {
    uint64_t bytes = ((uint64_t *)payload)[-1] * size;
    for (int i = 0; i < GUARD; i++)
        if (((uint8_t *)payload)[bytes + i] != 0xa5) { puts("guard overwritten"); exit(1); }
    vela_gpu_unmap((uint64_t)payload - HEAD, extent(bytes));
    munmap((char *)payload - HEAD, extent(bytes));
}
static void check(const char *what, uint64_t n, const void *got, const void *want, size_t bytes) {
    if (!memcmp(got, want, bytes)) return;
    printf("%s n=%llu differs\n", what, n);
    exit(1);
}
#define ADDRESS(p) ((uint64_t)(p))
// Enough to wait five seconds for a shader, even on a very busy machine. More
// would make the iterations too long for a loop with as few of them as SOME.
#define HUGE_WORK UINT64_C(20000000000)
#define SOME 5003

static uint32_t noise(void) {
    static uint32_t seed = 1;
    seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5;
    return seed;
}

static void run_scaled(uint64_t kernel, uint64_t n, uint64_t start, uint64_t work) {
    uint32_t *in = array(n, 4), *out = array(n, 4), *want = array(n, 4);
    for (uint64_t i = 0; i < n; i++) { in[i] = noise(); out[i] = want[i] = 77; }
    for (uint64_t i = start; i < n; i++) want[i] = in[i] * 3 + (uint32_t)i;
    if (!OFFER(kernel, work, start, n, 3, ADDRESS(in), ADDRESS(out)))
        for (uint64_t i = start; i < n; i++) out[i] = in[i] * 3 + (uint32_t)i;
    check("scale", n, out, want, n * 4);
    release(in, 4); release(out, 4); release(want, 4);
}

static void run_scale(uint64_t n, uint64_t start, uint64_t work) { run_scaled(SCALE, n, start, work); }

// Ten steps of a loop whose inner one makes 64 turns, and an ordinary loop.
static void run_linear_batch(uint64_t n, uint64_t other) {
    uint32_t *a = array(n, 4), *b = array(n, 4);
    uint64_t *c = array(n, 8), work = n * (7 + 3 * 64), steps = 10;
    uint64_t ok = OFFER(BEGIN, steps * (work + other), 0, steps, ADDRESS(a), ADDRESS(b), ADDRESS(c));
    for (uint64_t i = 0; ok && i < steps; i++) {
        ok = OFFER(LINEAR, work, 0, n, 3, ADDRESS(a), ADDRESS(b));
        if (ok && other) ok = OFFER(SCALE, other, 0, n, 3, ADDRESS(a), ADDRESS(b));
    }
    OFFER(END, 0, 0, ok);
    release(a, 4); release(b, 4); release(c, 8);
}

static void run_fuse(uint64_t n) {
#pragma clang fp contract(off)
    float *a = array(n, 4), *b = array(n, 4), *out = array(n, 4), *want = array(n, 4);
    for (uint64_t i = 0; i < n; i++) {
        a[i] = (float)noise() / 65536.0f + 1.0f;
        b[i] = (float)noise() / 65536.0f - 30000.0f;
        want[i] = a[i] * b[i] + a[i];
    }
    if (!OFFER(FUSE, HUGE_WORK, 0, n, ADDRESS(a), ADDRESS(b), ADDRESS(out))) memcpy(out, want, n * 4);
    check("fuse", n, out, want, n * 4);
    release(a, 4); release(b, 4); release(out, 4); release(want, 4);
}

// Declined or not, the array must hold what the loop has to see.
static void run_trap(uint64_t n, uint64_t at, uint64_t code) {
    uint64_t *values = array(n, 8), *want = array(n, 8);
    for (uint64_t i = 0; i < n; i++) values[i] = want[i] = noise();
    uint64_t done = OFFER(TRAP, HUGE_WORK, 0, n, at, code, ADDRESS(values));
    for (uint64_t i = 0; done && i < n; i++) want[i]++;
    if (done && at < n) { puts("a fault was ignored"); exit(1); }
    check("trap", n, values, want, n * 8);
    release(values, 8); release(want, 8);
}

// Views begin in the middle of an array, and only part of it is written.
static void run_grid(uint64_t kernel, uint64_t work, uint64_t rows, uint64_t width, uint64_t skip) {
    uint64_t n = rows * width;
    uint8_t *in = array(n + skip, 1);
    uint32_t *out = array(n + skip, 4), *want = array(n + skip, 4);
    for (uint64_t i = 0; i < n + skip; i++) { in[i] = (uint8_t)noise(); out[i] = want[i] = 5; }
    uint64_t views[] = { n, ADDRESS(in + skip), n, ADDRESS(out + skip) }, tag = UINT64_C(1) << 63;
    bool cut = rows > 2 && width > 2;
    for (int pass = 0; pass < 2; pass++) {
        uint32_t *to = pass ? out : want;
        if (pass && OFFER(kernel, work, cut, rows - cut, cut, width - cut, width,
                          ADDRESS(&views[1]) | tag, ADDRESS(&views[3]) | tag)) break;
        for (uint64_t y = cut; y < rows - cut; y++)
            for (uint64_t x = cut; x < width - cut; x++)
                to[skip + y * width + x] = (uint32_t)(in[skip + y * width + x] + y * 1000 + x);
    }
    check("plane", n, out, want, (n + skip) * 4);
    release(in, 1); release(out, 4); release(want, 4);
}

static void run_plane(uint64_t rows, uint64_t width, uint64_t skip) { run_grid(PLANE, HUGE_WORK, rows, width, skip); }

// Work that the estimate does not show, as in a loop without a known end.
static void run_spin(uint64_t kernel, uint64_t n, uint64_t most, uint64_t work) {
    uint32_t *out = array(n, 4), *want = array(n, 4);
    for (uint64_t i = 0; i < n; i++) {
        uint64_t turns = most * (i < n / 2 ? i : n - i) / (n / 2);
        want[i] = (uint32_t)i;
        for (uint64_t k = 0; k < turns * turns / most; k++) want[i] = want[i] * 1664525u + 1013904223u;
    }
    if (!OFFER(kernel, work, 0, n, most, ADDRESS(out))) memcpy(out, want, n * 4);
    check("spin", n, out, want, n * 4);
    release(out, 4); release(want, 4);
}

// Every bit of these arguments is set, so they show if they lie where the
// kernel of a later call looks for its zero.
static uint64_t offer_spare(uint64_t kernel, uint64_t work, uint64_t start, uint64_t end, uint64_t *out) {
    uint64_t values[512];
    memset(values, 0xff, sizeof values);
    values[0] = work;
    values[1] = start;
    values[2] = end;
    values[vela_gpu_kernels[kernel].count - 1] = ADDRESS(out);
    return offer(kernel, values);
}

static bool run_spare(uint64_t kernel, uint64_t n) {
    uint64_t *out = array(n, 8), *want = array(n, 8);
    for (uint64_t i = 0; i < n; i++) out[i] = 7;
    bool done = offer_spare(kernel, HUGE_WORK, 0, n, out);
    for (uint64_t i = 0; !done && i < n; i++) want[i] = 7;
    check("spare", n, out, want, n * 8);
    release(out, 8); release(want, 8);
    return done;
}

// Each loop of the batch fills a part of c. The 32 arguments of every other
// one take 256 bytes, so the next call may begin right behind them in the
// memory of the device. A zero that was not sent along shows there.
static void run_spare_batch(uint64_t part, uint64_t steps) {
    uint64_t n = part * steps, *c = array(n, 8), *want = array(n, 8);
    uint32_t *a = array(n, 4), *b = array(n, 4);
    for (uint64_t i = 0; i < n; i++) c[i] = 7;
    uint64_t ok = OFFER(BEGIN, HUGE_WORK, 0, steps, ADDRESS(a), ADDRESS(b), ADDRESS(c));
    for (uint64_t s = 0; ok && s < steps; s++) ok = offer_spare(s % 2 ? FEW : MANY, n, s * part, (s + 1) * part, c);
    if (!OFFER(END, 0, 0, ok)) { puts("a batch was not completed"); exit(1); }
    check("spare batch", n, c, want, n * 8);
    release(a, 4); release(b, 4); release(c, 8); release(want, 8);
}

// A step loop. Each step reads what the previous one wrote, through both
// arrays. In the bad step the device faults or the program gives up.
enum { FINE, FAULT, GIVE_UP };
static void step_on_the_cpu(uint64_t n, uint64_t step, uint32_t *a, uint32_t *b, uint64_t *c) {
    for (uint64_t i = 0; i < n; i++) b[i] = a[i] * (uint32_t)(step + 3) + (uint32_t)i;
    for (uint64_t i = n / 3; i < n; i++) a[i] = b[i] * (uint32_t)step + (uint32_t)i;
    for (uint64_t i = 0; i < n; i++) c[i]++;
}
static void run_batch(uint64_t n, uint64_t steps, uint64_t bad, int how) {
    uint32_t *a = array(n, 4), *b = array(n, 4), *a2 = array(n, 4), *b2 = array(n, 4);
    uint64_t *c = array(n, 8), *c2 = array(n, 8);
    for (uint64_t i = 0; i < n; i++) { a[i] = a2[i] = noise(); b[i] = b2[i] = 9; c[i] = c2[i] = i; }
    uint64_t ok = OFFER(BEGIN, HUGE_WORK, 0, steps, ADDRESS(a), ADDRESS(b), ADDRESS(c));
    if (ok) {
        for (uint64_t s = 0; ok && s < steps; s++) {
            // Later loops would fault differently, but must not run any more.
            uint64_t at = how == FAULT && s >= bad ? n - 1 : UINT64_MAX, code = s == bad ? 4 : 5;
            ok = !(how == GIVE_UP && s == bad) && OFFER(SCALE, n * 3, 0, n, s + 3, ADDRESS(a), ADDRESS(b)) &&
                OFFER(SCALE, n * 2, n / 3, n, s, ADDRESS(b), ADDRESS(a)) &&
                OFFER(TRAP, n * 2, 0, n, at, code, ADDRESS(c));
        }
        ok = OFFER(END, 0, 0, ok);
        if (ok && how != FINE && bad < steps) { puts("a failed batch was published"); exit(1); }
    }
    for (uint64_t s = 0; ok && s < steps; s++) step_on_the_cpu(n, s, a2, b2, c2);
    check("batch a", n, a, a2, n * 4);
    check("batch b", n, b, b2, n * 4);
    check("batch c", n, c, c2, n * 8);
    release(a, 4); release(b, 4); release(a2, 4); release(b2, 4); release(c, 8); release(c2, 8);
}

// One of three kernels in a batch has an empty range. A caller that ignores
// its answer and even asks for a commit must not get one.
static void run_hollow(uint64_t n, uint64_t shape, uint64_t place, uint64_t work) {
    uint32_t *a = array(n, 4), *b = array(n, 4), *a2 = array(n, 4), *b2 = array(n, 4);
    uint64_t *c = array(n, 8), *c2 = array(n, 8);
    for (uint64_t i = 0; i < n; i++) { a[i] = a2[i] = noise(); b[i] = b2[i] = noise(); c[i] = c2[i] = i; }
    if (OFFER(BEGIN, work, 0, 1, ADDRESS(a), ADDRESS(b), ADDRESS(c))) {
        for (uint64_t k = 0; k < 3; k++) {
            uint64_t rows = shape == 1 || shape == 2 ? 3 : 7, width = shape == 0 || shape == 2 ? 2 : 9, done;
            if (k != place) done = OFFER(SCALE, n, 0, n, 5, ADDRESS(a), ADDRESS(b));
            else if (shape < 3) done = OFFER(PLANE, 1, 3, rows, 2, width, 10, ADDRESS(a), ADDRESS(b));
            else done = OFFER(shape == 3 ? SCALE : ABSENT, 1, 4, 4, 5, ADDRESS(a), ADDRESS(b));
            if (done != (k < place)) { printf("kernel %llu answered %llu\n", k, done); exit(1); }
        }
        if (OFFER(END, 0, 0, 1)) { puts("a batch with an empty range was published"); exit(1); }
    }
    check("hollow a", n, a, a2, n * 4);
    check("hollow b", n, b, b2, n * 4);
    check("hollow c", n, c, c2, n * 8);
    release(a, 4); release(b, 4); release(a2, 4); release(b2, 4); release(c, 8); release(c2, 8);
}

static uint64_t footprint(void) {
    task_vm_info_data_t info;
    mach_msg_type_number_t size = TASK_VM_INFO_COUNT;
    if (task_info(mach_task_self(), TASK_VM_INFO, (task_info_t)&info, &size)) abort();
    return info.phys_footprint;
}

static void repeat(uint64_t times) {
    uint64_t n = 1024, before = 0;
    uint32_t *in = array(n, 4), *out = array(n, 4);
    for (uint64_t k = 0; k < times; k++) {
        if (k == times / 4) before = footprint();
        in[k % n] = (uint32_t)k;
        if (!OFFER(SCALE, HUGE_WORK, 0, n, k, ADDRESS(in), ADDRESS(out)) ||
            out[k % n] != (uint32_t)(k * k + k % n)) { puts("repeat differs"); exit(1); }
    }
    printf("grown %lld\n", (long long)(footprint() - before));
    release(in, 4); release(out, 4);
}

static void spawn(uint64_t work) {
    run_scale(SOME, 0, work);
    fflush(stdout);
    pid_t child = fork();
    if (!child) {
        run_scale(SOME, 0, work);
        run_trap(SOME, 7, 2);
        puts("child done");
        fflush(stdout);
        vela_gpu_exit(); // as abi.s does
        _exit(0);
    }
    int status = 0;
    waitpid(child, &status, 0);
    run_scale(SOME, 0, work);
    printf("child status %d\n", WIFEXITED(status) ? WEXITSTATUS(status) : -WTERMSIG(status));
}

int main(int argc, char **argv) {
    const char *what = argc > 1 ? argv[1] : "";
    uint64_t value = argc > 2 ? strtoull(argv[2], NULL, 10) : 0;
    uint64_t sizes[] = { 0, 1, 31, 32, 33, 1023, 1024, 1025, (1 << 20) + 3 };
    if (!strcmp(what, "lengths")) {
        for (int i = 0; i < 9; i++) {
            run_scale(sizes[i], 0, HUGE_WORK);
            run_scale(sizes[i], sizes[i] / 3, HUGE_WORK);
            run_fuse(sizes[i]);
            run_trap(sizes[i], UINT64_MAX, 1);
        }
    } else if (!strcmp(what, "planes")) {
        uint64_t sides[] = { 0, 1, 31, 33, 130 };
        for (int i = 0; i < 25; i++) run_plane(sides[i / 5], sides[i % 5], (uint64_t)i % 4);
        run_plane(1021, 1031, 3);
    } else if (!strcmp(what, "faults")) {
        for (uint64_t code = 1; code <= 4; code++) run_trap(40000, 39999, code);
        run_trap(3, 0, 1);
        run_trap(40000, UINT64_MAX, 1);
    } else if (!strcmp(what, "batches")) {
        uint64_t steps[] = { 1, 2, 3, 100, 700 };
        for (int i = 1; i < 9; i++)
            for (int k = 0; k < 5 - 2 * (i == 8); k++) run_batch(sizes[i], steps[k], 0, FINE);
        run_batch(100, 0, 0, FINE);
    } else if (!strcmp(what, "broken")) {
        uint64_t bad[] = { 0, 1, 50, 99 };
        for (int how = FAULT; how <= GIVE_UP; how++)
            for (int k = 0; k < 4; k++) { run_batch(1000, 100, bad[k], how); run_batch(300000, 100, bad[k], how); }
        run_batch(1000, 100, 0, FINE);
    } else if (!strcmp(what, "batch")) { run_batch(5000, 300, 0, FINE); run_batch(5000, 300, 0, FINE);
    } else if (!strcmp(what, "spin")) {
        for (int i = 0; i < 3; i++) run_spin(SPIN, 200000, 500, 200000 * 16);
    } else if (!strcmp(what, "first")) {
        // The same loop and estimate, first without a promise and then with one.
        run_spin(SPIN, 200000, 100, value);
        run_spin(BOUNDED, 200000, 100, value);
    } else if (!strcmp(what, "twice")) { run_spin(TWICE, 200000, 100, value);
    } else if (!strcmp(what, "again")) {
        // Both sides of each limit if a thread may start over. The last loop
        // gains enough, because that compares the plain estimate.
        static const uint64_t sides[][2] = { { 200000, 100000 }, { 300, 2080000 }, { 300, 2085000 },
            { 101, 415000 }, { 101, 420000 }, { 201, 420000 } };
        for (int i = 0; i < 6; i++) run_spin(TWICE, sides[i][0], 1, sides[i][0] * sides[i][1]);
    } else if (!strcmp(what, "threads")) {
        // The same work for the loop, shared by few or many threads.
        run_scale(1 << 20, 0, HUGE_WORK);
        uint64_t threads[] = { 1000, 1, 3, 32767, 32768 };
        for (int i = 0; i < 5; i++) run_scale(threads[i], 0, value);
    } else if (!strcmp(what, "linear")) {
        // Iterations and turns on both sides of each limit, for a loop that the
        // CPU shortens and then for one that it does not.
        static const uint64_t sides[][2] = { { 65536, 63 }, { 65536, 64 }, { 40000, 94 }, { 40000, 93 },
                                             { 1280, 256000 }, { 1279, 256000 },
                                             // These hold the device for 101 ms, so they have to gain ten times.
                                             { 12794, 280000 }, { 12792, 280000 } };
        run_scale(1 << 20, 0, HUGE_WORK);
        for (int k = 0; k < 2; k++)
            for (int i = 0; i < 8; i++)
                run_scaled(k ? SCALE : LINEAR, sides[i][0], 0, sides[i][0] * (7 + 3 * sides[i][1]));
    } else if (!strcmp(what, "steps")) {
        // The CPU needs 10 of the 199 operations of each iteration. So the
        // linear loop is enough for a batch, or not, or with the other one.
        run_scale(1 << 20, 0, HUGE_WORK);
        run_linear_batch(100000, 0);
        run_linear_batch(40000, 900000);
        run_linear_batch(40000, 0);
    } else if (!strcmp(what, "heavy")) {
        // Three threads do most of the work in a batch that looks worthwhile.
        uint32_t *a = array(300, 4), *b = array(300, 4);
        uint64_t *c = array(300, 8);
        for (int i = 0; i < 300; i++) { a[i] = (uint32_t)i; b[i] = 7; }
        for (int i = 0; i < 4; i++) {
            if (!OFFER(BEGIN, HUGE_WORK, 0, 5, ADDRESS(a), ADDRESS(b), ADDRESS(c))) continue;
            if (!OFFER(SCALE, value, 0, 300, 3, ADDRESS(a), ADDRESS(b))) return puts("refused a light loop"), 1;
            if (OFFER(SCALE, HUGE_WORK / 5, 0, 3, 3, ADDRESS(a), ADDRESS(b))) return puts("took a heavy loop"), 1;
            if (OFFER(END, 0, 0, 1)) return puts("completed a broken batch"), 1;
            for (int k = 0; k < 300; k++) if (b[k] != 7) return puts("kept a result"), 1;
        }
        release(a, 4); release(b, 4); release(c, 8);
    } else if (!strcmp(what, "long")) {
        // Nothing is known about the kernel yet, except for its estimate.
        run_scale(value, 0, value * 30000000);
    } else if (!strcmp(what, "crowd")) {
        // Nothing vouches for the estimate of this kernel.
        run_spin(SPIN, value, 1, value * 100);
    } else if (!strcmp(what, "later")) {
        // Its loop of unknown length starts after 90 ms of other work.
        run_spin(LATER, value, 1, value * 100);
    } else if (!strcmp(what, "masked")) {
        // Every iteration might take 60 ms by its estimate, but none does.
        for (int i = 0; i < 2; i++) run_spin(BOUNDED, value, 1, value * 500000);
    } else if (!strcmp(what, "rows")) {
        run_plane(102, 13002, 0);
        run_grid(GRID, 1300000 * UINT64_C(1300000), 102, 13002, 0);
    } else if (!strcmp(what, "harmless")) {
        // So might the loops of this batch, although only one after the other.
        uint32_t *a = array(300, 4), *b = array(300, 4);
        uint64_t *c = array(300, 8), ok = OFFER(BEGIN, HUGE_WORK, 0, 2000, ADDRESS(a), ADDRESS(b), ADDRESS(c));
        for (int i = 0; ok && i < 2000; i++) ok = OFFER(BOUNDED, 300 * UINT64_C(800000), 0, 300, 1, ADDRESS(a));
        OFFER(END, 0, 0, ok);
        release(a, 4); release(b, 4); release(c, 8);
    } else if (!strcmp(what, "spare")) {
        // Calls with many arguments leave their words behind for the next one.
        for (uint64_t n = SOME; n <= 400000; n += 400000 - SOME)
            if (!run_spare(MOST, n) || !run_spare(FEW, n) || !run_spare(MANY, n) || !run_spare(FEW, n))
                return puts("stayed on the CPU"), 1;
        run_spare_batch(500, 40);
    } else if (!strcmp(what, "over")) {
        if (run_spare(OVER, SOME)) return puts("took too many arguments"), 1;
    } else if (!strcmp(what, "few")) { run_batch(1000, 4, 0, FINE);
    } else if (!strcmp(what, "holds")) {
        // Both sides of each limit, first as single loops and then in batches
        // of one step: iterations, operations for each, taken or not.
        static const uint64_t sides[][3] = {
            { 100, 830000, 1 }, { 101, 840000, 0 }, { 199, 840000, 0 }, { 201, 840000, 1 },
            { 300, 4160000, 1 }, { 299, 4170000, 0 } };
        // Wait for the shaders of both kernels first. The loops below are too
        // short for that and would run on the CPU where setup takes longer.
        run_scale(1 << 20, 0, HUGE_WORK);
        run_scaled(BEGUN, 1 << 20, 0, HUGE_WORK);
        for (int i = 0; i < 6; i++) run_scale(sides[i][0], 0, sides[i][0] * sides[i][1]);
        // This kernel needs 50 ms before its first operation and then half as
        // long for each.
        static const uint64_t late[][2] = { { 100, 830000 }, { 101, 840000 }, { 300, 7490000 }, { 299, 7510000 } };
        for (int i = 0; i < 4; i++) run_scaled(BEGUN, late[i][0], 0, late[i][0] * late[i][1]);
        uint32_t *a = array(300, 4), *b = array(300, 4);
        uint64_t *c = array(300, 8);
        for (int i = 0; i < 6; i++) {
            // A batch that broke makes the bridge skip some.
            while (!OFFER(BEGIN, HUGE_WORK * 10, 0, 1, ADDRESS(a), ADDRESS(b), ADDRESS(c))) { }
            uint64_t n = sides[i][0], took = OFFER(SCALE, n * sides[i][1], 0, n, 3, ADDRESS(a), ADDRESS(b));
            if (took != sides[i][2] || OFFER(END, 0, 0, 1) != took) return printf("batch of %llu\n", n), 1;
        }
        release(a, 4); release(b, 4); release(c, 8);
    } else if (!strcmp(what, "wide")) {
        run_plane(1, 50000, 0); run_plane(3, 30000, 5); run_plane(50, 1000, 2); run_plane(1000, 50, 1);
    } else if (!strcmp(what, "grows")) {
        // The first loops end almost at once. That must not count as no time
        // at all, or the last one would seem to need none either.
        for (int i = 0; i < 20; i++) run_trap(3, UINT64_MAX, 1);
        run_trap(400000, UINT64_MAX, 1);
    } else if (!strcmp(what, "late")) {
        // The last of several pieces fails after the others have stored.
        for (uint64_t code = 1; code <= 4; code++) run_trap(400000, 399999, code);
        run_trap(400000, UINT64_MAX, 1);
    } else if (!strcmp(what, "hollow")) {
        run_hollow(1000, value / 3, value % 3, argc > 3 ? strtoull(argv[3], NULL, 10) : HUGE_WORK);
        run_hollow(300000, value / 3, value % 3, HUGE_WORK);
    } else if (!strcmp(what, "commands")) {
        // Other ways to start a process, during setup and after it.
        for (int i = 0; i < 40; i++) {
            run_scale(SOME, 0, i < 20 ? 5000000 : HUGE_WORK);
            char text[16] = "";
            FILE *pipe = popen("echo heard", "r");
            if (!pipe || !fgets(text, sizeof text, pipe) || strcmp(text, "heard\n")) return puts("popen failed"), 1;
            if (pclose(pipe) || system("exit 3") >> 8 != 3) return puts("a command failed"), 1;
        }
    } else if (!strcmp(what, "leave")) {
        // Unmap a stranger and then one of the arrays, and exit without END.
        uint64_t n = 300000;
        uint32_t *a = array(n, 4), *b = array(n, 4), *other = array(n, 4);
        uint64_t *c = array(n, 8);
        if (!OFFER(BEGIN, HUGE_WORK, 0, 9, ADDRESS(a), ADDRESS(b), ADDRESS(c))) return 1;
        for (int i = 0; i < 200; i++) {
            if (!OFFER(SCALE, n, 0, n, 3, ADDRESS(a), ADDRESS(b))) return 1;
            if (i == 20) release(other, 4);
            if (i == 190) release(a, 4);
            if (i == 190) break;
        }
    } else if (!strcmp(what, "ranges")) {
        uint32_t one[4] = { 4, 0, 9, 9 };
        uint64_t *slot = (uint64_t *)one;
        uint64_t bad[][2] = { { 5, 3 }, { 0, (uint64_t)-2 }, { (uint64_t)-5, 5 }, { 0, UINT64_C(1) << 32 } };
        for (int i = 0; i < 4; i++)
            if (OFFER(SCALE, HUGE_WORK, bad[i][0], bad[i][1], 1, ADDRESS(slot + 1), ADDRESS(slot + 1)))
                return puts("ran a bad range"), 1;
    } else if (!strcmp(what, "scale")) run_scale(SOME, 0, value);
    else if (!strcmp(what, "small")) for (int i = 0; i < 1000; i++) run_scale(8, 0, 100);
    else if (!strcmp(what, "warming")) {
        // Enough work for a warm device and too little to wait for a cold one.
        for (int i = 0; i < 400; i++) { run_scale(SOME, 0, 5000000); usleep(10000); }
    } else if (!strcmp(what, "hasty") || !strcmp(what, "hasty linear")) {
        // Offer one loop again and again until its shader is ready.
        uint64_t kernel = !strcmp(what, "hasty") ? SCALE : LINEAR;
        uint32_t *in = array(SOME, 4), *out = array(SOME, 4);
        uint64_t began = clock_gettime_nsec_np(CLOCK_UPTIME_RAW), waited = 0, refused = 0;
        while (!OFFER(kernel, value, 0, SOME, 3, ADDRESS(in), ADDRESS(out)))
            if (!refused++) waited = clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - began;
        printf("refused %llu times, first after %llu ns\n", refused, waited);
        release(in, 4); release(out, 4);
    } else if (!strcmp(what, "trap")) run_trap(SOME, UINT64_MAX, 1);
    else if (!strcmp(what, "subnormal")) {
        // Forty loops that fault, then forty that do not.
        for (int i = 0; i < 80; i++) run_trap(SOME, i < 40 ? 1 : UINT64_MAX, 4);
    }
    else if (!strcmp(what, "absent")) {
        uint64_t data[3] = { 1, 7, 7 };
        for (int i = 0; i < 3; i++)
            if (OFFER(ABSENT, HUGE_WORK, 0, 1, 1, ADDRESS(data + 1), ADDRESS(data + 2))) return 1;
    } else if (!strcmp(what, "repeat")) repeat(value);
    else if (!strcmp(what, "fork")) spawn(value ? value : HUGE_WORK);
    else if (!strcmp(what, "storm")) {
        // Workers that start before, during and after setup, and right after
        // a dispatch, as a server would start them.
        for (uint64_t i = 0; i < 12; i++) {
            if (i == value) run_scale(SOME, 0, 5000000);
            pid_t child = fork();
            if (!child) { run_trap(SOME, 7, 2); vela_gpu_exit(); _exit(3); }
            int status = 0;
            waitpid(child, &status, 0);
            if (!WIFEXITED(status) || WEXITSTATUS(status) != 3) return printf("worker %llu ended with %x\n", i, status), 1;
            if (i > value) run_scale(SOME, 0, HUGE_WORK);
        }
    }
    else return fputs("unknown case\n", stderr), 2;
    puts("done");
    return 0;
}
