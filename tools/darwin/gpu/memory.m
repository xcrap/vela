// Decides how each array of one call reaches the device and how its old
// contents come back if the device cannot finish. See memory.h.
#import "memory.h"
#import "bridge.h"
#import "buffers.h"
#include <string.h>

// A cached wrapper costs nothing. Making one costs about 8 microseconds, and
// copying 64 KiB there and back about 3, so short arrays are copied.
enum { COPY_LIMIT = 64 << 10 };
// The CPU copies this much before a second command buffer pays for itself.
enum { DEVICE_SNAPSHOT = 8 << 20 };
enum { ALIGNMENT = 16 }; // enough for every element and for a blit

struct argument {
    uint64_t address;
    size_t bytes;
    uint8_t access;
    bool copied;      // the device works on a copy in the side buffer
    bool snapshot;    // the side buffer keeps the old contents
    size_t side;      // offset of either one
    __unsafe_unretained id<MTLBuffer> buffer; // the wrapper, unless copied
    NSUInteger offset;
};

static struct argument arguments[VELA_GPU_ARRAYS];
static size_t argument_count, snapshot_bytes;
static __strong id<MTLBuffer> side;
static __strong id<MTLCommandBuffer> saving; // a snapshot made by the device

void vela_gpu_memory_open(id<MTLDevice> device) { vela_gpu_buffers_open(device); }

void vela_gpu_memory_unmap(uint64_t address, uint64_t size) { vela_gpu_unwrap(address, size); }

static bool overlap(const struct argument *a, const struct argument *b) {
    return a->address < b->address + b->bytes && b->address < a->address + a->bytes;
}

// The planner proves for each array that iterations are independent. Two
// names can still reach the same elements through a view, which only the
// addresses show. Arrays that are only read may overlap.
static bool independent(void) {
    for (size_t i = 0; i < argument_count; i++) {
        if (!(arguments[i].access & VELA_GPU_WRITE) || !arguments[i].bytes) continue;
        for (size_t k = 0; k < argument_count; k++)
            if (k != i && arguments[k].bytes && overlap(&arguments[i], &arguments[k])) return false;
    }
    return true;
}

static uint8_t *contents(const struct argument *a) {
    return (uint8_t *)side.contents + a->side;
}

// Wrap what is worth wrapping and lay out the rest in the side buffer.
// Return the size of that buffer, or SIZE_MAX if a test asks for a failure.
static size_t place(void) {
    size_t total = 0;
    snapshot_bytes = 0;
    for (size_t i = 0; i < argument_count; i++) {
        struct argument *a = &arguments[i];
        if (a->bytes > COPY_LIMIT) a->buffer = vela_gpu_wrap(a->address, a->bytes, &a->offset);
        a->copied = !a->buffer;
        a->snapshot = a->buffer && a->access == VELA_GPU_READ_WRITE;
        if (!a->copied && !a->snapshot) continue;
        if (vela_gpu_fails(a->copied ? "copy" : "snapshot")) return SIZE_MAX;
        // A device snapshot starts at a multiple of four in both buffers.
        a->side = total + a->offset % ALIGNMENT;
        total = (a->side + a->bytes + ALIGNMENT) / ALIGNMENT * ALIGNMENT;
        if (a->snapshot) snapshot_bytes += a->bytes;
    }
    return total;
}

static void finish(void) {
    argument_count = snapshot_bytes = 0;
    saving = nil;
    side = nil;
    vela_gpu_buffers_end();
}

static bool prepare(const struct vela_gpu_array *arrays, size_t count) {
    if (count > VELA_GPU_ARRAYS) return false;
    for (size_t i = 0; i < count; i++) {
        unsigned shift = arrays[i].role >> VELA_GPU_SIZE_SHIFT;
        if (arrays[i].count > (UINT64_C(1) << 40) >> shift) return false;
        arguments[i] = (struct argument){
            .address = arrays[i].address,
            .bytes = (size_t)arrays[i].count << shift,
            .access = arrays[i].role & VELA_GPU_ACCESS,
        };
    }
    argument_count = count;
    if (!independent()) return false;
    size_t total = place();
    if (total == SIZE_MAX) return false;
    side = total ? vela_gpu_side(total) : nil;
    return side || !total;
}

