#ifdef __linux__
#define _DEFAULT_SOURCE
#include <sys/mman.h>
#endif
#include <libdeflate.h>
#include <stdint.h>
#include <stdlib.h>

// Medium and high compression levels probe a large match table in a
// data-dependent order. Let the kernel back this workspace with one
// transparent huge page, keeping the smaller allocations on malloc.
#if defined(__linux__) && defined(MADV_HUGEPAGE)
static void *workspace(size_t n) {
    const size_t page = 2 * 1024 * 1024;
    void *p;
    if (n >= page / 4 && n <= page && !posix_memalign(&p, page, page)) {
        if (!madvise(p, page, MADV_HUGEPAGE)) return p;
        free(p);
    }
    return malloc(n);
}
#endif

// libdeflate's default allocator is process-wide. The standalone driver
// creates exactly one codec per process, before any transformation.
void vx_ext_preferCodecPages(void) {
#if defined(__linux__) && defined(MADV_HUGEPAGE)
    libdeflate_set_memory_allocator(workspace, free);
#endif
}

// Vela's native bridge copies a view to give it a length prefix. Borrow
// the whole buffer and check the requested span before forming a pointer.
extern uint64_t vx_ext_transform(const uint8_t *, uint64_t, uint8_t *, uint64_t);

uint64_t vx_ext_transformPart(const uint8_t *input, uint64_t size, uint64_t start,
                              uint64_t stop, uint8_t *out, uint64_t room) {
    if (start > stop || stop > size) exit(2);
    return vx_ext_transform(input + start, stop - start, out, room);
}
