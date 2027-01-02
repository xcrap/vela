// Records the loops of a step loop and runs them without a wait after each.
// The device starts on the first ones while the program records the rest.
// Nothing is published before the end, so any failure only costs time.
#import "bridge.h"

static struct {
    bool open;
    uint64_t index, steps, began;
    double cpu_ns; // of the whole step loop, estimated
    struct vela_gpu_use use;
} batch;

bool vela_gpu_batch_open(void) { return batch.open; }

struct vela_gpu_refusal vela_gpu_batch_begin(uint64_t index, const uint64_t *args, uint64_t steps) {
    struct vela_gpu_array arrays[VELA_GPU_BATCH_ARRAYS];
    uint64_t began = vela_gpu_clock();
    size_t count = vela_gpu_gather(index, args, NULL, arrays, VELA_GPU_BATCH_ARRAYS);
    if (count > VELA_GPU_BATCH_ARRAYS) return (struct vela_gpu_refusal){ .reason = VELA_GPU_ARGUMENTS };
    struct vela_gpu_use use = { 0 };
    if (!vela_gpu_fault_word() || vela_gpu_fails("buffer") || !vela_gpu_memory_begin(arrays, count, &use))
        return (struct vela_gpu_refusal){ .reason = VELA_GPU_MEMORY };
    vela_gpu_stream_open();
    batch = (typeof(batch)){ true, index, steps, began, vela_gpu_cpu_ns(args[0]), use };
    return (struct vela_gpu_refusal){ .reason = VELA_GPU_ACCEPTED };
}

static uint64_t abandon(struct vela_gpu_refusal refusal) {
    vela_gpu_stream_break(refusal);
    return 0;
}

uint64_t vela_gpu_batch_record(uint64_t index, const uint64_t *args, MTLSize grid) {
    // See vela_gpu.h. This comes before all else, so that the answer never
    // depends on whether the kernel is ready.
    if (!grid.width || !grid.height)
        return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_EXTENT, .detail = "empty range in a batch" });
    if (grid.width > UINT32_MAX || grid.height > UINT32_MAX)
        return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_EXTENT });
    // The estimate of the batch does not tell how many threads share the work
    // of each loop. One with long iterations can cost more than all the rest.
    double thread = vela_gpu_thread_ns(args[0], grid);
    if (vela_gpu_mode == VELA_GPU_AUTO && (vela_gpu_holds_too_long(index, args[0], grid) || thread * batch.steps >= batch.cpu_ns))
        return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_COST, .detail = "long iterations in a batch" });
    struct vela_gpu_refusal refusal;
    id<MTLComputePipelineState> pipeline = vela_gpu_pipeline(index, UINT64_MAX, &refusal);
    if (!pipeline) return abandon(refusal);
    struct vela_gpu_call call;
    if (!vela_gpu_prepare_call(index, args, &call))
        return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_ARGUMENTS });
    if (!vela_gpu_memory_find(call.arrays, call.count, call.slots))
        return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_MEMORY });
    return vela_gpu_stream_add(index, args[0], grid, pipeline, &call);
}

struct vela_gpu_refusal vela_gpu_batch_end(bool verdict, uint64_t *index) {
    *index = batch.index;
    batch.open = false;
    if (!verdict) abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_ABANDONED });
    struct vela_gpu_progress done;
    struct vela_gpu_refusal refusal = vela_gpu_stream_close(&done);
    if (refusal.reason) {
        vela_gpu_memory_rollback();
        if (refusal.reason == VELA_GPU_COMMAND) vela_gpu_retire(batch.index, refusal);
        return refusal;
    }
    vela_gpu_memory_commit();
    vela_gpu_batched(batch.index, batch.steps, done, vela_gpu_clock() - batch.began, &batch.use);
    return refusal;
}