// Everything that can fail happens here, before any element has changed.
bool vela_gpu_memory_bind(const struct vela_gpu_array *arrays, size_t count,
                          struct vela_gpu_slot *slots, struct vela_gpu_use *use) {
    *use = (struct vela_gpu_use){ 0 };
    vela_gpu_buffers_begin();
    if (!prepare(arrays, count)) {
        finish();
        return false;
    }
    for (size_t i = 0; i < count; i++) {
        const struct argument *a = &arguments[i];
        // A loop may store to only part of an array, so even one that is
        // never read needs its old contents in the copy.
        if (a->copied) memcpy(contents(a), (const void *)a->address, a->bytes);
        slots[i] = a->copied ? (struct vela_gpu_slot){ side, a->side }
                             : (struct vela_gpu_slot){ a->buffer, a->offset };
        use->zero_copy += !a->copied;
        if (a->copied || a->snapshot) use->copied_bytes += a->bytes;
    }
    return true;
}

// Let the device save large arrays. It copies about five times as fast as
// one CPU core. A command buffer of its own shows later that the snapshot
// was complete even if the kernel failed. Metal runs the kernel after it,
// because both use the same buffer.
static bool device_snapshot(id<MTLCommandQueue> queue) {
    id<MTLCommandBuffer> commands = [queue commandBuffer];
    id<MTLBlitCommandEncoder> encoder = [commands blitCommandEncoder];
    if (!encoder) return false;
    for (size_t i = 0; i < argument_count; i++) {
        const struct argument *a = &arguments[i];
        if (!a->snapshot) continue;
        size_t before = a->offset % ALIGNMENT;
        // Whole blocks stay within the wrapped pages.
        [encoder copyFromBuffer:a->buffer
                   sourceOffset:a->offset - before
                       toBuffer:side
              destinationOffset:a->side - before
                           size:(before + a->bytes + ALIGNMENT - 1) / ALIGNMENT * ALIGNMENT];
    }
    [encoder endEncoding];
    [commands commit];
    saving = commands;
    return true;
}

void vela_gpu_memory_encode(id<MTLCommandBuffer> commands) {
    if (!snapshot_bytes) return;
    if (snapshot_bytes > DEVICE_SNAPSHOT && device_snapshot(commands.commandQueue)) return;
    for (size_t i = 0; i < argument_count; i++) {
        const struct argument *a = &arguments[i];
        if (a->snapshot) memcpy(contents(a), (const void *)a->address, a->bytes);
    }
}

// The side buffer and the arrays are free only after the last command.
static bool saved(void) {
    if (!saving) return true;
    [saving waitUntilCompleted];
    return saving.status == MTLCommandBufferStatusCompleted && !vela_gpu_fails("save");
}

void vela_gpu_memory_commit(void) {
    saved();
    for (size_t i = 0; i < argument_count; i++) {
        const struct argument *a = &arguments[i];
        if (a->copied && a->access & VELA_GPU_WRITE)
            memcpy((void *)a->address, contents(a), a->bytes);
    }
    finish();
}

// The original loop runs next, so each array must look untouched to it.
//
// A copied array is untouched. An array that is only stored to may already
// hold some results, but the loop never reads them. Threads that did not
// fault stored exactly what the loop will store at the same index. If the
// loop traps halfway, it has not overwritten all of them, and that is
// harmless too: a trap ends the process, and no other process sees this
// memory. Only an array that is both read and written needs its snapshot.
bool vela_gpu_memory_rollback(id<MTLCommandBuffer> commands) {
    bool valid = saved();
    bool ran = commands && commands.status >= MTLCommandBufferStatusCommitted;
    for (size_t i = 0; ran && valid && i < argument_count; i++) {
        const struct argument *a = &arguments[i];
        if (a->snapshot) memcpy((void *)a->address, contents(a), a->bytes);
    }
    finish();
    return valid || !ran;
}
