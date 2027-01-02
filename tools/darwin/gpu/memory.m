// Decides how each array of one call or batch reaches the device and how its
// old contents come back if the device cannot finish. See memory.h.
#import "memory.h"
#import "bridge.h"
#import "buffers.h"
#include <string.h>

// A cached wrapper costs nothing. Making one costs about 8 microseconds, and
// copying 64 KiB there and back about 3, so short arrays are copied.
enum { COPY_LIMIT = 64 << 10 };
// The CPU saves up to this much itself. The device copies faster, but proving
// its copy takes two more thread switches. On a quiet M4 Pro, a whole loop that
// the device saves takes 0.76 of the time at 8 MiB, 0.58 at 16 and 0.50 at 32
// after a rest, but 1.26, 1.01 and 1.29 if the clock is high already, and less
// time in both cases from 48 MiB on. On a busy Mac the switches can take
// milliseconds. snapshot_cost.py measures both ways at every size.
#ifdef VELA_GPU_MEASURE
size_t vela_gpu_device_snapshot;
#define DEVICE_SNAPSHOT vela_gpu_device_snapshot
#else
enum { DEVICE_SNAPSHOT = 16 << 20 };
#endif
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

static struct argument arguments[VELA_GPU_BATCH_ARRAYS];
static size_t argument_count, snapshot_bytes;
static __strong id<MTLBuffer> side;
// A kernel that stores in place waits until this event reaches its number.
static __strong id<MTLSharedEvent> event;
static uint64_t event_number;
static dispatch_semaphore_t released; // signalled once per device snapshot
static bool saving; // a device snapshot was started and not yet awaited
static bool saved;  // the side buffer has, or will have, every snapshot

void vela_gpu_memory_open(id<MTLDevice> device) {
    vela_gpu_buffers_open(device);
    event = [device newSharedEvent];
    released = dispatch_semaphore_create(0);
}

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
//
// One kernel needs a snapshot of the arrays that it both reads and writes,
// see vela_gpu_memory_rollback. A batch needs one of every written array. If
// the device fails in one command buffer, a later one may still run, read
// half of a result and store where the original loop never would.
static size_t place(bool batch) {
    size_t total = 0;
    snapshot_bytes = 0;
    for (size_t i = 0; i < argument_count; i++) {
        struct argument *a = &arguments[i];
        if (a->bytes > COPY_LIMIT) a->buffer = vela_gpu_wrap(a->address, a->bytes, &a->offset);
        a->copied = !a->buffer;
        a->snapshot = a->buffer && (batch ? a->access & VELA_GPU_WRITE : a->access == VELA_GPU_READ_WRITE);
        if (!a->copied && !a->snapshot) continue;
        if (vela_gpu_fails(a->copied ? "copy" : "snapshot")) return SIZE_MAX;
        // A device snapshot starts at a multiple of four in both buffers.
        a->side = total + a->offset % ALIGNMENT;
        total = (a->side + a->bytes + ALIGNMENT) / ALIGNMENT * ALIGNMENT;
        if (a->snapshot) snapshot_bytes += a->bytes;
    }
    return total;
}

// Wait for the completion handler of a device snapshot. It reads the
// arguments and may write the side buffer.
static void settle(void) {
    if (saving) dispatch_semaphore_wait(released, DISPATCH_TIME_FOREVER);
    saving = false;
}

static void finish(void) {
    settle();
    saved = false;
    argument_count = snapshot_bytes = 0;
    side = nil;
    vela_gpu_buffers_end();
}

// No array comes near this size. Sums and products of smaller ones fit.
static bool measure(const struct vela_gpu_array *array, size_t *bytes) {
    unsigned shift = array->role >> VELA_GPU_SIZE_SHIFT;
    *bytes = (size_t)array->count << shift;
    return array->count <= (UINT64_C(1) << 40) >> shift;
}

static bool prepare(const struct vela_gpu_array *arrays, size_t count, bool batch) {
    for (size_t i = 0; i < count; i++) {
        arguments[i] = (struct argument){
            .address = arrays[i].address,
            .access = arrays[i].role & VELA_GPU_ACCESS,
        };
        if (!measure(&arrays[i], &arguments[i].bytes)) return false;
    }
    argument_count = count;
    if (!independent()) return false;
    size_t total = place(batch);
    if (total == SIZE_MAX) return false;
    side = total ? vela_gpu_side(total) : nil;
    return side || !total;
}

// Everything that can fail happens here, before any element has changed.
static bool start(const struct vela_gpu_array *arrays, size_t count, bool batch, struct vela_gpu_use *use) {
    *use = (struct vela_gpu_use){ 0 };
    if (!prepare(arrays, count, batch)) {
        finish();
        return false;
    }
    for (size_t i = 0; i < count; i++) {
        const struct argument *a = &arguments[i];
        // A loop may store to only part of an array, so even one that is
        // never read needs its old contents in the copy.
        if (a->copied) memcpy(contents(a), (const void *)a->address, a->bytes);
        use->zero_copy += !a->copied;
        if (a->copied || a->snapshot) use->copied_bytes += a->bytes;
    }
    return true;
}

static struct vela_gpu_slot slot(const struct argument *a, size_t inside) {
    return a->copied ? (struct vela_gpu_slot){ side, a->side + inside }
                     : (struct vela_gpu_slot){ a->buffer, a->offset + inside };
}

