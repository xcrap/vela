// Cached aliases of Vela's pages and one reusable private buffer.
//
// Vela never moves an array, and a wrapper names addresses, not an object.
// It therefore stays right while its pages are mapped, even after the
// collector gives them to another array. The arena is never unmapped. Large
// arrays have their own mappings, and the runtime announces every munmap.
//
// Wrapping the whole arena once would be simpler, but the first dispatch
// then makes all 224 MiB resident and takes 5 ms instead of 0.2 ms.
#import "buffers.h"
#import "bridge.h"
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <unistd.h>

enum {
    WRAPPERS = 128,           // more than one batch can have arrays
    SIDE_STEP = 1 << 20,      // granularity of the private buffer
    SIDE_KEPT = 256 << 20,    // largest private buffer kept between calls
    SIDE_FIRM = 8 << 20,      // larger ones are the system's to reclaim
};

struct wrapper {
    uint64_t start, end;
    uint64_t used; // serial number of its last use, 0 for an empty entry
    __strong id<MTLBuffer> buffer;
};

static __strong id<MTLDevice> device;
static __strong id<MTLBuffer> side;
static bool side_used; // by this call
static struct wrapper wrappers[WRAPPERS];
static uint64_t serial, ended; // entries used after "ended" belong to an open call
static uint64_t page;

void vela_gpu_buffers_open(id<MTLDevice> opened) {
    device = opened;
    page = (uint64_t)getpagesize();
}

// A program may never dispatch again, so an idle buffer must not hold on to
// its memory. The system takes the pages of a volatile buffer when it needs
// them. That costs 12 microseconds per call and no thread or timer.
void vela_gpu_buffers_end(void) {
    if (side.length > SIDE_KEPT) side = nil;
    else if (side_used && side.length > SIDE_FIRM) [side setPurgeableState:MTLPurgeableStateVolatile];
    side_used = false;
    ended = serial;
    for (size_t i = 0; i < WRAPPERS; i++)
        if (wrappers[i].used && !wrappers[i].end) wrappers[i] = (struct wrapper){ 0 };
}

// A command buffer whose buffers exceed this limit can fail on the device.
// The loop belongs on the CPU long before that.
static bool room(uint64_t bytes) {
    return bytes <= device.maxBufferLength &&
           device.currentAllocatedSize + bytes <= device.recommendedMaxWorkingSetSize;
}

// Overlapping views of large arrays can add up to more than the machine has.
static bool make_room(uint64_t bytes) {
    if (room(bytes)) return true;
    for (size_t i = 0; i < WRAPPERS; i++)
        if (wrappers[i].used <= ended) wrappers[i] = (struct wrapper){ 0 };
    return room(bytes);
}

// Literals share pages with machine code. Metal accepts such a page, but it
// loses its execute permission and the program crashes, so share only pages
// that the program can write.
static bool writable(uint64_t start, uint64_t end) {
    while (start < end) {
        mach_vm_address_t address = start;
        mach_vm_size_t size = 0;
        vm_region_basic_info_data_64_t info;
        mach_msg_type_number_t count = VM_REGION_BASIC_INFO_COUNT_64;
        mach_port_t object = MACH_PORT_NULL;
        if (mach_vm_region(mach_task_self(), &address, &size, VM_REGION_BASIC_INFO_64,
                           (vm_region_info_t)&info, &count, &object) != KERN_SUCCESS)
            return false;
        if (address > start || !(info.protection & VM_PROT_WRITE)) return false;
        start = address + size;
    }
    return true;
}

id<MTLBuffer> vela_gpu_wrap(uint64_t address, size_t bytes, NSUInteger *offset) {
    uint64_t start = address & ~(page - 1);
    uint64_t end = (address + bytes + page - 1) & ~(page - 1);
    for (size_t i = 0; i < WRAPPERS; i++) {
        struct wrapper *w = &wrappers[i];
        if (!w->used || start < w->start || end > w->end) continue;
        w->used = ++serial;
        *offset = address - w->start;
        return w->buffer;
    }
    if (vela_gpu_fails("wrap") || !writable(start, end) || !make_room(end - start)) return nil;
    id<MTLBuffer> buffer = [device newBufferWithBytesNoCopy:(void *)start
                                                     length:end - start
                                                    options:MTLResourceStorageModeShared
                                                deallocator:nil];
    if (!buffer) return nil;
    struct wrapper *oldest = wrappers;
    for (size_t i = 1; i < WRAPPERS; i++)
        if (wrappers[i].used < oldest->used) oldest = &wrappers[i];
    *oldest = (struct wrapper){ start, end, ++serial, buffer };
    *offset = address - start;
    return buffer;
}

void vela_gpu_unwrap(uint64_t address, uint64_t size) {
    for (size_t i = 0; i < WRAPPERS; i++) {
        struct wrapper *w = &wrappers[i];
        if (!w->used || w->end <= address || (w->start >= address && w->start - address >= size)) continue;
        // The device may still use the buffer of an open call. Without a
        // range nothing finds it again, and the end of the call drops it.
        if (w->used > ended) w->start = w->end = 0;
        else *w = (struct wrapper){ 0 };
    }
}

id<MTLBuffer> vela_gpu_side(size_t bytes) {
    side_used = true;
    if (side.length >= bytes && side) {
        // The old contents may be gone. Nobody needs them.
        if (side.length > SIDE_FIRM) [side setPurgeableState:MTLPurgeableStateNonVolatile];
        return side;
    }
    side = nil; // release the smaller one first
    uint64_t length = ((uint64_t)bytes + SIDE_STEP - 1) / SIDE_STEP * SIDE_STEP;
    if (length < SIDE_STEP) length = SIDE_STEP;
    if (!make_room(length)) return nil;
    side = [device newBufferWithLength:length options:MTLResourceStorageModeShared];
    return side;
}
