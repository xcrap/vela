// Records the loops of a step loop and runs them without a wait after each.
// The device starts on the first ones while the program records the rest.
// Nothing is published before the end, so any failure only costs time.
#import "bridge.h"

static struct {
    bool open;
    uint64_t index, steps, began;
    double work;           // of the whole step loop, estimated
    double saved;          // by the CPU in the step now recorded
    uint64_t first, loops; // of that step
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
    batch = (typeof(batch)){ .open = true, .index = index, .steps = steps, .began = began, .work = args[0], .use = use };
    return (struct vela_gpu_refusal){ .reason = VELA_GPU_ACCEPTED };
}

static uint64_t abandon(struct vela_gpu_refusal refusal) {
    vela_gpu_stream_break(refusal);
    return 0;
}

// The estimate of the batch counts every turn of an inner loop, also where the
// CPU takes many at once. What the loops of this step save there, every step
// saves. The next one begins when the first loop comes again.
static double cpu_work(uint64_t index, uint64_t work, MTLSize grid) {
    if (!batch.loops++ || index == batch.first) {
        batch.first = index;
        batch.saved = 0;
    }
    batch.saved += work - vela_gpu_cpu_work(index, work, grid);
    return batch.work - batch.steps * batch.saved;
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
    if (vela_gpu_mode == VELA_GPU_AUTO) {
        double thread = vela_gpu_thread_ns(args[0], grid), cpu = cpu_work(index, args[0], grid);
        if (!vela_gpu_worth_batch(cpu, batch.steps))
            return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_COST, .detail = "linear steps in a batch" });
        if (vela_gpu_holds_too_long(index, args[0], grid) || thread * batch.steps >= vela_gpu_cpu_ns(cpu))
            return abandon((struct vela_gpu_refusal){ .reason = VELA_GPU_COST, .detail = "long iterations in a batch" });
    }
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
