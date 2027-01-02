// Cases for memory.m and buffers.m. The first argument names one of them.
#import "memory_test.h"
#include <mach/mach.h>
#include <sys/wait.h>
#include <unistd.h>

enum { COPIED = 1000, WRAPPED = 300000 }; // elements on either side of the limit

static size_t wrong(const void *array, unsigned shift, size_t count, uint64_t seed, bool mapped) {
    size_t bad = 0;
    for (size_t i = 0; i < count; i++) {
        uint64_t want = pattern(shift, seed, i);
        bad += get(array, shift, i) != (mapped ? narrow(shift, want * 3 + 1) : want);
    }
    return bad;
}

// Views may start at any element. Nothing outside the written view changes.
static void unaligned(void) {
    for (unsigned shift = 0; shift <= 3; shift += shift ? 1 : 2)
        for (int large = 0; large < 2; large++)
            for (size_t skip = 0; skip < 20; skip += skip < 5 ? 1 : 7) {
                size_t n = large ? WRAPPED : COPIED, all = n + 64;
                uint8_t *a = large && shift != 3 ? mapped(all, shift) : arena_array(all, shift);
                uint8_t *b = arena_array(all, shift);
                fill(a, shift, all, 1);
                fill(b, shift, all, 2);
                uint64_t count_word = ((uint64_t *)b)[-1];
                uint8_t *from = a + (skip << shift), *to = b + ((skip * 3 + 1) << shift);
                struct vela_gpu_array both[] = { array(from, n, ROLE(READ, shift)),
                                                 array(to, n, ROLE(WRITE, shift)) };
                CHECK(run("map", shift, n, NEVER, both, 2) == DONE);
                CHECK(use.zero_copy == (large ? 2 : 0));
                CHECK(use.copied_bytes == (large ? 0 : 2 * n << shift));
                CHECK(((uint64_t *)b)[-1] == count_word);
                CHECK(!wrong(a, shift, all, 1, false));
                for (size_t i = 0; i < all; i++) {
                    bool inside = i > skip * 3 && i <= skip * 3 + n;
                    uint64_t want = inside ? narrow(shift, pattern(shift, 1, i - skip * 2 - 1) * 3 + 1)
                                           : pattern(shift, 2, i);
                    CHECK(get(b, shift, i) == want);
                }
                if (large && shift != 3) unmap(a, all << shift, true);
            }
}

// A loop that covers part of an array leaves the rest of it alone.
static void partial(void) {
    for (int large = 0; large < 2; large++) {
        size_t n = large ? WRAPPED : COPIED;
        uint32_t *a = arena_array(n, 2), *b = arena_array(n, 2);
        fill(a, 2, n, 1);
        fill(b, 2, n, 2);
        struct vela_gpu_array both[] = { array(a, n, ROLE(READ, 2)), array(b, n, ROLE(WRITE, 2)) };
        CHECK(run("map", 2, n / 2, NEVER, both, 2) == DONE);
        for (size_t i = 0; i < n; i++)
            CHECK(b[i] == (i < n / 2 ? a[i] * 3 + 1 : (uint32_t)pattern(2, 2, i)));
    }
}

// Empty, tiny, both sides of the copy limit, the last byte of a mapping and
// the largest arrays Vela can make of each kind.
static void sizes(void) {
    size_t counts[] = { 0, 1, 2, 15, 65535, 65536, 65537, (1 << 20) - 1, 1 << 20,
                        mapped_size(1 << 20) - HEADER, 1 << 30 };
    for (size_t k = 0; k < sizeof counts / sizeof *counts; k++) {
        size_t n = counts[k], touched = n < 1 << 22 ? n : 1 << 22;
        uint8_t *a = mapped(n, 0), *b = mapped(n, 0);
        fill(a, 0, touched, k);
        struct vela_gpu_array both[] = { array(a, n, ROLE(READ, 0)), array(b, n, ROLE(WRITE, 0)) };
        if (n < 1 << 30) {
            // An empty loop still needs a buffer. Index 0 faults first.
            CHECK(run("map", 0, touched, n ? NEVER : 0, both, 2) == (n ? DONE : FAULTED));
            CHECK(!wrong(b, 0, touched, k, true));
        } else {
            // Binding is enough here, a dispatch would make 2 GiB resident.
            struct vela_gpu_slot slots[2];
            CHECK(vela_gpu_memory_bind(both, 2, slots, &use));
            vela_gpu_memory_rollback();
        }
        CHECK(use.zero_copy == (n > 65536 ? 2 : 0));
        unmap(a, n, true);
        unmap(b, n, true);
    }
}

