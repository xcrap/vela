// Vela arrays as Metal buffers. Only bridge.m uses this. One call is
// prepared at a time, because a Vela process dispatches from one thread.
//
//     if (!vela_gpu_memory_bind(...)) return 0;      // nothing has changed
//     vela_gpu_memory_encode(commands);              // before the kernel
//     ... encode the kernel with the slots, commit, wait ...
//     done = completed && !fault;
//     if (done) vela_gpu_memory_commit();
//     else if (!vela_gpu_memory_rollback(commands)) stop the process
#ifndef VELA_GPU_MEMORY_H
#define VELA_GPU_MEMORY_H
#import <Metal/Metal.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// Metal has 31 buffer slots and the calling convention takes two of them.
enum { VELA_GPU_ARRAYS = 29 };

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

// For the trace line. Snapshots count as copied bytes.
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

// Encode the snapshots this call needs. Call between encoders, before the
// kernel's own encoder. It may encode nothing.
void vela_gpu_memory_encode(id<MTLCommandBuffer> commands);

// The kernel completed without a fault. Publish its results.
void vela_gpu_memory_commit(void);

// The kernel faulted, failed or was never committed (pass nil). Put back
// what the original loop must see. False means the device failed in a way
// that leaves the contents unknown, so the process must not continue.
bool vela_gpu_memory_rollback(id<MTLCommandBuffer> commands);

// Forget every buffer that touches this range. Call before munmap.
void vela_gpu_memory_unmap(uint64_t address, uint64_t size);

// Release every buffer and the device. Memory may be opened again.
void vela_gpu_memory_close(void);
#endif