bool vela_gpu_memory_bind(const struct vela_gpu_array *arrays, size_t count,
                          struct vela_gpu_slot *slots, struct vela_gpu_use *use) {
    if (count > VELA_GPU_ARRAYS || !start(arrays, count, false, use)) return false;
    for (size_t i = 0; i < count; i++) slots[i] = slot(&arguments[i], 0);
    return true;
}

bool vela_gpu_memory_begin(const struct vela_gpu_array *arrays, size_t count, struct vela_gpu_use *use) {
    return count <= VELA_GPU_BATCH_ARRAYS && start(arrays, count, true, use);
}

// Every kernel of a batch finds an array at the same place, so it sees what
// earlier ones stored, also in a copy.
bool vela_gpu_memory_find(const struct vela_gpu_array *arrays, size_t count, struct vela_gpu_slot *slots) {
    for (size_t i = 0; i < count; i++) {
        uint64_t address = arrays[i].address;
        size_t bytes, k = 0;
        if (!measure(&arrays[i], &bytes)) return false;
        for (; k < argument_count; k++) {
            const struct argument *a = &arguments[k];
            if (arrays[i].role & VELA_GPU_ACCESS & ~a->access || address < a->address) continue;
            uint64_t inside = address - a->address;
            if (inside > a->bytes || bytes > a->bytes - inside) continue;
            // Metal wants an offset before the end, even for no elements.
            slots[i] = slot(a, bytes ? inside : 0);
            break;
        }
        if (k == argument_count) return false;
    }
    return true;
}

static void cpu_snapshot(void) {
    for (size_t i = 0; i < argument_count; i++) {
        const struct argument *a = &arguments[i];
        if (a->snapshot) memcpy(contents(a), (const void *)a->address, a->bytes);
    }
}

// Let the device save large arrays. It copies about four times as fast as
// one CPU core.
//
// If both command buffers were simply queued, a device that is reset between
// them could leave a changed array and a snapshot of unknown quality. So the
// kernel waits for an event, and only the CPU raises it, after Metal has
// reported the snapshot as completed. If it failed, no kernel has touched
// the arrays yet and the CPU still can save them. Waiting right here, before
// the kernel is encoded, takes longer.
static bool device_snapshot(id<MTLCommandBuffer> kernel) {
    id<MTLCommandBuffer> commands = [kernel.commandQueue commandBuffer];
    id<MTLBlitCommandEncoder> encoder = [commands blitCommandEncoder];
    if (!encoder || !event) {
        [encoder endEncoding];
        return false;
    }
    bool lost = vela_gpu_fails("save"); // a test can ask for an empty one
    for (size_t i = 0; !lost && i < argument_count; i++) {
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
    uint64_t number = ++event_number;
    [commands addCompletedHandler:^(id<MTLCommandBuffer> done) {
        if (lost || done.status != MTLCommandBufferStatusCompleted) cpu_snapshot();
        event.signaledValue = number;
        dispatch_semaphore_signal(released);
    }];
    [commands commit];
    [kernel encodeWaitForEvent:event value:number];
    return true;
}

void vela_gpu_memory_encode(id<MTLCommandBuffer> commands) {
    if (!snapshot_bytes) return;
    if (saved) {
        // A later command buffer of a batch. It may use arrays that the
        // first one does not, and Metal documents no order between them.
        if (saving) [commands encodeWaitForEvent:event value:event_number];
        return;
    }
    saving = snapshot_bytes > DEVICE_SNAPSHOT && device_snapshot(commands);
    if (!saving) cpu_snapshot();
    saved = true;
}

void vela_gpu_memory_commit(void) {
    for (size_t i = 0; i < argument_count; i++) {
        const struct argument *a = &arguments[i];
        if (a->copied && a->access & VELA_GPU_WRITE)
            memcpy((void *)a->address, contents(a), a->bytes);
    }
    finish();
}

// The original loop runs next, so each array must look untouched to it.
//
// After a batch every written array is restored. After one kernel, less will
// do.
//
// A copied array is untouched. An array that is only stored to may already
// hold some results, but the loop never reads them. Threads that did not
// fault stored exactly what the loop will store at the same index. If the
// loop traps halfway, it has not overwritten all of them, and that is
// harmless too: a trap ends the process, and no other process sees this
// memory. Only an array that is both read and written needs its snapshot.
void vela_gpu_memory_rollback(void) {
    settle(); // the kernel may never have been committed
    for (size_t i = 0; saved && i < argument_count; i++) {
        const struct argument *a = &arguments[i];
        if (a->snapshot) memcpy((void *)a->address, contents(a), a->bytes);
    }
    finish();
}

// No array dies while its loop runs, so this finds an open call or batch only
// if the program breaks the contract. The device may still use the pages.
// Keep them alive, and never touch the address again.
void vela_gpu_memory_unmap(uint64_t address, uint64_t size) {
    if (argument_count) settle();
    for (size_t i = 0; i < argument_count; i++) {
        struct argument *a = &arguments[i];
        if (a->address < address || a->address - address >= size) continue;
        a->address = UINT64_MAX;
        a->bytes = 0;
    }
    vela_gpu_unwrap(address, size);
}
