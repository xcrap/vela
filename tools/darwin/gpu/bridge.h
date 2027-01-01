// Shared by bridge.m, device.m and trace.m. The program sees only vela_gpu.h.
#ifndef VELA_GPU_BRIDGE_H
#define VELA_GPU_BRIDGE_H
#import <Metal/Metal.h>
#include <stdbool.h>
#include "vela_gpu.h"

// VELA_GPU. The value is read once, before main.
enum vela_gpu_mode { VELA_GPU_AUTO, VELA_GPU_OFF, VELA_GPU_FORCE, VELA_GPU_REQUIRE };

// Why an offered loop stays on the CPU. trace.m has the printed names.
enum vela_gpu_reason {
    VELA_GPU_ACCEPTED,
    VELA_GPU_SWITCHED_OFF, // VELA_GPU=off
    VELA_GPU_FORKED,       // Metal objects do not survive a fork
    VELA_GPU_COST,         // too little work to pay for a dispatch
    VELA_GPU_COMPILING,    // the shader is still being prepared
    VELA_GPU_DEVICE,       // no suitable device or command queue
    VELA_GPU_LIBRARY,      // the Metal source was rejected
    VELA_GPU_PIPELINE,     // one kernel was rejected
    VELA_GPU_EXTENT,       // more iterations than a grid can number
    VELA_GPU_ARGUMENTS,    // more arguments than Metal can bind
    VELA_GPU_MEMORY,       // an array could not be shared with the device
    VELA_GPU_COMMAND,      // the command buffer failed
    VELA_GPU_FAULTED,      // the shader met a case only the CPU may decide
    VELA_GPU_BACKOFF,      // it did so before, code says how many loops to skip
};

struct vela_gpu_refusal {
    enum vela_gpu_reason reason;
    uint64_t code;    // fault code or Metal error code
    const char *detail; // Metal's own message or NULL, never freed
};

struct vela_gpu_times {
    uint64_t gpu_ns; // between the command buffer's device timestamps
    uint64_t wall_ns;
};

// trace.m
extern enum vela_gpu_mode vela_gpu_mode;
extern bool vela_gpu_forked;
struct vela_gpu_use;
uint64_t vela_gpu_clock(void);
void vela_gpu_dispatched(uint64_t index, uint64_t n, struct vela_gpu_times times,
                         const struct vela_gpu_use *use);
// Count and trace a loop that stays on the CPU. Does not return when
// VELA_GPU=require forbids that.
void vela_gpu_refuse(uint64_t index, struct vela_gpu_refusal refusal);
_Noreturn void vela_gpu_stop(const char *message);

// A build with -DVELA_GPU_TEST can be told to fail with VELA_GPU_FAIL=POINT or
// POINT:N, where N is the occurrence that fails and 0 means every one.
#ifdef VELA_GPU_TEST
bool vela_gpu_fails(const char *point);
#else
static inline bool vela_gpu_fails(const char *point) { (void)point; return false; }
#endif

// device.m
// Create the device and compile every kernel on other threads. Returns at
// once, and only the first call does anything.
void vela_gpu_begin_setup(void);
// Wait until no other thread is setting up. Fine when none ever did.
void vela_gpu_finish_setup(void);
// The compiled kernel, or nil with the reason. Waits for a kernel that is not
// ready yet, but no longer than the patience of the caller.
id<MTLComputePipelineState> vela_gpu_pipeline(uint64_t index, uint64_t patience_ns,
                                              struct vela_gpu_refusal *refusal);
// Never offer this kernel to the device again.
void vela_gpu_retire(uint64_t index, struct vela_gpu_refusal refusal);
id<MTLCommandQueue> vela_gpu_queue(void);
// The device name without spaces, or "none", and how long setup took.
uint64_t vela_gpu_setup(char *name, size_t size);
#endif
