// Vela arrays as Metal buffers. Only bridge.m uses this. One call or batch is
// open at a time, because a Vela process dispatches from one thread.
//
//     if (!vela_gpu_memory_bind(...)) return 0;      // nothing has changed
//     vela_gpu_memory_encode(commands);              // before the kernel
//     ... encode the kernel with the slots, commit, wait ...
//     if (completed && !fault) vela_gpu_memory_commit();
//     else vela_gpu_memory_rollback();
//
// A batch calls vela_gpu_memory_begin once instead of bind, then find for the
// arrays of each kernel, and encode for each command buffer. It commits or
// rolls back once, after all of its command buffers have ended.
#ifndef VELA_GPU_MEMORY_H
#define VELA_GPU_MEMORY_H
#import <Metal/Metal.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// Metal has 31 buffer slots and the calling convention takes two of them.
// A batch may use more arrays in all than one of its kernels.
enum { VELA_GPU_ARRAYS = 29, VELA_GPU_BATCH_ARRAYS = 64 };

// A resolved array argument. The caller has already followed a view to its
// first element. The role byte is the one from vela_gpu.h.
struct vela_gpu_array {
    uint64_t address;
    uint64_t count; // elements
    uint8_t role;
};

// Valid until commit or rollback. The memory module owns the buffer.
struct vela_gpu_slot {
    __unsafe_unretained id<MTLBuffer> buffer;
    NSUInteger offset;
};

// For the trace line. An array with a copy or a snapshot counts once.
struct vela_gpu_use {
    uint32_t zero_copy;
    uint64_t copied_bytes;
};

// Call once, before the first bind.
void vela_gpu_memory_open(id<MTLDevice> device);

// Give every array a slot, in order. Return false if the call must stay on
// the CPU: a buffer or snapshot could not be allocated, or a written array
// overlaps another argument, which the planner assumed it does not.
bool vela_gpu_memory_bind(const struct vela_gpu_array *arrays, size_t count,
                          struct vela_gpu_slot *slots, struct vela_gpu_use *use);

// The same for all arrays of a batch, each with the union of its roles.
bool vela_gpu_memory_begin(const struct vela_gpu_array *arrays, size_t count, struct vela_gpu_use *use);

// Give each array of one kernel in the batch its slot. Return false if an
// array is not part of one from begin with at least the same access.
bool vela_gpu_memory_find(const struct vela_gpu_array *arrays, size_t count, struct vela_gpu_slot *slots);

// Save the arrays that the kernels may change. Call before the first kernel's
// encoder in every command buffer. For large arrays this starts another
// command buffer on the same queue and makes the given one wait until the
// result is proven, so a call or batch must end with commit or rollback.
void vela_gpu_memory_encode(id<MTLCommandBuffer> commands);

// Every kernel completed without a fault. Publish the results.
void vela_gpu_memory_commit(void);

// A kernel faulted, failed or was never committed, or the program gave up a
// batch. Put back what the original loop must see. This always succeeds. Every
// committed command buffer must have ended.
void vela_gpu_memory_rollback(void);

// Forget every buffer that touches this range. Call before munmap.
void vela_gpu_memory_unmap(uint64_t address, uint64_t size);
#endif
