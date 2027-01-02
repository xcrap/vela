// Runs one offered loop on the GPU, or declines it with every array intact.
#import "bridge.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static bool dispatched; // memory.m may hold buffers from here on

// One operation took the CPU between 0.1 and 3 ns in the examples.
double vela_gpu_cpu_ns(double work) { return work / 4; }

// So many turns of a linear step become a single one on the CPU, see affine.vel.
// Those left over at the end stay as they are.
static const double TURNS_AT_ONCE = 64;

double vela_gpu_cpu_work(uint64_t index, uint64_t work, MTLSize grid) {
    uint64_t flags = vela_gpu_kernels[index].flags, turn = flags >> VELA_GPU_TURN_SHIFT & 0xff;
    if (!turn) return work;
    double iterations = (double)grid.width * grid.height, each = work / iterations;
    double outside = MIN(flags >> VELA_GPU_OUTSIDE_SHIFT & 0xffff, each), turns = (each - outside) / turn;
    return iterations * (outside + turn * (turns - (TURNS_AT_ONCE - 1) * floor(turns / TURNS_AT_ONCE)));
}

// The screen can stand still while an iteration runs, since a loop is split only
// between them: the shorter time hardly shows, and the longer one is a visible
// hitch, which only a loop that gains a lot is worth.
static const double SHORT_HOLD_NS = 100e6, LONG_HOLD_NS = 500e6, GAIN = 10;

// The gain compares both sides at the usual speed, because an operation that is
// slow on the device is slow on the CPU as well. The device needs at least the
// time of one iteration. More of them than run at once take longer, but the CPU
// loses even more on those.
bool vela_gpu_holds_too_long(uint64_t index, uint64_t work, MTLSize grid) {
    double hold = vela_gpu_hold_ns(index, work, grid, 1);
    return hold > LONG_HOLD_NS ||
        (hold > SHORT_HOLD_NS && vela_gpu_cpu_ns(vela_gpu_cpu_work(index, work, grid)) < GAIN * vela_gpu_thread_ns(work, grid));
}

// Is a loop with this many scalar operations worth a dispatch of about
// 0.3 ms? Provisional, to be tuned with measurements. Without some 20 threads
// to share the work the CPU is faster.
static const char *not_worth(uint64_t index, uint64_t work, MTLSize grid) {
    if (work < 4000000 || work >> 63) return "";
    double cpu = vela_gpu_cpu_work(index, work, grid);
    if (cpu < 4000000) return "linear steps";
    if (vela_gpu_thread_ns(work, grid) >= vela_gpu_cpu_ns(cpu)) return "few iterations";
    return vela_gpu_holds_too_long(index, work, grid) ? "long iterations" : NULL;
}

// A batch waits once, about a millisecond in all, and then needs some 7
// microseconds of device time for each short loop. In tumble, drift and bodies
// one operation takes the CPU 0.1 to 0.6 ns. They drew level at 14, 5 and 8
// million operations, and at 36 million in 1,000 steps. These are the best
// times on a busy machine, so they are still provisional.
bool vela_gpu_worth_batch(double work, uint64_t steps) {
    return work >= 8000000 + steps * 32768 && work < UINT64_C(1) << 63;
}

// How long setup may take for a loop to wait for its end, in nanoseconds. That
// is the estimated time on the CPU, which limits the loss if the kernel is still
// not ready then. The estimate counts every turn of an inner loop, so a loop
// that leaves early can lose more: a Mandelbrot of 64 by 64 needs 1.9 ms and was
// estimated at 2.9. Setup takes at least 8 ms and mostly 10 to 20, or 45 to 120
// with new shaders. A loop that is done by then does not wait at all.
// All these times come from one M4 Pro. Nobody has measured another Mac.
static uint64_t patience(double work) {
    double cpu = vela_gpu_cpu_ns(work);
    return cpu < 20e6 ? 0 : (uint64_t)cpu;
}

// A loop that faults costs a dispatch, a rollback and the CPU loop, and data
// with subnormal numbers in it tends to stay that way. After each fault in a
// row skip twice as many offers as before. One success forgets them all.
struct pause { uint32_t faults, skip; };
static struct pause *pauses;

static void learn(uint64_t index, bool fault) {
    if (!pauses && (!fault || !(pauses = calloc(vela_gpu_kernel_count, sizeof *pauses)))) return;
    struct pause *pause = &pauses[index];
    pause->faults = fault ? MIN(pause->faults + 1, 10) : 0;
    pause->skip = (1u << pause->faults) - 1;
}

// Skip this offer? The first one of a pause names its length.
static bool paused(uint64_t index, uint64_t *length) {
    if (!pauses || !pauses[index].skip) return false;
    struct pause *pause = &pauses[index];
    *length = pause->skip == (1u << pause->faults) - 1 ? pause->skip : 0;
    pause->skip--;
    return true;
}

// The number of iterations. Vela compares u64 and i64 ranges differently and
// the call does not say which one this is. A bound they would disagree about
// counts as too many, which leaves the loop to the CPU.
static uint64_t extent(uint64_t start, uint64_t end) {
    if ((start | end) >> 63) return UINT64_MAX;
    return end > start ? end - start : 0;
}

