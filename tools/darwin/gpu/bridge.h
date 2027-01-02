// Shared by bridge.m, batch.m, stream.m, encode.m, device.m and trace.m. The program sees only vela_gpu.h.
#ifndef VELA_GPU_BRIDGE_H
#define VELA_GPU_BRIDGE_H
#import <Metal/Metal.h>
#include <stdbool.h>
#import "memory.h"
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
    VELA_GPU_ABANDONED,    // the program gave up a batch, as after a failed check
};

struct vela_gpu_refusal {
    enum vela_gpu_reason reason;
    uint64_t code;    // fault code or Metal error code
    const char *detail; // Metal's own message or NULL, never freed
};

// What the device completed for one loop or batch.
struct vela_gpu_progress {
    uint64_t gpu_ns; // between the device timestamps of the command buffers
    uint64_t loops, pieces;
};

// trace.m
extern enum vela_gpu_mode vela_gpu_mode;
extern bool vela_gpu_forked;
uint64_t vela_gpu_clock(void);
void vela_gpu_dispatched(uint64_t index, uint64_t n, struct vela_gpu_progress done,
                         uint64_t wall_ns, const struct vela_gpu_use *use);
void vela_gpu_batched(uint64_t index, uint64_t steps, struct vela_gpu_progress done,
                      uint64_t wall_ns, const struct vela_gpu_use *use);
// Count and trace a loop that stays on the CPU. Does not return when
// VELA_GPU=require forbids that. After a batch the original loops are offered
// one by one, and each of them decides for itself.
void vela_gpu_refuse(uint64_t index, struct vela_gpu_refusal refusal);
_Noreturn void vela_gpu_stop(const char *message);

// A build with -DVELA_GPU_TEST can be told to fail with VELA_GPU_FAIL=POINT or
// POINT:N, where N is the occurrence that fails and 0 means every one. The point
// "slow" only makes setup take 200 ms longer. VELA_GPU_TABLES is in encode.m.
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
// ready yet, but only until setup has taken as long as the caller's patience.
id<MTLComputePipelineState> vela_gpu_pipeline(uint64_t index, uint64_t patience_ns,
                                              struct vela_gpu_refusal *refusal);
// Never offer this kernel to the device again.
void vela_gpu_retire(uint64_t index, struct vela_gpu_refusal refusal);
id<MTLCommandQueue> vela_gpu_queue(void);
// The device name without spaces, or "none", and how long setup took.
uint64_t vela_gpu_setup(char *name, size_t size);

// encode.m
enum { VELA_GPU_WORDS = 512 }; // Metal takes at most 4 KiB of inline constants
struct vela_gpu_call {
    uint64_t words[VELA_GPU_WORDS]; // the arguments and then a zero, see vela_gpu.h
    struct vela_gpu_array arrays[VELA_GPU_ARRAYS];
    struct vela_gpu_slot slots[VELA_GPU_ARRAYS];
    size_t count; // of arrays
    uint64_t share; // iterations of each thread, 1 except in a version with tables
};
// Read the arguments of a call, with views resolved to their elements. words
// may be NULL. Returns the number of arrays and stores at most limit of them.
size_t vela_gpu_gather(uint64_t index, const uint64_t *args, uint64_t *words,
                       struct vela_gpu_array *arrays, size_t limit);
// The version of a kernel that suits these arguments, which may be itself.
uint64_t vela_gpu_version(uint64_t index, const uint64_t *args, MTLSize grid);
// The threads for a grid of iterations. This also tells the shader their share.
MTLSize vela_gpu_threads(uint64_t index, uint64_t work, MTLSize grid, struct vela_gpu_call *call);
// The same for one kernel, without its slots. False if Metal cannot bind them.
bool vela_gpu_prepare_call(uint64_t index, const uint64_t *args, struct vela_gpu_call *call);
// A command buffer that first saves what has to be saved, and its encoder.
id<MTLCommandBuffer> vela_gpu_open_commands(id<MTLComputeCommandEncoder> __strong *encoder);
void vela_gpu_encode(id<MTLComputeCommandEncoder> encoder, uint64_t index, MTLSize grid,
                     id<MTLComputePipelineState> pipeline, const struct vela_gpu_call *call);
// A shader sets this word when it must not decide the result. NULL without memory.
volatile uint32_t *vela_gpu_fault_word(void);
struct vela_gpu_refusal vela_gpu_command_failure(id<MTLCommandBuffer> commands);

// stream.m
// The least device time of a loop, however many threads share it, because
// each thread has to finish its own iteration. In nanoseconds.
double vela_gpu_thread_ns(uint64_t work, MTLSize grid);
// The same if the loop consists of the slowest operations and its threads
// start over where they may. Each thread of the grid runs share iterations.
double vela_gpu_hold_ns(uint64_t index, uint64_t work, MTLSize grid, uint64_t share);
// Open a stream, add loops to it, then close it and learn whether the device
// completed all of them. The caller binds the arrays before and publishes or
// restores them after.
void vela_gpu_stream_open(void);
bool vela_gpu_stream_add(uint64_t index, uint64_t work, MTLSize grid,
                         id<MTLComputePipelineState> pipeline, struct vela_gpu_call *call);
void vela_gpu_stream_break(struct vela_gpu_refusal refusal);
struct vela_gpu_refusal vela_gpu_stream_close(struct vela_gpu_progress *done);

// bridge.m
// A cautious guess at the time of the same work on the CPU.
double vela_gpu_cpu_ns(double work);
// The operations that the CPU really does for a loop with this estimate.
double vela_gpu_cpu_work(uint64_t index, uint64_t work, MTLSize grid);
bool vela_gpu_worth_batch(double work, uint64_t steps);
// Would one iteration hold up the screen for longer than the loop is worth?
bool vela_gpu_holds_too_long(uint64_t index, uint64_t work, MTLSize grid);

// batch.m
bool vela_gpu_batch_open(void);
struct vela_gpu_refusal vela_gpu_batch_begin(uint64_t index, const uint64_t *args, uint64_t steps);
// Returns 1 if the loop is recorded or empty, 0 once the batch is broken.
uint64_t vela_gpu_batch_record(uint64_t index, const uint64_t *args, MTLSize grid);
// Publish or undo the batch. index receives its BEGIN record.
struct vela_gpu_refusal vela_gpu_batch_end(bool verdict, uint64_t *index);
#endif
