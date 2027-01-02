// Turns one call from the program into Metal commands.
#import "bridge.h"
#include <stdlib.h>

size_t vela_gpu_gather(uint64_t index, const uint64_t *args, uint64_t *words,
                       struct vela_gpu_array *arrays, size_t limit) {
    const struct vela_gpu_kernel *kernel = &vela_gpu_kernels[index];
    size_t found = 0;
    for (uint64_t i = 0; i < kernel->count; i++, args -= 2) {
        uint64_t word = *args, view = UINT64_C(1) << 63;
        if (kernel->roles[i] & VELA_GPU_ACCESS) {
            const uint64_t *base = (const uint64_t *)(word & ~view);
            uint64_t address = word & view ? *base : word;
            word = base[-1]; // the shader sees the element count
            if (found < limit) arrays[found] = (struct vela_gpu_array){ address, word, kernel->roles[i] };
            found++;
        }
        if (words) words[i] = word;
    }
    return found;
}

bool vela_gpu_prepare_call(uint64_t index, const uint64_t *args, struct vela_gpu_call *call) {
    uint64_t count = vela_gpu_kernels[index].count;
    if (count >= VELA_GPU_WORDS) return false;
#ifdef VELA_GPU_TEST
    memset(call->words, 0xff, sizeof call->words); // so that a forgotten word shows
#endif
    call->count = vela_gpu_gather(index, args, call->words, call->arrays, VELA_GPU_ARRAYS);
    call->words[count] = 0;
    return call->count <= VELA_GPU_ARRAYS;
}

// One buffer serves every call, because calls and batches never overlap.
static id<MTLBuffer> fault_buffer(void) {
    static id<MTLBuffer> buffer;
    if (!buffer)
        buffer = [vela_gpu_queue().device newBufferWithLength:16 options:MTLResourceStorageModeShared];
    return buffer;
}

volatile uint32_t *vela_gpu_fault_word(void) { return fault_buffer().contents; }

// Larger groups were no faster in transpose, blur and large products, and 2%
// faster in a product of 128 by 128. If the threads differ in their work, the
// last large group keeps one core busy while the others wait. A Mandelbrot of
// 512 by 512 took 1.4 times as long with 1,024 threads as with 256.
static NSUInteger largest_group(void) {
#ifdef VELA_GPU_TEST
    const char *wanted = getenv("VELA_GPU_GROUP"); // for thresholds.py
    if (wanted) return strtoul(wanted, NULL, 10);
#endif
    return 256;
}

static MTLSize group(id<MTLComputePipelineState> pipeline, uint64_t dims, MTLSize grid) {
    NSUInteger most = MIN(pipeline.maxTotalThreadsPerThreadgroup, largest_group());
    NSUInteger width = dims == 2 ? pipeline.threadExecutionWidth : most;
    return MTLSizeMake(MIN(width, grid.width), MIN(most / width, grid.height), 1);
}

id<MTLCommandBuffer> vela_gpu_open_commands(id<MTLComputeCommandEncoder> __strong *encoder) {
    // memory.m and this file keep every buffer alive until the wait is over.
    id<MTLCommandBuffer> commands = [vela_gpu_queue() commandBufferWithUnretainedReferences];
    if (!commands) return nil;
    vela_gpu_memory_encode(commands);
    *encoder = [commands computeCommandEncoder];
    if (*encoder && !vela_gpu_fails("encoder")) return commands;
    [*encoder endEncoding]; // Metal requires it before release
    *encoder = nil;
    return nil;
}

void vela_gpu_encode(id<MTLComputeCommandEncoder> encoder, uint64_t index, MTLSize grid,
                     id<MTLComputePipelineState> pipeline, const struct vela_gpu_call *call) {
    const struct vela_gpu_kernel *kernel = &vela_gpu_kernels[index];
    [encoder setComputePipelineState:pipeline];
    [encoder setBytes:call->words length:(kernel->count + 1) * sizeof *call->words atIndex:0];
    [encoder setBuffer:fault_buffer() offset:0 atIndex:1];
    for (size_t i = 0; i < call->count; i++)
        [encoder setBuffer:call->slots[i].buffer offset:call->slots[i].offset atIndex:2 + i];
    [encoder dispatchThreads:grid threadsPerThreadgroup:group(pipeline, kernel->dims, grid)];
}

struct vela_gpu_refusal vela_gpu_command_failure(id<MTLCommandBuffer> commands) {
    NSError *error = commands.error;
    const char *detail = error ? strdup(error.localizedDescription.UTF8String) : NULL;
    return (struct vela_gpu_refusal){ VELA_GPU_COMMAND, (uint64_t)error.code, detail };
}