static void overlapping(void) {
    for (int large = 0; large < 2; large++) {
        size_t n = large ? WRAPPED : COPIED;
        uint32_t *a = mapped(2 * n, 2), *c = mapped(2 * n, 2);
        fill(a, 2, 2 * n, 5);
        memset(c, 0, 8 * n);
        // Overlapping reads are fine, and so are neighbours that share a
        // page or even a cache line with something written.
        struct vela_gpu_array views[] = {
            array(a, n, ROLE(READ, 2)), array(a + 7, n, ROLE(READ, 2)),
            array(c, n, ROLE(WRITE, 2)), array(c + n, n, ROLE(READ_WRITE, 2)),
        };
        CHECK(run("add", 2, n, NEVER, views, 4) == DONE);
        for (size_t i = 0; i < n; i++) CHECK(c[i] == a[i] + a[i + 7] && c[n + i] == a[i]);
        views[1].address = (uint64_t)a; // the same array twice
        CHECK(run("add", 2, n, NEVER, views, 4) == DONE);
        for (size_t i = 0; i < n; i++) CHECK(c[i] == a[i] * 2 && c[n + i] == a[i] * 2);
        // One shared element with a written array is refused.
        views[1].address = (uint64_t)(a + 7);
        views[3] = array(c + n - 1, n, ROLE(READ_WRITE, 2));
        CHECK(run("add", 2, n, NEVER, views, 4) == REFUSED);
        views[3] = array(a + n + 6, n, ROLE(READ_WRITE, 2));
        CHECK(run("add", 2, n, NEVER, views, 4) == REFUSED);
        views[3] = array(a + n + 6, 0, ROLE(READ_WRITE, 2));
        CHECK(run("add", 2, n, 0, views, 4) != REFUSED);
        unmap(a, 8 * n, true);
        unmap(c, 8 * n, true);
    }
}

// A second dispatch makes no wrapper, also for a part of a known range or a
// different array that the collector put into the same arena block.
static void reuse(void) {
    size_t n = WRAPPED, start = arena_used;
    uint64_t *a = arena_array(n, 3), *b = arena_array(n, 3);
    struct vela_gpu_array both[] = { array(a, n, ROLE(READ, 3)), array(b, n, ROLE(WRITE, 3)) };
    for (uint64_t round = 0; round < 20; round++) {
        fill(a, 3, n, round);
        CHECK(run("map", 3, n, NEVER, both, 2) == DONE);
        CHECK(!wrong(b, 3, n, round, true));
    }
    CHECK(point("wrap")->seen == 2);
    arena_used = start; // as after a collection
    uint32_t *c = arena_array(WRAPPED, 2), *d = arena_array(WRAPPED, 2);
    fill(c, 2, WRAPPED, 77);
    struct vela_gpu_array other[] = { array(c, n, ROLE(READ, 2)), array(d, n, ROLE(WRITE, 2)) };
    CHECK(run("map", 2, n, NEVER, other, 2) == DONE);
    CHECK(!wrong(d, 2, n, 77, true));
    CHECK(point("wrap")->seen <= 3);
}

