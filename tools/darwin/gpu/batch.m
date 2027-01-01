// Records the loops of a step loop and runs them without a wait after each.
// The device starts on the first ones while the program records the rest.
// Nothing is published before the end, so any failure only costs time.
#import "bridge.h"

// A command buffer ends after this many loops or this much estimated work.
// The first ones are short, to give the device something to do at once. The
// work limit keeps each far below the seconds after which macOS gives up.
enum { FIRST = 4, LONGEST = 128, IN_FLIGHT = 4 };
static const uint64_t MOST_WORK = UINT64_C(1) << 29;

static struct {
    bool open;
    uint64_t index;    // of the BEGIN record
    uint64_t steps, dispatches, began, gpu_ns;
    uint64_t work;     // in the current command buffer
    uint32_t recorded; // loops in the current command buffer
    uint32_t limit;    // how many it may hold
    uint32_t oldest, flying;
    struct vela_gpu_use use;
    struct vela_gpu_refusal broken;
} batch;
static id<MTLCommandBuffer> current, submitted[IN_FLIGHT];
static id<MTLComputeCommandEncoder> encoder;

bool vela_gpu_batch_open(void) { return batch.open; }

static uint64_t abandon(struct vela_gpu_refusal refusal) {
    if (!batch.broken.reason) batch.broken = refusal;
    return 0;
}

static void check_fault(void) {
    uint32_t code = *vela_gpu_fault_word();
    if (code) abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_FAULTED, .code = code });
}

static void finish_oldest(void) {
    id<MTLCommandBuffer> commands = submitted[batch.oldest];
    submitted[batch.oldest] = nil;
    batch.oldest = (batch.oldest + 1) % IN_FLIGHT;
    batch.flying--;
    [commands waitUntilCompleted];
    batch.gpu_ns += vela_gpu_device_ns(commands);
    if (commands.status != MTLCommandBufferStatusCompleted || vela_gpu_fails("command"))
        abandon(vela_gpu_command_failure(commands));
    check_fault();
}

static void submit(void) {
    if (batch.flying == IN_FLIGHT) finish_oldest();
    [encoder endEncoding];
    [current commit];
    submitted[(batch.oldest + batch.flying++) % IN_FLIGHT] = current;
    encoder = nil;
    current = nil;
    batch.work = batch.recorded = 0;
    batch.limit = MIN(batch.limit * 2, LONGEST);
}

struct vela_gpu_refusal vela_gpu_batch_begin(uint64_t index, const uint64_t *args, uint64_t steps) {
    struct vela_gpu_array arrays[VELA_GPU_BATCH_ARRAYS];
    uint64_t began = vela_gpu_clock();
    size_t count = vela_gpu_gather(index, args, NULL, arrays, VELA_GPU_BATCH_ARRAYS);
    if (count > VELA_GPU_BATCH_ARRAYS) return (struct vela_gpu_refusal){ .reason = VELA_GPU_ARGUMENTS };
    struct vela_gpu_use use = { 0 };
    if (!vela_gpu_fault_word() || vela_gpu_fails("buffer") || !vela_gpu_memory_begin(arrays, count, &use))
        return (struct vela_gpu_refusal){ .reason = VELA_GPU_MEMORY };
    *vela_gpu_fault_word() = 0;
    memset(&batch, 0, offsetof(typeof(batch), broken));
    batch.broken = (struct vela_gpu_refusal){ .reason = VELA_GPU_ACCEPTED };
    batch.open = true;
    batch.index = index;
    batch.steps = steps;
    batch.began = began;
    batch.limit = FIRST;
    batch.use = use;
    return batch.broken;
}

uint64_t vela_gpu_batch_record(uint64_t index, const uint64_t *args, MTLSize grid) {
    if (batch.broken.reason) return 0;
    // See vela_gpu.h. This comes before all else, so that the answer never
    // depends on whether the kernel is ready.
    if (!grid.width || !grid.height)
        return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_EXTENT, .detail = "empty range in a batch" });
    if (grid.width > UINT32_MAX || grid.height > UINT32_MAX)
        return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_EXTENT });
    struct vela_gpu_refusal refusal;
    id<MTLComputePipelineState> pipeline = vela_gpu_pipeline(index, UINT64_MAX, &refusal);
    if (!pipeline) return abandon(refusal);
    struct vela_gpu_call call;
    if (!vela_gpu_prepare_call(index, args, &call))
        return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_ARGUMENTS });
    if (!vela_gpu_memory_find(call.arrays, call.count, call.slots))
        return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_MEMORY });
    @autoreleasepool {
        if (!current) current = vela_gpu_open_commands(&encoder);
        if (!current) return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_COMMAND });
        // The encoder runs its dispatches in order, each after the writes of
        // the one before. So do tracked buffers from one command buffer to
        // the next.
        vela_gpu_encode(encoder, index, grid, pipeline, &call);
        batch.dispatches++;
        batch.work += MIN(args[0], MOST_WORK);
        if (++batch.recorded >= batch.limit || batch.work >= MOST_WORK) submit();
    }
    check_fault();
    return !batch.broken.reason;
}

struct vela_gpu_refusal vela_gpu_batch_end(bool verdict, uint64_t *index) {
    *index = batch.index;
    @autoreleasepool {
        if (current && verdict && !batch.broken.reason) submit();
        [encoder endEncoding];
        encoder = nil;
        current = nil;
        while (batch.flying) finish_oldest();
    }
    batch.open = false;
    if (vela_gpu_fails("fault"))
        abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_FAULTED, .code = VELA_GPU_FAULT_FLOAT });
    if (!verdict) abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_ABANDONED });
    if (batch.broken.reason) {
        vela_gpu_memory_rollback();
        if (batch.broken.reason == VELA_GPU_COMMAND) vela_gpu_retire(batch.index, batch.broken);
        return batch.broken;
    }
    vela_gpu_memory_commit();
    struct vela_gpu_times times = { batch.gpu_ns, vela_gpu_clock() - batch.began };
    vela_gpu_batched(batch.index, batch.steps, batch.dispatches, times, &batch.use);
    return batch.broken;
}
