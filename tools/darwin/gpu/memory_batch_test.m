// Cases for batches in memory.m. The first argument names one of them.
#import "memory_test.h"

// Sizes on either side of the copy limit and of the limit for the CPU's own
// snapshot, which counts all written arrays together.
static const size_t lengths[] = { 1000, 300000, 2 << 20 };

static __strong id<MTLBuffer> fault;
static __strong NSMutableArray<id<MTLCommandBuffer>> *sent;
static __strong id<MTLCommandBuffer> recording;

static void begin(void) {
    fault = [device newBufferWithLength:16 options:MTLResourceStorageModeShared];
    sent = [NSMutableArray new];
    recording = nil;
}

static void submit(void) {
    if (!recording) return;
    [recording commit];
    [sent addObject:recording];
    recording = nil;
}

// Record one kernel over every element of its arrays.
static bool record(const char *name, size_t n, int64_t fault_at, const struct vela_gpu_array *arrays, size_t count) {
    struct vela_gpu_slot slots[VELA_GPU_ARRAYS];
    if (!vela_gpu_memory_find(arrays, count, slots)) return false;
    if (!recording) {
        recording = [queue commandBufferWithUnretainedReferences]; // as in bridge.m
        vela_gpu_memory_encode(recording);
    }
    uint64_t words[2] = { n, (uint64_t)fault_at };
    id<MTLComputeCommandEncoder> encoder = [recording computeCommandEncoder];
    [encoder setComputePipelineState:pipeline(name, 2)];
    [encoder setBytes:words length:sizeof words atIndex:0];
    [encoder setBuffer:fault offset:0 atIndex:1];
    for (size_t i = 0; i < count; i++)
        [encoder setBuffer:slots[i].buffer offset:slots[i].offset atIndex:2 + i];
    [encoder dispatchThreads:MTLSizeMake(n, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    [encoder endEncoding];
    return true;
}

static bool finished(void) {
    submit();
    for (id<MTLCommandBuffer> commands in sent) {
        [commands waitUntilCompleted];
        CHECK(commands.status == MTLCommandBufferStatusCompleted);
    }
    return !*(uint32_t *)fault.contents;
}

// Each step reads what the one before it wrote, across command buffers.
// c is stored to and never read.
struct world { uint32_t *a, *b, *c; size_t n; };

static struct world world(size_t n) {
    arena_used = 0;
    struct world w = { mapped(n, 2), arena_array(n, 2), arena_array(n, 2), n };
    fill(w.a, 2, n, 1);
    fill(w.b, 2, n, 2);
    fill(w.c, 2, n, 3);
    return w;
}

static bool open_world(const struct world *w) {
    struct vela_gpu_array all[] = { array(w->a, w->n, ROLE(READ_WRITE, 2)), array(w->b, w->n, ROLE(READ_WRITE, 2)),
                                    array(w->c, w->n, ROLE(WRITE, 2)) };
    begin();
    return vela_gpu_memory_begin(all, 3, &use);
}

static void step(const struct world *w, size_t s, size_t fault_step) {
    size_t n = w->n;
    struct vela_gpu_array forth[] = { array(w->a, n, ROLE(READ, 2)), array(w->b, n, ROLE(WRITE, 2)) };
    struct vela_gpu_array back[] = { array(w->b, n, ROLE(READ, 2)), array(w->a, n, ROLE(WRITE, 2)) };
    struct vela_gpu_array out[] = { array(w->b, n, ROLE(READ, 2)), array(w->c, n, ROLE(WRITE, 2)) };
    CHECK(record("map", n, NEVER, forth, 2));
    CHECK(record("map", n, s == fault_step ? (int64_t)n / 2 : NEVER, back, 2));
    if (s % 3 == 1) submit(); // in the middle of a step
    CHECK(record("map", n, NEVER, out, 2));
}

static void unchanged(const struct world *w) {
    for (size_t i = 0; i < w->n; i++)
        CHECK(w->a[i] == pattern(2, 1, i) && w->b[i] == pattern(2, 2, i) && w->c[i] == pattern(2, 3, i));
}

static void steps(void) {
    size_t counts[] = { 1, 2, 3, 100 };
    for (size_t k = 0; k < 3; k++)
        for (size_t t = 0; t < 4; t++) {
            struct world w = world(lengths[k]);
            CHECK(open_world(&w));
            CHECK(use.zero_copy == (k ? 3 : 0) && use.copied_bytes == 12 * w.n);
            for (size_t s = 0; s < counts[t]; s++) step(&w, s, SIZE_MAX);
            CHECK(finished());
            vela_gpu_memory_commit();
            for (size_t i = 0; i < w.n; i++) {
                uint32_t a = (uint32_t)pattern(2, 1, i), b = 0;
                for (size_t s = 0; s < counts[t]; s++) {
                    b = a * 3 + 1;
                    a = b * 3 + 1;
                }
                CHECK(w.a[i] == a && w.b[i] == b && w.c[i] == a);
            }
            unmap(w.a, 4 * w.n, true);
        }
}

// A fault in the first, a middle or the last step, and a program that gives
// up although every kernel was fine.
static void rollback(void) {
    size_t faults[] = { 0, 5, 9, SIZE_MAX };
    for (size_t k = 0; k < 3; k++)
        for (size_t f = 0; f < 4; f++) {
            struct world w = world(lengths[k]);
            CHECK(open_world(&w));
            for (size_t s = 0; s < 10; s++) step(&w, s, faults[f]);
            CHECK(finished() == (faults[f] == SIZE_MAX));
            vela_gpu_memory_rollback();
            unchanged(&w);
            // Nothing recorded at all, then a batch that works.
            CHECK(open_world(&w));
            vela_gpu_memory_rollback();
            unchanged(&w);
            CHECK(open_world(&w));
            step(&w, 0, SIZE_MAX);
            CHECK(finished());
            vela_gpu_memory_commit();
            CHECK(w.a[9] == w.c[9] && w.a[9] == w.b[9] * 3 + 1);
            unmap(w.a, 4 * w.n, true);
        }
}

// Only parts of the arrays from begin, with no more access, have a slot.
static void find(void) {
    for (size_t k = 0; k < 2; k++) {
        size_t n = k ? ((80 << 14) - HEADER) / 4 : 1000; // the larger one ends with its page
        uint32_t *a = mapped(n, 2), *b = mapped(n, 2);
        struct vela_gpu_array all[] = { array(a, n, ROLE(READ, 2)), array(b, n, ROLE(READ_WRITE, 2)),
                                        array(b + n, 0, ROLE(WRITE, 2)) };
        struct vela_gpu_slot whole[3], part;
        begin();
        CHECK(vela_gpu_memory_begin(all, 3, &use) && vela_gpu_memory_find(all, 3, whole));
        struct vela_gpu_array one = array(a + 3, n - 3, ROLE(READ, 2));
        CHECK(vela_gpu_memory_find(&one, 1, &part));
        CHECK(part.buffer == whole[0].buffer && part.offset == whole[0].offset + 12);
        one = array(a + 3, n - 2, ROLE(READ, 2));
        CHECK(!vela_gpu_memory_find(&one, 1, &part));
        one = array(a - 1, 1, ROLE(READ, 2));
        CHECK(!vela_gpu_memory_find(&one, 1, &part));
        one = array(a, n, ROLE(READ_WRITE, 2));
        CHECK(!vela_gpu_memory_find(&one, 1, &part));
        one = array(a + n, 0, ROLE(READ, 2));
        CHECK(vela_gpu_memory_find(&one, 1, &part) && part.offset < part.buffer.length);
        one = array(b, n, ROLE(WRITE, 2));
        CHECK(vela_gpu_memory_find(&one, 1, &part) && part.offset == whole[1].offset);
        one.count = UINT64_C(1) << 62; // the size in bytes wraps to zero
        CHECK(!vela_gpu_memory_find(&one, 1, &part));
        vela_gpu_memory_rollback();
        CHECK(!vela_gpu_memory_find(all, 1, &part));
        unmap(a, 4 * n, true);
        unmap(b, 4 * n, true);
    }
}

// The second command buffer changes an array that the first does not use. It
// must wait until the CPU has saved that array in place of the device.
static void proof(void) {
    size_t n = 4 << 20;
    uint32_t *a = mapped(n, 2), *b = mapped(n, 2);
    struct vela_gpu_array all[] = { array(a, n, ROLE(READ_WRITE, 2)), array(b, n, ROLE(READ_WRITE, 2)) };
    for (int round = 0; round < 10; round++) {
        fill(a, 2, n, 1);
        fill(b, 2, n, 2);
        memset(vela_gpu_side(8 * n).contents, 0x55, 8 * n);
        point("save")->fail = 1;
        begin();
        CHECK(vela_gpu_memory_begin(all, 2, &use));
        CHECK(record("update", 64, NEVER, &all[0], 1));
        submit();
        CHECK(record("update", n, NEVER, &all[1], 1));
        CHECK(finished() && b[7] != pattern(2, 2, 7));
        vela_gpu_memory_rollback();
        for (size_t i = 0; i < n; i++) CHECK(a[i] == pattern(2, 1, i) && b[i] == pattern(2, 2, i));
    }
}

// The program breaks the contract and frees an array inside a batch. The
// device finishes, and nobody writes to the address afterwards.
static void vanished(void) {
    for (size_t k = 0; k < 3; k++)
        for (int commit = 0; commit < 2; commit++) {
            struct world w = world(lengths[k]);
            CHECK(open_world(&w));
            for (size_t s = 0; s < 10; s++) step(&w, s, SIZE_MAX);
            submit();
            unmap(w.a, 4 * w.n, true);
            struct vela_gpu_array gone = array(w.a, w.n, ROLE(READ, 2));
            struct vela_gpu_slot slot;
            CHECK(!vela_gpu_memory_find(&gone, 1, &slot));
            CHECK(finished());
            if (commit) vela_gpu_memory_commit();
            else vela_gpu_memory_rollback();
            for (size_t i = 0; i < w.n && !commit; i++) CHECK(w.b[i] == pattern(2, 2, i));
            // The address gets new pages, and the next batch must see them.
            w.a = mapped_at((uint8_t *)w.a - HEADER, w.n, 2);
            fill(w.a, 2, w.n, 7);
            CHECK(open_world(&w));
            step(&w, 0, SIZE_MAX);
            CHECK(finished());
            vela_gpu_memory_commit();
            CHECK(w.b[5] == (uint32_t)pattern(2, 7, 5) * 3 + 1);
            unmap(w.a, 4 * w.n, true);
        }
}

static void refused(void) {
    struct world w = world(300000);
    point("snapshot")->fail = 3; // also an array that is only stored to
    CHECK(!open_world(&w));
    struct vela_gpu_array many[VELA_GPU_BATCH_ARRAYS + 1];
    for (size_t i = 0; i <= VELA_GPU_BATCH_ARRAYS; i++) many[i] = array(w.a + i * 20000 % 280000, 20000, ROLE(READ, 2));
    CHECK(!vela_gpu_memory_begin(many, VELA_GPU_BATCH_ARRAYS + 1, &use));
    CHECK(vela_gpu_memory_begin(many, VELA_GPU_BATCH_ARRAYS, &use) && use.zero_copy == VELA_GPU_BATCH_ARRAYS);
    vela_gpu_memory_rollback();
    many[1] = array(w.a + 10, 20000, ROLE(WRITE, 2));
    CHECK(!vela_gpu_memory_begin(many, 2, &use));
    unchanged(&w);
}

int main(int argc, char **argv) {
    static const struct { const char *name; void (*run)(void); } cases[] = {
        { "steps", steps }, { "rollback", rollback }, { "find", find },
        { "proof", proof }, { "vanished", vanished }, { "refused", refused },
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
