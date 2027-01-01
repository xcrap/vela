// Runs one offered loop on the GPU, or declines it with every array intact.
#import "bridge.h"
#import "memory.h"

// Metal takes at most 4 KiB of inline constants.
enum { WORDS = 512 };

static bool dispatched; // memory.m may hold buffers from here on

// Is a loop with this many scalar operations worth a dispatch? A ready
// pipeline costs about 0.3 ms. A cold one costs over 100 ms, and the program
// only waits for it when the loop itself is expected to take longer.
// Provisional, to be tuned with measurements.
static bool worth(uint64_t work, bool ready) {
    return work >= (ready ? 4000000 : 1000000000) && work < UINT64_C(1) << 63;
}

// The number of iterations. Vela compares u64 and i64 ranges differently and
// the call does not say which one this is. A bound they would disagree about
// counts as too many, which leaves the loop to the CPU.
static uint64_t extent(uint64_t start, uint64_t end) {
    if ((start | end) >> 63) return UINT64_MAX;
    return end > start ? end - start : 0;
}

// Copy the arguments for the shader and resolve views to their elements.
static size_t gather(const struct vela_gpu_kernel *kernel, const uint64_t *args,
                     uint64_t *words, struct vela_gpu_array *arrays) {
    size_t found = 0;
    for (uint64_t i = 0; i < kernel->count; i++, args -= 2) {
        uint8_t role = kernel->roles[i];
        words[i] = *args;
        if (!(role & VELA_GPU_ACCESS)) continue;
        uint64_t view = UINT64_C(1) << 63;
        const uint64_t *base = (const uint64_t *)(*args & ~view);
        uint64_t address = *args & view ? *base : *args;
        words[i] = base[-1];
        if (found < VELA_GPU_ARRAYS) arrays[found] = (struct vela_gpu_array){ address, base[-1], role };
        found++;
    }
    return found;
}

// A word the shader sets when it must not decide the result. One buffer
// serves every call because calls never overlap.
static id<MTLBuffer> fault_buffer(void) {
    static id<MTLBuffer> buffer;
    if (!buffer)
        buffer = [vela_gpu_queue().device newBufferWithLength:16 options:MTLResourceStorageModeShared];
    return buffer;
}

static MTLSize group(id<MTLComputePipelineState> pipeline, uint64_t dims, MTLSize grid) {
    NSUInteger most = pipeline.maxTotalThreadsPerThreadgroup;
    NSUInteger width = dims == 2 ? pipeline.threadExecutionWidth : most;
    return MTLSizeMake(MIN(width, grid.width), MIN(most / width, grid.height), 1);
}

static id<MTLCommandBuffer> encode(const struct vela_gpu_kernel *kernel, const uint64_t *words,
                                   const struct vela_gpu_slot *slots, size_t count,
                                   id<MTLComputePipelineState> pipeline, MTLSize grid) {
    // memory.m and this file keep every buffer alive until the wait is over.
    id<MTLCommandBuffer> commands = [vela_gpu_queue() commandBufferWithUnretainedReferences];
    if (!commands) return nil;
    vela_gpu_memory_encode(commands);
    id<MTLComputeCommandEncoder> encoder = [commands computeCommandEncoder];
    if (!encoder || vela_gpu_fails("encoder")) {
        [encoder endEncoding]; // Metal requires it before release
        return nil;
    }
    [encoder setComputePipelineState:pipeline];
    [encoder setBytes:words length:kernel->count * sizeof *words atIndex:0];
    [encoder setBuffer:fault_buffer() offset:0 atIndex:1];
    for (size_t i = 0; i < count; i++)
        [encoder setBuffer:slots[i].buffer offset:slots[i].offset atIndex:2 + i];
    [encoder dispatchThreads:grid threadsPerThreadgroup:group(pipeline, kernel->dims, grid)];
    [encoder endEncoding];
    return commands;
}

