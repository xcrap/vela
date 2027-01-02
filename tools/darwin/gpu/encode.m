// Turns one call from the program into Metal commands.
#import "bridge.h"
#include <stdlib.h>

size_t vela_gpu_gather(uint64_t index, const uint64_t *args, uint64_t *words,
                       struct vela_gpu_array *arrays, size_t limit) {
    const struct vela_gpu_kernel *kernel = &vela_gpu_kernels[index];
    size_t found = 0;
    for (uint64_t i = 0; i < kernel->count; i++, args -= 2) {
        uint64_t word = *args, view = UINT64_C(1) << 63;
        uint8_t role = kernel->roles[i] & ~VELA_GPU_SHARED;
        if (role) {
            const uint64_t *base = (const uint64_t *)(word & ~view);
            uint64_t address = word & view ? *base : word;
            word = base[-1]; // the shader sees the element count
            if (found < limit) arrays[found] = (struct vela_gpu_array){ address, word, role };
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
    call->share = 1;
    return call->count <= VELA_GPU_ARRAYS;
}

static bool has_tables(uint64_t index) { return vela_gpu_kernels[index].table == index && index; }

// The device has 32 KB for each thread group. Every group clears its table and
// adds it to the array, so a table has to be small beside the loop.
enum { TABLE_BYTES = 32768, FEWEST = 16384, FEWEST_PER_BYTE = 8 };

// What the table for argument i takes, or zero if no iterations share elements
// of it. Metal wants a multiple of 16 bytes and rejects none at all.
static uint64_t table_bytes(uint64_t index, const uint64_t *words, uint64_t i) {
    uint8_t role = vela_gpu_kernels[index].roles[i];
    if (!(role & VELA_GPU_SHARED)) return 0;
    if (words[i] > TABLE_BYTES) return TABLE_BYTES + 1;
    uint64_t bytes = words[i] << ((role & ~VELA_GPU_SHARED) >> VELA_GPU_SIZE_SHIFT);
    return MAX((bytes + 15) / 16 * 16, 16);
}

uint64_t vela_gpu_version(uint64_t index, const uint64_t *args, MTLSize grid) {
    const struct vela_gpu_kernel *kernel = &vela_gpu_kernels[index];
    if (!kernel->table || kernel->count + 1 >= VELA_GPU_WORDS) return index;
#ifdef VELA_GPU_TEST
    // Tests choose with VELA_GPU_TABLES=no, or with yes for loops that are too
    // short to gain anything.
    const char *wanted = getenv("VELA_GPU_TABLES");
    if (wanted && !strcmp(wanted, "no")) return index;
    bool any = wanted && !strcmp(wanted, "yes");
#else
    bool any = false;
#endif
    uint64_t words[VELA_GPU_WORDS], bytes = 0;
    vela_gpu_gather(index, args, words, NULL, 0);
    for (uint64_t i = 0; i < kernel->count; i++) bytes += table_bytes(index, words, i);
    bool few = (double)grid.width * grid.height < MAX(FEWEST, FEWEST_PER_BYTE * bytes);
    return bytes > TABLE_BYTES || (few && !any) ? index : kernel->table;
}

// More iterations for each thread make more updates for each table. But the
// threads should still fill the device and the rows of its groups, and none
// should run for long.
static const double MOST_SHARE = 16, DEVICE_THREADS = 4096, ROW_THREADS = 32, SHARE_NS = 1e6;

MTLSize vela_gpu_threads(uint64_t index, uint64_t work, MTLSize grid, struct vela_gpu_call *call) {
    if (!has_tables(index)) return grid;
    double share = MIN(MOST_SHARE, (double)grid.width * grid.height / DEVICE_THREADS);
    if (vela_gpu_kernels[index].dims == 2) share = MIN(share, grid.width / ROW_THREADS);
    share = MIN(share, SHARE_NS / MAX(vela_gpu_hold_ns(index, work, grid, 1), 1));
    call->share = MAX((uint64_t)share, 1);
    call->words[vela_gpu_kernels[index].count + 1] = call->share;
    grid.width = (grid.width + call->share - 1) / call->share;
    return grid;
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
    bool tables = has_tables(index);
    [encoder setBytes:call->words length:(kernel->count + 1 + tables) * sizeof *call->words atIndex:0];
    [encoder setBuffer:fault_buffer() offset:0 atIndex:1];
    for (size_t i = 0; i < call->count; i++)
        [encoder setBuffer:call->slots[i].buffer offset:call->slots[i].offset atIndex:2 + i];
    if (!tables) {
        [encoder dispatchThreads:grid threadsPerThreadgroup:group(pipeline, kernel->dims, grid)];
        return;
    }
    for (uint64_t i = 0, place = 0; i < kernel->count; i++) {
        NSUInteger bytes = table_bytes(index, call->words, i);
        if (bytes) [encoder setThreadgroupMemoryLength:bytes atIndex:place++];
    }
    // A group with few threads would take long to clear its tables.
    MTLSize whole = group(pipeline, kernel->dims, MTLSizeMake(UINT32_MAX, UINT32_MAX, 1));
    MTLSize groups = MTLSizeMake((grid.width + whole.width - 1) / whole.width, (grid.height + whole.height - 1) / whole.height, 1);
    [encoder dispatchThreadgroups:groups threadsPerThreadgroup:whole];
}

struct vela_gpu_refusal vela_gpu_command_failure(id<MTLCommandBuffer> commands) {
    NSError *error = commands.error;
    const char *detail = error ? strdup(error.localizedDescription.UTF8String) : NULL;
    return (struct vela_gpu_refusal){ VELA_GPU_COMMAND, (uint64_t)error.code, detail };
}