// The cache holds 64 ranges. A call may not lose one of its own buffers to
// another argument of the same call.
static void eviction(void) {
    enum { RANGES = 64 };
    size_t n = 1 << 15;
    uint32_t *a = arena_array(n * (RANGES + 2), 2);
    struct vela_gpu_array both[] = { array(a, n, ROLE(READ, 2)), array(a + n, n, ROLE(WRITE, 2)) };
    for (size_t i = 0; i < RANGES; i++) {
        both[0].address = (uint64_t)(a + i * n);
        struct vela_gpu_slot slot;
        CHECK(vela_gpu_memory_bind(both, 1, &slot, &use) && use.zero_copy == 1);
        vela_gpu_memory_commit();
    }
    CHECK(point("wrap")->seen == RANGES);
    fill(a, 2, n, 1);
    both[0].address = (uint64_t)a; // the oldest entry
    both[1].address = (uint64_t)(a + RANGES * n);
    for (int round = 0; round < 3; round++) CHECK(run("map", 2, n, NEVER, both, 2) == DONE);
    CHECK(!wrong(a + RANGES * n, 2, n, 1, true));
    CHECK(point("wrap")->seen == RANGES + 1);
}

// Give an address new pages between two dispatches. Without the
// announcement the device would still see the old ones.
static void remapped(bool announce) {
    size_t n = WRAPPED;
    uint32_t *a = mapped(n, 2), *b = mapped(n, 2), *near = mapped(n, 2);
    struct vela_gpu_array both[] = { array(a, n, ROLE(READ, 2)), array(b, n, ROLE(WRITE, 2)) };
    struct vela_gpu_array beside[] = { array(near, n, ROLE(READ, 2)), array(b, n, ROLE(WRITE, 2)) };
    fill(near, 2, n, 3);
    size_t stale = 0;
    for (uint64_t round = 0; round < 50; round++) {
        fill(a, 2, n, round + 100);
        CHECK(run("map", 2, n, NEVER, both, 2) == DONE);
        stale += !!wrong(b, 2, n, round + 100, true);
        CHECK(run("map", 2, n, NEVER, beside, 2) == DONE);
        CHECK(!wrong(b, 2, n, 3, true));
        unmap(a, 4 * n, announce);
        a = mapped_at((uint8_t *)a - HEADER, n, 2);
    }
    CHECK(announce ? !stale : stale == 49);
    // Only the announced range was dropped.
    CHECK(point("wrap")->seen == (announce ? 52 : 3));
}

// A fault in the last element leaves no trace in an updated array, whether
// the kernel saw a copy or the array, and whoever made the snapshot.
static void rollback(void) {
    size_t sizes[] = { 1, COPIED, WRAPPED, 5 << 20, 20 << 20 };
    for (size_t k = 0; k < 5; k++)
        for (unsigned shift = 0; shift <= 3; shift += shift ? 1 : 2) {
            size_t n = sizes[k] >> (k > 2 ? shift : 0), all = n + 8;
            uint8_t *a = mapped(all, shift), *view = a + ((size_t)3 << shift);
            struct vela_gpu_array one = array(view, n, ROLE(READ_WRITE, shift));
            fill(a, shift, all, 9);
            CHECK(run("update", shift, n, (int64_t)n - 1, &one, 1) == FAULTED);
            CHECK(use.zero_copy == (n << shift > 65536) && use.copied_bytes == n << shift);
            CHECK(!wrong(a, shift, all, 9, false));
            CHECK(run("update", shift, n, NEVER, &one, 1) == DONE);
            for (size_t i = 0; i < all; i++) {
                uint64_t old = pattern(shift, 9, i);
                CHECK(get(a, shift, i) == (i >= 3 && i < n + 3 ? narrow(shift, old * 3 + 1) : old));
            }
            unmap(a, all << shift, true);
        }
}

// The CPU saves an array of 16 MiB itself, and the device one that is larger.
// Only the device's way asks at "save".
static void limit(void) {
    size_t n = (16 << 20) / 4;
    uint32_t *a = mapped(n + 1, 2);
    for (int more = 0; more < 2; more++) {
        fill(a, 2, n + 1, 1);
        struct vela_gpu_array one = array(a, n + (size_t)more, ROLE(READ_WRITE, 2));
        CHECK(run("update", 2, n, NEVER, &one, 1) == DONE);
        CHECK(use.zero_copy == 1 && point("save")->seen == more);
        CHECK(!wrong(a, 2, n, 1, true));
    }
}

