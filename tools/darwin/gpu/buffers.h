// Where memory.m gets its Metal buffers. Nothing else uses this.
#ifndef VELA_GPU_BUFFERS_H
#define VELA_GPU_BUFFERS_H
#import <Metal/Metal.h>
#include <stddef.h>
#include <stdint.h>

void vela_gpu_buffers_open(id<MTLDevice> device);

// Surround one call. Buffers handed out between the two stay valid until the
// end, even when memory is short.
void vela_gpu_buffers_begin(void);
void vela_gpu_buffers_end(void);

// Return a buffer that aliases the pages around [address, address + bytes)
// and set the offset of the address in it. It is cached for later calls.
// Return nil if these pages cannot be shared with the device.
id<MTLBuffer> vela_gpu_wrap(uint64_t address, size_t bytes, NSUInteger *offset);

// Drop every cached buffer that aliases part of this range.
void vela_gpu_unwrap(uint64_t address, uint64_t size);

// Return the one private buffer of this call with room for so many bytes,
// or nil. Its contents are undefined. Every later call reuses it.
id<MTLBuffer> vela_gpu_side(size_t bytes);
#endif