static struct vela_gpu_refusal execute(uint64_t index, const uint64_t *args, MTLSize grid,
                                       id<MTLComputePipelineState> pipeline) {
    const struct vela_gpu_kernel *kernel = &vela_gpu_kernels[index];
    uint64_t began = vela_gpu_clock(), words[WORDS];
    struct vela_gpu_array arrays[VELA_GPU_ARRAYS];
    struct vela_gpu_slot slots[VELA_GPU_ARRAYS];
    struct vela_gpu_use use = { 0 };
    if (kernel->count > WORDS) return (struct vela_gpu_refusal){ .reason = VELA_GPU_ARGUMENTS };
    size_t count = gather(kernel, args, words, arrays);
    if (count > VELA_GPU_ARRAYS) return (struct vela_gpu_refusal){ .reason = VELA_GPU_ARGUMENTS };
    dispatched = true;
    if (!fault_buffer() || vela_gpu_fails("buffer") || !vela_gpu_memory_bind(arrays, count, slots, &use))
        return (struct vela_gpu_refusal){ .reason = VELA_GPU_MEMORY };

    volatile uint32_t *fault = fault_buffer().contents;
    *fault = 0;
    id<MTLCommandBuffer> commands = encode(kernel, words, slots, count, pipeline, grid);
    [commands commit];
    [commands waitUntilCompleted];
    bool completed = commands.status == MTLCommandBufferStatusCompleted && !vela_gpu_fails("command");
    if (vela_gpu_fails("fault")) *fault = VELA_GPU_FAULT_FLOAT;
    if (completed && !*fault) {
        vela_gpu_memory_commit();
        struct vela_gpu_times times = {
            .gpu_ns = (uint64_t)((commands.GPUEndTime - commands.GPUStartTime) * 1e9),
            .wall_ns = vela_gpu_clock() - began,
        };
        vela_gpu_dispatched(index, grid.width * grid.height, times, &use);
        return (struct vela_gpu_refusal){ .reason = VELA_GPU_ACCEPTED };
    }
    if (!vela_gpu_memory_rollback(commands))
        vela_gpu_stop("the device failed and the arrays could not be restored");
    if (completed)
        return (struct vela_gpu_refusal){ .reason = VELA_GPU_FAULTED, .code = *fault };
    // A command that failed once may have hung the device for seconds.
    NSError *error = commands.error;
    struct vela_gpu_refusal refusal = { VELA_GPU_COMMAND, (uint64_t)error.code, error.localizedDescription };
    vela_gpu_retire(index, refusal);
    return refusal;
}

static struct vela_gpu_refusal offer(uint64_t index, const uint64_t *args, MTLSize grid) {
    struct vela_gpu_refusal refusal = { .reason = VELA_GPU_ACCEPTED };
    bool eager = vela_gpu_mode != VELA_GPU_AUTO;
    if (vela_gpu_mode == VELA_GPU_OFF) refusal.reason = VELA_GPU_SWITCHED_OFF;
    else if (vela_gpu_forked) refusal.reason = VELA_GPU_FORKED;
    else if (grid.width > UINT32_MAX || grid.height > UINT32_MAX) refusal.reason = VELA_GPU_EXTENT;
    else if (!eager && !worth(args[0], true)) refusal.reason = VELA_GPU_COST;
    if (refusal.reason) return refusal;
    @autoreleasepool {
        id<MTLComputePipelineState> pipeline =
            vela_gpu_pipeline(index, eager || worth(args[0], false), &refusal);
        return pipeline ? execute(index, args, grid, pipeline) : refusal;
    }
}

uint64_t vela_gpu_run(uint64_t index, const uint64_t *args) {
    if (index >= vela_gpu_kernel_count) vela_gpu_stop("unknown kernel");
    // Neighbouring threads of a group run along x, like an inner loop.
    MTLSize grid = MTLSizeMake(extent(args[-2], args[-4]), 1, 1);
    if (vela_gpu_kernels[index].dims == 2)
        grid = MTLSizeMake(extent(args[-6], args[-8]), grid.width, 1);
    // An empty loop has nothing to run anywhere. It is neither a dispatch nor
    // a fallback, and the caller's own loop ends at once.
    if (!grid.width || !grid.height) return 0;
    struct vela_gpu_refusal refusal = offer(index, args, grid);
    if (!refusal.reason) return 1;
    vela_gpu_refuse(index, refusal);
    return 0;
}

void vela_gpu_unmap(uint64_t address, uint64_t size) {
    if (dispatched && !vela_gpu_forked) vela_gpu_memory_unmap(address, size);
}