static struct vela_gpu_refusal execute(uint64_t index, const uint64_t *args, MTLSize grid,
                                       id<MTLComputePipelineState> pipeline) {
    uint64_t began = vela_gpu_clock();
    struct vela_gpu_call call;
    struct vela_gpu_use use = { 0 };
    if (!vela_gpu_prepare_call(index, args, &call))
        return (struct vela_gpu_refusal){ .reason = VELA_GPU_ARGUMENTS };
    if (!vela_gpu_fault_word() || vela_gpu_fails("buffer") ||
        !vela_gpu_memory_bind(call.arrays, call.count, call.slots, &use))
        return (struct vela_gpu_refusal){ .reason = VELA_GPU_MEMORY };
    struct vela_gpu_progress done;
    vela_gpu_stream_open();
    vela_gpu_stream_add(index, args[0], vela_gpu_threads(index, args[0], grid, &call), pipeline, &call);
    struct vela_gpu_refusal refusal = vela_gpu_stream_close(&done);
    if (refusal.reason) {
        vela_gpu_memory_rollback();
        // A command that failed once may have hung the device for seconds.
        if (refusal.reason == VELA_GPU_COMMAND) vela_gpu_retire(index, refusal);
        return refusal;
    }
    vela_gpu_memory_commit();
    vela_gpu_dispatched(index, grid.width * grid.height, done, vela_gpu_clock() - began, &use);
    return refusal;
}

static struct vela_gpu_refusal offer(uint64_t index, const uint64_t *args, MTLSize grid) {
#ifdef VELA_GPU_TEST
    // For thresholds.py, which has no other way to learn an estimate.
    if (getenv("VELA_GPU_WORK"))
        fprintf(stderr, "vela-gpu: offer place=%s work=%llu\n", vela_gpu_kernels[index].place, args[0]);
#endif
    struct vela_gpu_refusal refusal = { .reason = VELA_GPU_ACCEPTED };
    bool eager = vela_gpu_mode != VELA_GPU_AUTO, begin = vela_gpu_kernels[index].flags & VELA_GPU_BEGIN;
    if (vela_gpu_mode == VELA_GPU_OFF) refusal.reason = VELA_GPU_SWITCHED_OFF;
    else if (vela_gpu_forked) refusal.reason = VELA_GPU_FORKED;
    else if (grid.width > UINT32_MAX || grid.height > UINT32_MAX) refusal.reason = VELA_GPU_EXTENT;
    else if (!eager && begin && !vela_gpu_worth_batch(args[0], grid.width)) refusal.reason = VELA_GPU_COST;
    else if (!eager && !begin && (refusal.detail = not_worth(index, args[0], grid))) refusal.reason = VELA_GPU_COST;
    else if (!eager && paused(index, &refusal.code)) refusal.reason = VELA_GPU_BACKOFF;
    if (refusal.reason) return refusal;
    @autoreleasepool {
        id<MTLComputePipelineState> pipeline =
            vela_gpu_pipeline(index, eager ? UINT64_MAX : patience(vela_gpu_cpu_work(index, args[0], grid)), &refusal);
        if (refusal.reason) return refusal;
        dispatched = true;
        // A batch has no pipeline of its own but waits for all others.
        return begin ? vela_gpu_batch_begin(index, args, grid.width) : execute(index, args, grid, pipeline);
    }
}

static uint64_t answer(uint64_t index, struct vela_gpu_refusal refusal) {
    // A batch that breaks over its cost has also run for nothing.
    bool wasted = refusal.reason == VELA_GPU_FAULTED ||
        (refusal.reason == VELA_GPU_COST && vela_gpu_kernels[index].flags & VELA_GPU_BEGIN && refusal.detail);
    if (!refusal.reason || wasted) learn(index, wasted);
    if (!refusal.reason) return 1;
    vela_gpu_refuse(index, refusal);
    return 0;
}

uint64_t vela_gpu_run(uint64_t index, const uint64_t *args) {
    if (index >= vela_gpu_kernel_count) vela_gpu_stop("unknown kernel");
    if (vela_gpu_kernels[index].flags & VELA_GPU_END) {
        if (!vela_gpu_batch_open()) return 0;
        struct vela_gpu_refusal refusal = vela_gpu_batch_end(args[-4] == 1, &index);
        return answer(index, refusal);
    }
    // Neighbouring threads of a group run along x, like an inner loop.
    MTLSize grid = MTLSizeMake(extent(args[-2], args[-4]), 1, 1);
    if (vela_gpu_kernels[index].dims == 2)
        grid = MTLSizeMake(extent(args[-6], args[-8]), grid.width, 1);
    if (vela_gpu_batch_open()) return vela_gpu_batch_record(index, args, grid);
    // An empty loop has nothing to run anywhere. It is neither a dispatch nor
    // a fallback, and the caller's own loop ends at once.
    if (!grid.width || !grid.height) return 0;
    uint64_t version = vela_gpu_version(index, args, grid);
    struct vela_gpu_refusal refusal = offer(version, args, grid);
    if (version != index && (refusal.reason == VELA_GPU_PIPELINE || refusal.reason == VELA_GPU_COMPILING))
        refusal = offer(index, args, grid);
    else index = version;
    // The end of a batch decides whether its device run counts as a success.
    if (!refusal.reason && vela_gpu_kernels[index].flags & VELA_GPU_BEGIN) return 1;
    return answer(index, refusal);
}

void vela_gpu_unmap(uint64_t address, uint64_t size) {
    if (dispatched && !vela_gpu_forked) vela_gpu_memory_unmap(address, size);
}
