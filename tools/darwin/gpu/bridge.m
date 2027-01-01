// Runs one offered loop on the GPU, or declines it with every array intact.
#import "bridge.h"
#include <stdlib.h>
#include <string.h>

static bool dispatched; // memory.m may hold buffers from here on

// Is a loop with this many scalar operations worth a dispatch of about
// 0.3 ms? Provisional, to be tuned with measurements.
static bool worth(uint64_t work) { return work >= 4000000 && work < UINT64_C(1) << 63; }

// A step of a batch has no wait, but the device still needs some microseconds
// for each dispatch. Provisional as well.
static bool worth_batch(uint64_t work, uint64_t steps) { return worth(work) && work / steps >= 65536; }

// How long a loop may wait for its kernel, in nanoseconds. One operation took
// the CPU between 0.1 and 3 ns in the examples. Waiting for a fraction of the
// expected time limits the loss when the kernel is still not ready then.
static uint64_t patience(uint64_t work) { return work / 4; }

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
    volatile uint32_t *fault = vela_gpu_fault_word();
    if (!fault || vela_gpu_fails("buffer") || !vela_gpu_memory_bind(call.arrays, call.count, call.slots, &use))
        return (struct vela_gpu_refusal){ .reason = VELA_GPU_MEMORY };

    *fault = 0;
    id<MTLComputeCommandEncoder> encoder = nil;
    id<MTLCommandBuffer> commands = vela_gpu_open_commands(&encoder);
    vela_gpu_encode(encoder, index, grid, pipeline, &call);
    [encoder endEncoding];
    [commands commit];
    [commands waitUntilCompleted];
    bool completed = commands.status == MTLCommandBufferStatusCompleted && !vela_gpu_fails("command");
    if (vela_gpu_fails("fault")) *fault = VELA_GPU_FAULT_FLOAT;
    if (completed && !*fault) {
        vela_gpu_memory_commit();
        struct vela_gpu_times times = {
            .gpu_ns = vela_gpu_device_ns(commands),
            .wall_ns = vela_gpu_clock() - began,
        };
        vela_gpu_dispatched(index, grid.width * grid.height, times, &use);
        return (struct vela_gpu_refusal){ .reason = VELA_GPU_ACCEPTED };
    }
    vela_gpu_memory_rollback();
    if (completed)
        return (struct vela_gpu_refusal){ .reason = VELA_GPU_FAULTED, .code = *fault };
    // A command that failed once may have hung the device for seconds.
    struct vela_gpu_refusal refusal = vela_gpu_command_failure(commands);
    vela_gpu_retire(index, refusal);
    return refusal;
}

static struct vela_gpu_refusal offer(uint64_t index, const uint64_t *args, MTLSize grid) {
    struct vela_gpu_refusal refusal = { .reason = VELA_GPU_ACCEPTED };
    bool eager = vela_gpu_mode != VELA_GPU_AUTO, begin = vela_gpu_kernels[index].flags & VELA_GPU_BEGIN;
    if (vela_gpu_mode == VELA_GPU_OFF) refusal.reason = VELA_GPU_SWITCHED_OFF;
    else if (vela_gpu_forked) refusal.reason = VELA_GPU_FORKED;
    else if (grid.width > UINT32_MAX || grid.height > UINT32_MAX) refusal.reason = VELA_GPU_EXTENT;
    else if (!eager && !(begin ? worth_batch(args[0], grid.width) : worth(args[0]))) refusal.reason = VELA_GPU_COST;
    else if (!eager && paused(index, &refusal.code)) refusal.reason = VELA_GPU_BACKOFF;
    if (refusal.reason) return refusal;
    @autoreleasepool {
        id<MTLComputePipelineState> pipeline =
            vela_gpu_pipeline(index, eager ? UINT64_MAX : patience(args[0]), &refusal);
        if (refusal.reason) return refusal;
        dispatched = true;
        // A batch has no pipeline of its own but waits for all others.
        return begin ? vela_gpu_batch_begin(index, args, grid.width) : execute(index, args, grid, pipeline);
    }
}

static uint64_t answer(uint64_t index, struct vela_gpu_refusal refusal) {
    if (!refusal.reason || refusal.reason == VELA_GPU_FAULTED) learn(index, refusal.reason);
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
    struct vela_gpu_refusal refusal = offer(index, args, grid);
    // The end of a batch decides whether its device run counts as a success.
    if (!refusal.reason && vela_gpu_kernels[index].flags & VELA_GPU_BEGIN) return 1;
    return answer(index, refusal);
}

void vela_gpu_unmap(uint64_t address, uint64_t size) {
    if (dispatched && !vela_gpu_forked) vela_gpu_memory_unmap(address, size);
}