// An array that is only stored to keeps partial results. The original loop
// makes them complete. A call that was never committed changes nothing.
static void replay(void) {
    size_t n = WRAPPED;
    uint32_t *a = mapped(n, 2), *b = mapped(n, 2);
    fill(a, 2, n, 4);
    fill(b, 2, n, 6);
    struct vela_gpu_array both[] = { array(a, n, ROLE(READ, 2)), array(b, n, ROLE(WRITE, 2)) };
    CHECK(run("map", 2, n, (int64_t)n / 2, both, 2) == FAULTED);
    for (size_t i = 0; i < n; i++) {
        uint32_t result = (uint32_t)pattern(2, 4, i) * 3 + 1;
        CHECK(b[i] == result || b[i] == (uint32_t)pattern(2, 6, i));
        b[i] = result;
    }
    CHECK(!wrong(a, 2, n, 4, false));
    size_t sizes[] = { COPIED, WRAPPED, 5 << 20 };
    for (size_t k = 0; k < 3; k++)
        for (int encoded = 0; encoded < 2; encoded++) @autoreleasepool {
            uint32_t *c = mapped(sizes[k], 2);
            fill(c, 2, sizes[k], 8);
            struct vela_gpu_array one = array(c, sizes[k], ROLE(READ_WRITE, 2));
            struct vela_gpu_slot slot;
            CHECK(vela_gpu_memory_bind(&one, 1, &slot, &use));
            id<MTLCommandBuffer> commands = [queue commandBuffer];
            if (encoded) vela_gpu_memory_encode(commands);
            vela_gpu_memory_rollback();
            CHECK(!wrong(c, 2, sizes[k], 8, false));
            unmap(c, 4 * sizes[k], true);
        }
}

static void failures(void) {
    size_t n = 5 << 20;
    uint32_t *a = mapped(n, 2), *b = mapped(n, 2);
    fill(a, 2, n, 1);
    fill(b, 2, n, 2);
    struct vela_gpu_array both[] = { array(a, n, ROLE(READ, 2)), array(b, n, ROLE(WRITE, 2)) };
    struct vela_gpu_array one = array(a, n, ROLE(READ_WRITE, 2));
    // Without a wrapper the array is copied, whatever its size.
    point("wrap")->fail = 2;
    CHECK(run("map", 2, n, NEVER, both, 2) == DONE);
    CHECK(use.zero_copy == 1 && use.copied_bytes == 4 * n && !wrong(b, 2, n, 1, true));
    // Without memory for a copy or a snapshot nothing happens.
    fill(b, 2, n, 2);
    vela_gpu_memory_unmap((uint64_t)b, 4 * n);
    point("wrap")->fail = 1;
    point("copy")->fail = 1;
    CHECK(run("map", 2, n, NEVER, both, 2) == REFUSED);
    point("snapshot")->fail = 1;
    CHECK(run("update", 2, n, NEVER, &one, 1) == REFUSED);
    CHECK(!wrong(a, 2, n, 1, false) && !wrong(b, 2, n, 2, false));
    // If the device cannot save an array, the CPU does it before the kernel
    // starts. Make sure that the buffer holds something else until then.
    for (int fault = 0; fault < 2; fault++) {
        memset(vela_gpu_side(4 * n).contents, 0x55, 4 * n);
        point("save")->fail = 1;
        CHECK(run("update", 2, n, fault ? (int64_t)n - 1 : NEVER, &one, 1) == (fault ? FAULTED : DONE));
        CHECK(!point("save")->fail && !wrong(a, 2, n, 1, !fault));
        fill(a, 2, n, 1);
    }
    CHECK(run("update", 2, n, NEVER, &one, 1) == DONE);
    CHECK(!wrong(a, 2, n, 1, true));
    struct vela_gpu_array many[VELA_GPU_ARRAYS + 1] = { both[0] };
    CHECK(run("map", 2, n, NEVER, many, VELA_GPU_ARRAYS + 1) == REFUSED);
    both[0].count = UINT64_MAX / 2;
    CHECK(run("map", 2, n, NEVER, both, 2) == REFUSED);
}

