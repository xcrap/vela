// Times one in-place loop with its snapshot made by the CPU or by the device.
// snapshot_cost.py starts it, asks for each sample and reads the clock.
#import "memory_test.h"
#include <time.h>
#include <unistd.h>

extern size_t vela_gpu_device_snapshot; // in memory.m, in this build only

enum { SIZES = 32 };
static struct { uint32_t *array; size_t count, rounds; } tried[SIZES];

static uint64_t now(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW); }

// Keep the device busy until its clock has gone up. Commands must be waiting
// all the time, because a short gap after each one keeps the clock low.
static void heat(void) {
    enum { N = 8 << 20, WAITING = 4 };
    static __strong id<MTLBuffer> from, to, fault;
    if (!from) {
        from = [device newBufferWithLength:4 * N options:MTLResourceStorageModePrivate];
        to = [device newBufferWithLength:4 * N options:MTLResourceStorageModePrivate];
        fault = [device newBufferWithLength:16 options:MTLResourceStorageModeShared];
        CHECK(from && to && fault);
    }
    uint64_t words[2] = { N, UINT64_MAX };
    dispatch_semaphore_t room = dispatch_semaphore_create(WAITING);
    for (uint64_t end = now() + 300000000; now() < end;) {
        @autoreleasepool {
            dispatch_semaphore_wait(room, DISPATCH_TIME_FOREVER);
            id<MTLCommandBuffer> commands = [queue commandBuffer];
            id<MTLComputeCommandEncoder> encoder = [commands computeCommandEncoder];
            [encoder setComputePipelineState:pipeline("map", 2)];
            [encoder setBytes:words length:sizeof words atIndex:0];
            [encoder setBuffer:fault offset:0 atIndex:1];
            [encoder setBuffer:from offset:0 atIndex:2];
            [encoder setBuffer:to offset:0 atIndex:3];
            [encoder dispatchThreads:MTLSizeMake(N, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
            [encoder endEncoding];
            [commands addCompletedHandler:^(id<MTLCommandBuffer> done) {
                (void)done;
                dispatch_semaphore_signal(room);
            }];
            [commands commit];
        }
    }
    for (int i = 0; i < WAITING; i++) dispatch_semaphore_wait(room, DISPATCH_TIME_FOREVER);
    for (int i = 0; i < WAITING; i++) dispatch_semaphore_signal(room);
}

int main(int argc, char **argv) {
    CHECK(argc == 2);
    bool warm = !strcmp(argv[1], "warm");
    setup();
    char line[64];
    for (;;) {
        // A program that runs a single loop finds the device asleep.
        if (warm) heat();
        else usleep(600000);
        puts("ready");
        fflush(stdout);
        size_t bytes, k = 0;
        int by_device;
        if (!fgets(line, sizeof line, stdin) || sscanf(line, "%zu %d", &bytes, &by_device) != 2) break;
        size_t n = bytes / 4;
        while (k < SIZES && tried[k].count && tried[k].count != n) k++;
        CHECK(k < SIZES);
        if (!tried[k].count) {
            // The first use makes the pages and the wrapper, so it is no sample.
            tried[k].count = n;
            tried[k].array = mapped(n, 2);
            fill(tried[k].array, 2, n, 3);
            puts("new");
            fflush(stdout);
        } else {
            puts("known");
            fflush(stdout);
        }
        vela_gpu_device_snapshot = by_device ? 0 : SIZE_MAX;
        struct vela_gpu_array one = array(tried[k].array, n, ROLE(READ_WRITE, 2));
        uint64_t began = now();
        CHECK(run("update", 2, n, NEVER, &one, 1) == DONE);
        uint64_t wall = now() - began;
        tried[k].rounds++;
        uint64_t want = pattern(2, 3, n - 1);
        for (size_t i = 0; i < tried[k].rounds; i++) want = narrow(2, want * 3 + 1);
        CHECK(use.zero_copy == 1 && tried[k].array[n - 1] == want);
        printf("%llu\n", wall);
        fflush(stdout);
    }
    return 0;
}
