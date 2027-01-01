// A stand-in for the Vela runtime and for bridge.m, for memory_test.m.
#import <Metal/Metal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include "bridge.h"
#include "buffers.h"
#include "memory.h"

#define CHECK(condition) do { if (!(condition)) { \
    fprintf(stderr, "%s:%d: %s\n", __FILE_NAME__, __LINE__, #condition); exit(1); } } while (0)

// Role bytes of the contract.
#define ROLE(access, shift) (VELA_GPU_##access | (shift) << VELA_GPU_SIZE_SHIFT)

// Let the nth request at one point fail, and count all of them. A new
// wrapper asks at "wrap", so its count shows whether the cache was used.
static struct point { const char *name; int seen, fail; } points[] = {
    { "wrap", 0, 0 }, { "copy", 0, 0 }, { "snapshot", 0, 0 }, { "save", 0, 0 },
};

static struct point *point(const char *name) {
    for (size_t i = 0; i < sizeof points / sizeof *points; i++)
        if (!strcmp(points[i].name, name)) return &points[i];
    CHECK(!"known failure point");
    return NULL;
}

bool vela_gpu_fails(const char *name) {
    struct point *p = point(name);
    p->seen++;
    return p->fail && --p->fail == 0;
}

// Like arena.s: a block header of 8 bytes, the element count, the payload.
// The array itself is aligned to 8 bytes only, as .Karena is.
enum { ARENA = 224 << 20, HEADER = 16, EXTENT = 64 << 10 };
static struct { uint64_t before; uint8_t bytes[ARENA]; } arena;
static size_t arena_used;

static inline void *arena_array(size_t count, unsigned shift) {
    size_t size = ((count << shift) + HEADER + 16) / 16 * 16;
    CHECK(arena_used + size <= ARENA);
    uint64_t *block = (uint64_t *)(arena.bytes + arena_used);
    arena_used += size;
    block[0] = size | 1;
    block[1] = count;
    return block + 2;
}

static size_t mapped_size(size_t bytes) { return (bytes + HEADER + EXTENT) / EXTENT * EXTENT; }

static void *mapped_at(void *where, size_t count, unsigned shift) {
    int flags = MAP_ANON | MAP_PRIVATE | (where ? MAP_FIXED : 0);
    uint64_t *block = mmap(where, mapped_size(count << shift), PROT_READ | PROT_WRITE, flags, -1, 0);
    CHECK(block != MAP_FAILED);
    block[0] = mapped_size(count << shift);
    block[1] = count;
    return block + 2;
}

static void *mapped(size_t count, unsigned shift) { return mapped_at(NULL, count, shift); }

static inline void unmap(void *array, size_t bytes, bool announce) {
    uint8_t *block = (uint8_t *)array - HEADER;
    if (announce) vela_gpu_memory_unmap((uint64_t)block, mapped_size(bytes));
    CHECK(!munmap(block, mapped_size(bytes)));
}

// Kernels with the calling convention of the planner. args[0] is the number
// of elements and args[1] the index that faults.
static NSString *const source = @"#include <metal_stdlib>\n"
    "using namespace metal;\n"
    "#define KERNELS(T) \\\n"
    "kernel void map_##T(constant ulong *args [[buffer(0)]], device atomic_uint *fault [[buffer(1)]], \\\n"
    "    device const T *a [[buffer(2)]], device T *b [[buffer(3)]], uint i [[thread_position_in_grid]]) { \\\n"
    "    if (i == args[1]) { atomic_store_explicit(fault, 1, memory_order_relaxed); return; } \\\n"
    "    b[i] = T(a[i] * 3 + 1); } \\\n"
    "kernel void update_##T(constant ulong *args [[buffer(0)]], device atomic_uint *fault [[buffer(1)]], \\\n"
    "    device T *a [[buffer(2)]], uint i [[thread_position_in_grid]]) { \\\n"
    "    if (i == args[1]) { atomic_store_explicit(fault, 1, memory_order_relaxed); return; } \\\n"
    "    a[i] = T(a[i] * 3 + 1); } \\\n"
    "kernel void add_##T(constant ulong *args [[buffer(0)]], device atomic_uint *fault [[buffer(1)]], \\\n"
    "    device const T *a [[buffer(2)]], device const T *b [[buffer(3)]], device T *c [[buffer(4)]], \\\n"
    "    device T *d [[buffer(5)]], uint i [[thread_position_in_grid]]) { \\\n"
    "    if (i == args[1]) { atomic_store_explicit(fault, 1, memory_order_relaxed); return; } \\\n"
    "    c[i] = T(a[i] + b[i]); d[i] = T(d[i] + a[i]); }\n"
    "KERNELS(uchar) KERNELS(uint) KERNELS(ulong)\n";

static __strong id<MTLDevice> device;
static __strong id<MTLCommandQueue> queue;
static __strong id<MTLLibrary> library;
static struct vela_gpu_use use; // of the last bind

static void setup(void) {
    device = MTLCopyAllDevices().firstObject;
    queue = [device newCommandQueue];
    NSError *error = nil;
    library = [device newLibraryWithSource:source options:nil error:&error];
    if (!library) fprintf(stderr, "%s\n", error.localizedDescription.UTF8String);
    CHECK(library && queue);
    vela_gpu_memory_open(device);
}

static id<MTLComputePipelineState> pipeline(const char *name, unsigned shift) {
    static NSMutableDictionary *ready;
    static const char *const types[] = { "uchar", "", "uint", "ulong" };
    if (!ready) ready = [NSMutableDictionary new];
    NSString *key = [NSString stringWithFormat:@"%s_%s", name, types[shift]];
    if (!ready[key])
        ready[key] = [device newComputePipelineStateWithFunction:[library newFunctionWithName:key] error:NULL];
    CHECK(ready[key]);
    return ready[key];
}

enum result { REFUSED, FAULTED, DONE };
enum { NEVER = -1 };

// The same steps as bridge.m.
static inline enum result run(const char *name, unsigned shift, size_t n, int64_t fault_at,
                       const struct vela_gpu_array *arrays, size_t count) {
    @autoreleasepool {
        struct vela_gpu_slot slots[VELA_GPU_ARRAYS];
        if (!vela_gpu_memory_bind(arrays, count, slots, &use)) return REFUSED;
        uint64_t words[2] = { n, (uint64_t)fault_at };
        id<MTLBuffer> fault = [device newBufferWithLength:16 options:MTLResourceStorageModeShared];
        id<MTLCommandBuffer> commands = [queue commandBufferWithUnretainedReferences];
        vela_gpu_memory_encode(commands);
        id<MTLComputeCommandEncoder> encoder = [commands computeCommandEncoder];
        [encoder setComputePipelineState:pipeline(name, shift)];
        [encoder setBytes:words length:sizeof words atIndex:0];
        [encoder setBuffer:fault offset:0 atIndex:1];
        for (size_t i = 0; i < count; i++)
            [encoder setBuffer:slots[i].buffer offset:slots[i].offset atIndex:2 + i];
        [encoder dispatchThreads:MTLSizeMake(n ? n : 1, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
        [encoder endEncoding];
        [commands commit];
        [commands waitUntilCompleted];
        CHECK(commands.status == MTLCommandBufferStatusCompleted);
        if (!*(uint32_t *)fault.contents) {
            vela_gpu_memory_commit();
            return DONE;
        }
        vela_gpu_memory_rollback();
        return FAULTED;
    }
}

static struct vela_gpu_array array(const void *address, size_t count, uint8_t role) {
    return (struct vela_gpu_array){ (uint64_t)address, count, role };
}

// Elements of any size, filled with a pattern that depends on a seed.
static inline uint64_t get(const void *array, unsigned shift, size_t i) {
    uint64_t value = 0;
    memcpy(&value, (const uint8_t *)array + (i << shift), (size_t)1 << shift);
    return value;
}

static uint64_t narrow(unsigned shift, uint64_t value) {
    return shift == 3 ? value : value & ((UINT64_C(1) << (8 << shift)) - 1);
}

static uint64_t pattern(unsigned shift, uint64_t seed, size_t i) {
    return narrow(shift, (i + seed) * UINT64_C(0x9e3779b97f4a7c15) >> 7);
}

static void fill(void *array, unsigned shift, size_t count, uint64_t seed) {
    for (size_t i = 0; i < count; i++) {
        uint64_t value = pattern(shift, seed, i);
        memcpy((uint8_t *)array + (i << shift), &value, (size_t)1 << shift);
    }
}