// Literals live beside machine code, here in the page of this function.
static const uint32_t literal[WRAPPED] = { 7, 8, 9 };
static void literals(void) {
    uint32_t *b = mapped(WRAPPED, 2);
    struct vela_gpu_array both[] = { array(literal, WRAPPED, ROLE(READ, 2)),
                                     array(b, WRAPPED, ROLE(WRITE, 2)) };
    for (int round = 0; round < 3; round++) CHECK(run("map", 2, WRAPPED, NEVER, both, 2) == DONE);
    CHECK(use.zero_copy == 1 && b[0] == 22 && b[2] == 28 && b[3] == 1);
}

// An idle side buffer belongs to the system. Losing its pages between two
// calls changes nothing, and a small one is simply kept.
static void pressure(void) {
    size_t n = 5 << 20;
    uint32_t *a = mapped(n, 2);
    struct vela_gpu_array one = array(a, n, ROLE(READ_WRITE, 2));
    for (int round = 0; round < 6; round++) {
        fill(a, 2, n, 1);
        CHECK(run("update", 2, n, (int64_t)n - 1, &one, 1) == FAULTED);
        CHECK(!wrong(a, 2, n, 1, false));
        id<MTLBuffer> side = vela_gpu_side(1);
        CHECK(side.length >= 4 * n);
        vela_gpu_buffers_end();
        CHECK([side setPurgeableState:MTLPurgeableStateEmpty] == MTLPurgeableStateVolatile);
        if (round == 2) usleep(2500000); // by now the device has let go of the pages
    }
    vela_gpu_memory_unmap(0, UINT64_MAX);
    one.count = COPIED;
    fill(a, 2, n, 1);
    CHECK(run("update", 2, COPIED, NEVER, &one, 1) == DONE);
    CHECK(!wrong(a, 2, COPIED, 1, true));
}

static size_t resident(void) {
    static char pages[ARENA / 4096];
    uint64_t size = (uint64_t)getpagesize(), start = ((uint64_t)&arena + size - 1) / size * size;
    CHECK(!mincore((void *)start, ARENA - size, pages));
    size_t count = 0;
    for (size_t i = 0; i < ARENA / size - 1; i++) count += pages[i] & 1;
    return count * size;
}

// A small program keeps its small arena.
static void footprint(void) {
    uint64_t *a = arena_array(WRAPPED, 3), *b = arena_array(WRAPPED, 3);
    fill(a, 3, WRAPPED, 1);
    struct vela_gpu_array both[] = { array(a, WRAPPED, ROLE(READ, 3)), array(b, WRAPPED, ROLE(WRITE, 3)) };
    CHECK(run("map", 3, WRAPPED, NEVER, both, 2) == DONE);
    CHECK(use.zero_copy == 2 && resident() < arena_used + (128 << 10));
}

static uint64_t process_bytes(void) {
    task_vm_info_data_t info;
    mach_msg_type_number_t count = TASK_VM_INFO_COUNT;
    CHECK(!task_info(mach_task_self(), TASK_VM_INFO, (task_info_t)&info, &count));
    return info.phys_footprint;
}

// Many arrays of changing sizes, with faults, collections and unmapping.
static void leaks(void) {
    uint64_t state = 1, footprint = 0, device_bytes = device.currentAllocatedSize;
    for (int round = 0; round < 3000; round++) {
        state = state * 6364136223846793005u + 1442695040888963407u;
        size_t n = 1 + (state >> 40) % (round % 7 ? 60000 : 600000);
        if (arena_used + 8 * n + 64 > 16 << 20) arena_used = 0;
        bool large = state >> 63;
        uint32_t *a = large ? mapped(n, 2) : arena_array(n, 2);
        a[0] = 5;
        a[n - 1] = 6;
        struct vela_gpu_array one = array(a, n, ROLE(READ_WRITE, 2));
        bool fault = state >> 62 & 1;
        CHECK(run("update", 2, n, fault ? (int64_t)n / 2 : NEVER, &one, 1) == (fault ? FAULTED : DONE));
        CHECK(a[n - 1] == (fault ? 6 : 19));
        if (large) unmap(a, 4 * n, true);
        if (round == 1000) footprint = process_bytes();
    }
    CHECK(point("wrap")->seen > 64);
    CHECK(process_bytes() < footprint + (16 << 20));
    // Without wrappers only the side buffer and some caches of Metal remain.
    vela_gpu_memory_unmap(0, UINT64_MAX);
    CHECK(device.currentAllocatedSize < device_bytes + (8 << 20));
}

// Large overlapping views may not use up the device's working set.
static void sliding(void) {
    size_t n = 1 << 30, step = 1 << 20;
    uint8_t *a = mapped(n + 200 * step, 0);
    for (size_t i = 0; i < 200; i++) @autoreleasepool {
        struct vela_gpu_array one = array(a + i * step, n, ROLE(READ, 0));
        struct vela_gpu_slot slot;
        CHECK(vela_gpu_memory_bind(&one, 1, &slot, &use) && use.zero_copy == 1);
        vela_gpu_memory_rollback();
        CHECK(device.currentAllocatedSize <= device.recommendedMaxWorkingSetSize);
    }
}

// A worker process gets its own pages. The parent's wrappers stay valid.
static void forked(void) {
    size_t n = WRAPPED;
    uint32_t *a = mapped(n, 2), *b = mapped(n, 2);
    struct vela_gpu_array both[] = { array(a, n, ROLE(READ, 2)), array(b, n, ROLE(WRITE, 2)) };
    for (uint64_t round = 0; round < 5; round++) {
        fill(a, 2, n, round);
        CHECK(run("map", 2, n, NEVER, both, 2) == DONE);
        int ready[2], status;
        CHECK(!pipe(ready));
        pid_t child = fork();
        CHECK(child >= 0);
        if (!child) {
            char byte;
            bool early = read(ready[0], &byte, 1) != 1;
            _exit(early || wrong(a, 2, n, round, false) || wrong(b, 2, n, round, true));
        }
        fill(a, 2, n, round + 50);
        CHECK(run("map", 2, n, NEVER, both, 2) == DONE);
        CHECK(!wrong(b, 2, n, round + 50, true));
        CHECK(write(ready[1], "x", 1) == 1);
        CHECK(waitpid(child, &status, 0) == child && status == 0);
        close(ready[0]);
        close(ready[1]);
    }
    CHECK(point("wrap")->seen == 2);
}

static void announced(void) { remapped(true); }
static void unannounced(void) { remapped(false); }

int main(int argc, char **argv) {
    static const struct { const char *name; void (*run)(void); } cases[] = {
        { "unaligned", unaligned }, { "partial", partial }, { "sizes", sizes }, { "overlapping", overlapping },
        { "reuse", reuse }, { "eviction", eviction }, { "announced", announced }, { "unannounced", unannounced },
        { "rollback", rollback }, { "limit", limit }, { "replay", replay }, { "failures", failures },
        { "literals", literals }, { "pressure", pressure }, { "footprint", footprint }, { "leaks", leaks },
        { "sliding", sliding }, { "forked", forked },
    };
    for (size_t i = 0; argc == 2 && i < sizeof cases / sizeof *cases; i++)
        if (!strcmp(argv[1], cases[i].name)) {
            setup();
            cases[i].run();
            return 0;
        }
    fprintf(stderr, "unknown case\n");
    return 2;
}
