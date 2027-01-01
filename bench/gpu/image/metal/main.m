// The hand-written Metal reference for bench/gpu/run.py. SIZE is the width and
// the height of the image. It shows what the device can do with the algorithms
// of examples/gpu/image/pixels.vel when the arrays already live in shared
// buffers and no check can fail.
//
// The device, library and pipelines are created inside the first repetition, as
// in a Vela program, so the first sample is the cold time.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

// left and top below must round twice, as in the other languages. Clang fuses
// a - b * c by default.
#pragma STDC FP_CONTRACT OFF

static NSString *const source = @R"metal(
#include <metal_stdlib>
#pragma METAL fp contract(off)
using namespace metal;

struct Shape { uint width, height, count, limit; float left, top, scale; int first, second; };

static uint4 unpacked(uint p) { return uint4(p, p >> 8, p >> 16, p >> 24) & 255; }
static uint packed(uint4 c) { return c.x | c.y << 8 | c.z << 16 | c.w << 24; }

kernel void bench_premultiply(device const uint *in [[buffer(0)]], device uint *out [[buffer(1)]],
                              uint i [[thread_position_in_grid]]) {
    uint4 c = unpacked(in[i]);
    out[i] = packed(uint4((c.xyz * c.w + 127) / 255, c.w));
}

kernel void bench_grayscale(device const uint *in [[buffer(0)]], device uint *out [[buffer(1)]],
                            uint i [[thread_position_in_grid]]) {
    uint4 c = unpacked(in[i]);
    uint y = (c.x * 77 + c.y * 150 + c.z * 29 + 128) >> 8;
    out[i] = packed(uint4(y, y, y, c.w));
}

kernel void bench_adjust(device const uint *in [[buffer(0)]], device uint *out [[buffer(1)]],
                         constant Shape &s [[buffer(4)]], uint i [[thread_position_in_grid]]) {
    uint4 c = unpacked(in[i]);
    int3 v = (int3(c.xyz) - 128) * s.second / 256 + 128 + s.first;
    out[i] = packed(uint4(uint3(clamp(v, 0, 255)), c.w));
}

kernel void bench_over(device const uint *top [[buffer(0)]], device uint *out [[buffer(1)]],
                       device const uint *bottom [[buffer(2)]], uint i [[thread_position_in_grid]]) {
    uint4 t = unpacked(top[i]), b = unpacked(bottom[i]);
    out[i] = packed(min(t + (b * (255 - t.w) + 127) / 255, uint4(255)));
}

kernel void bench_rows(device const uint *in [[buffer(0)]], device uint *out [[buffer(1)]],
                       constant uint *weights [[buffer(3)]], constant Shape &s [[buffer(4)]],
                       uint2 at [[thread_position_in_grid]]) {
    uint4 sum = 32768;
    for (int k = -4; k <= 4; k++)
        sum += unpacked(in[at.y * s.width + uint(clamp(int(at.x) + k, 0, int(s.width) - 1))]) * weights[k + 4];
    out[at.y * s.width + at.x] = packed(sum >> 16);
}

kernel void bench_columns(device const uint *in [[buffer(0)]], device uint *out [[buffer(1)]],
                          constant uint *weights [[buffer(3)]], constant Shape &s [[buffer(4)]],
                          uint2 at [[thread_position_in_grid]]) {
    uint4 sum = 32768;
    for (int k = -4; k <= 4; k++)
        sum += unpacked(in[uint(clamp(int(at.y) + k, 0, int(s.height) - 1)) * s.width + at.x]) * weights[k + 4];
    out[at.y * s.width + at.x] = packed(sum >> 16);
}

kernel void bench_sobel(device const uchar *in [[buffer(0)]], device uchar *out [[buffer(1)]],
                        constant Shape &s [[buffer(4)]], uint2 at [[thread_position_in_grid]]) {
    uint x = at.x, y = at.y, w = s.width;
    uint l = x ? x - 1 : 0, r = min(x + 1, w - 1);
    uint a = (y ? y - 1 : 0) * w, h = y * w, b = min(y + 1, s.height - 1) * w;
    int nw = in[a + l], n = in[a + x], ne = in[a + r], e = in[h + r], o = in[h + l];
    int sw = in[b + l], d = in[b + x], se = in[b + r];
    int across = ne + 2 * e + se - nw - 2 * o - sw, down = sw + 2 * d + se - nw - 2 * n - ne;
    out[h + x] = uchar(min(abs(across) + abs(down), 255));
}

kernel void bench_convolve(device const uint *in [[buffer(0)]], device uint *out [[buffer(1)]],
                           constant int *weights [[buffer(3)]], constant Shape &s [[buffer(4)]],
                           uint2 at [[thread_position_in_grid]]) {
    int3 sum = 0;
    int2 last = int2(s.width, s.height) - 1;
    for (int j = 0; j < 5; j++) {
        uint row = uint(clamp(int(at.y) + j - 2, 0, last.y)) * s.width;
        for (int i = 0; i < 5; i++)
            sum += int3(unpacked(in[row + uint(clamp(int(at.x) + i - 2, 0, last.x))]).xyz) * weights[j * 5 + i];
    }
    uint3 c = uint3(clamp(sum / s.first + s.second, 0, 255));
    uint n = at.y * s.width + at.x;
    out[n] = packed(uint4(c, in[n] >> 24));
}

kernel void bench_mandelbrot(device uint *out [[buffer(1)]], constant Shape &s [[buffer(4)]],
                             uint2 at [[thread_position_in_grid]]) {
    float cx = s.left + float(at.x) * s.scale, cy = s.top + float(at.y) * s.scale, x = 0, y = 0;
    uint n = 0;
    for (; n < s.limit; n++) {
        float xx = x * x, yy = y * y;
        if (xx + yy > 4.0f) break;
        y = 2.0f * x * y + cy;
        x = xx - yy + cx;
    }
    uint4 c = n == s.limit ? uint4(0, 0, 0, 255) : uint4(uint3(n * 9, n * 5 + 40, n * 3 + 90) & 255, 255);
    out[at.y * s.width + at.x] = packed(c);
}
)metal";

typedef struct { uint32_t width, height, count, limit; float left, top, scale; int32_t first, second; } Shape;

static id<MTLDevice> device;
static id<MTLCommandQueue> queue;
static id<MTLComputePipelineState> pipelines[5];

static void stop(const char *message) {
    fprintf(stderr, "%s\n", message);
    exit(1);
}

static uint64_t nanos(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW); }

static void setup(NSArray<NSString *> *names) {
    queue = [device newCommandQueue];
    MTLCompileOptions *options = [MTLCompileOptions new];
    options.mathMode = MTLMathModeSafe;
    NSError *error = nil;
    id<MTLLibrary> library = [device newLibraryWithSource:source options:options error:&error];
    if (!library) stop(error.localizedDescription.UTF8String);
    for (NSUInteger i = 0; i < names.count; i++) {
        pipelines[i] = [device newComputePipelineStateWithFunction:[library newFunctionWithName:names[i]] error:&error];
        if (!pipelines[i]) stop(error.localizedDescription.UTF8String);
    }
}

static uint32_t mixed(uint32_t x, uint32_t y, uint32_t seed) {
    uint32_t h = x * 73856093u ^ y * 19349663u ^ seed;
    h = (h ^ h >> 15) * 2246822519u;
    h = (h ^ h >> 13) * 3266489917u;
    return h ^ h >> 16;
}

static void card(uint32_t *out, uint32_t side, uint32_t seed) {
    for (uint32_t y = 0; y < side; y++)
        for (uint32_t x = 0; x < side; x++) {
            uint32_t noise = mixed(x, y, seed), r = x * 240 / side, g = y * 240 / side, b = ((x + y) & 127) + 64;
            int dx = (int)(x & 63) - 32, dy = (int)(y & 63) - 32;
            if (dx * dx + dy * dy < 500) r = 240 - r, b = 20;
            uint32_t a = (x / 64 + y / 64) % 3 ? 255 : noise >> 24;
            r += noise & 15, g += noise >> 4 & 15, b += noise >> 8 & 15;
            out[y * side + x] = r | g << 8 | b << 16 | a << 24;
        }
}

static void premultiply(uint32_t *p, uint32_t count) {
    for (uint32_t i = 0; i < count; i++) {
        uint32_t a = p[i] >> 24, out = a << 24;
        for (int s = 0; s < 24; s += 8) out |= ((p[i] >> s & 255) * a + 127) / 255 << s;
        p[i] = out;
    }
}

// One command buffer per frame with all five stages. The CPU folds a frame while
// the device already works on the next ones, so there is an output for each.
enum { FLIGHT = 3 };

static id<MTLCommandBuffer> frame(Shape shape, const uint32_t *weights, id<MTLBuffer> card, id<MTLBuffer> top,
                                  id<MTLBuffer> out, id<MTLBuffer> const *work) {
    id<MTLBuffer> steps[5][2] = {{card, work[0]}, {work[0], work[1]}, {work[1], work[0]}, {work[0], work[1]}, {top, out}};
    id<MTLCommandBuffer> command = [queue commandBuffer];
    id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
    [encoder setBuffer:work[1] offset:0 atIndex:2];
    [encoder setBytes:weights length:9 * sizeof *weights atIndex:3];
    [encoder setBytes:&shape length:sizeof shape atIndex:4];
    for (int s = 0; s < 5; s++) {
        id<MTLComputePipelineState> pipeline = pipelines[s];
        [encoder setComputePipelineState:pipeline];
        [encoder setBuffer:steps[s][0] offset:0 atIndex:0];
        [encoder setBuffer:steps[s][1] offset:0 atIndex:1];
        BOOL rows = s == 1 || s == 2;
        [encoder dispatchThreads:rows ? MTLSizeMake(shape.width, shape.height, 1) : MTLSizeMake(shape.count, 1, 1)
           threadsPerThreadgroup:rows ? MTLSizeMake(pipeline.threadExecutionWidth, 8, 1)
                                      : MTLSizeMake(pipeline.maxTotalThreadsPerThreadgroup, 1, 1)];
    }
    [encoder endEncoding];
    [command commit];
    return command;
}

static void pipeline(long frames, long side, long reps) {
    uint32_t count = (uint32_t)(side * side);
    Shape shape = {(uint32_t)side, (uint32_t)side, count, 0, 0, 0, 0, 0, 320};
    const uint32_t weights[9] = {256, 2048, 7168, 14336, 17920, 14336, 7168, 2048, 256};
    size_t length = count * 4ul, page = 16384, mapped = (length + page - 1) / page * page;
    void *memory[2 + FLIGHT];
    for (int i = 0; i < 2 + FLIGHT; i++) {
        if (posix_memalign(&memory[i], page, mapped)) stop("out of memory");
        memset(memory[i], 0, mapped);
    }
    card(memory[0], (uint32_t)side, 7);
    card(memory[1], (uint32_t)side, 11);
    premultiply(memory[1], count);
    id<MTLBuffer> shared[2 + FLIGHT], work[2];
    uint64_t h = 0;
    for (long r = 0; r < reps; r++) {
        puts("begin");
        uint64_t start = nanos();
        if (!device) {
            // Like the Vela bridge. The default device would ask the window server first.
            device = MTLCopyAllDevices().firstObject;
            if (!device) stop("no Metal device");
            setup(@[@"bench_adjust", @"bench_rows", @"bench_columns", @"bench_premultiply", @"bench_over"]);
            for (int i = 0; i < 2 + FLIGHT; i++)
                shared[i] = [device newBufferWithBytesNoCopy:memory[i] length:mapped
                                                     options:MTLResourceStorageModeShared deallocator:nil];
            for (int i = 0; i < 2; i++) work[i] = [device newBufferWithLength:mapped options:MTLResourceStorageModePrivate];
        }
        h = 14695981039346656037ull;
        id<MTLCommandBuffer> flight[FLIGHT] = {nil};
        uint64_t sent[FLIGHT] = {0};
        for (long f = 0; f < frames + FLIGHT; f++) {
            @autoreleasepool {
                int slot = (int)(f % FLIGHT);
                if (flight[slot]) {
                    id<MTLCommandBuffer> command = flight[slot];
                    [command waitUntilCompleted];
                    if (command.status != MTLCommandBufferStatusCompleted) stop("command buffer failed");
                    fprintf(stderr, "metal: dispatch kernel=bench_over place=pipeline n=%u gpu_ns=%llu wall_ns=%llu zero_copy=3 copied_bytes=0\n",
                            count, (unsigned long long)((command.GPUEndTime - command.GPUStartTime) * 1e9), nanos() - sent[slot]);
                    const uint32_t *out = memory[2 + slot];
                    for (uint32_t i = 0; i < count; i += 16) h = (h ^ out[i]) * 1099511628211ull;
                    flight[slot] = nil;
                }
                if (f < frames) {
                    shape.first = (int32_t)(f % 32) - 16;
                    sent[slot] = nanos();
                    flight[slot] = frame(shape, weights, shared[0], shared[1], shared[2 + slot], work);
                }
            }
        }
        printf("sample %llu\n", nanos() - start);
    }
    printf("checksum %llu\n", h);
}

int main(int argc, char **argv) {
    @autoreleasepool {
        setvbuf(stdout, NULL, _IOLBF, 0);
        if (argc != 4) stop("usage: WORKLOAD SIZE REPS");
        NSString *name = @(argv[1]);
        long side = atol(argv[2]), reps = atol(argv[3]);
        if (side < 1 || side > 4095 || reps < 1) stop("usage: WORKLOAD SIZE REPS");
        if ([name hasPrefix:@"pipeline:"]) {
            long frames = atol(argv[1] + 9);
            if (frames < 1) stop("usage: WORKLOAD SIZE REPS");
            return pipeline(frames, side, reps), 0;
        }
        NSDictionary<NSString *, NSArray<NSString *> *> *kernels = @{
            @"premultiply": @[@"bench_premultiply"], @"grayscale": @[@"bench_grayscale"],
            @"adjust": @[@"bench_adjust"], @"over": @[@"bench_over"],
            @"blur": @[@"bench_rows", @"bench_columns"], @"sobel": @[@"bench_sobel"],
            @"convolve": @[@"bench_convolve"], @"mandelbrot": @[@"bench_mandelbrot"],
        };
        NSArray<NSString *> *names = kernels[name];
        if (!names) stop("unknown workload");
        BOOL flat = [@[@"premultiply", @"grayscale", @"adjust", @"over"] containsObject:name];
        BOOL bytes = [name isEqualToString:@"sobel"];
        uint32_t count = (uint32_t)(side * side);
        Shape shape = {(uint32_t)side, (uint32_t)side, count, 256, 0, 0, 0, 12, 320};

        // Only the buffers exist before the clock starts. Creating the device
        // belongs to the first repetition, so it is timed again there.
        uint32_t *image = malloc(count * 4ul), *other = malloc(count * 4ul);
        card(image, (uint32_t)side, 7);
        card(other, (uint32_t)side, 11);
        uint8_t *plane = malloc(count);
        for (uint32_t i = 0; i < count; i++) {
            uint32_t p = image[i];
            plane[i] = (uint8_t)(((p & 255) * 77 + (p >> 8 & 255) * 150 + (p >> 16 & 255) * 29 + 128) >> 8);
        }
        if ([name isEqualToString:@"over"]) premultiply(image, count), premultiply(other, count);
        uint32_t weights[25] = {256, 2048, 7168, 14336, 17920, 14336, 7168, 2048, 256};
        if ([name isEqualToString:@"convolve"]) {
            for (int k = 0; k < 25; k++) weights[k] = (uint32_t)(k * 7 % 11 - 4);
            shape.first = 25, shape.second = 16;
        }
        shape.scale = (float)(3.2 / (double)side);
        shape.left = -0.6f - (float)((double)side * 0.5) * shape.scale;
        shape.top = 0.0f - (float)((double)side * 0.5) * shape.scale;

        size_t length = bytes ? count : count * 4ul, page = 16384;
        size_t mapped = (length + page - 1) / page * page;
        void *in = NULL, *under = NULL, *between = NULL, *out = NULL;
        if (posix_memalign(&in, page, mapped) || posix_memalign(&under, page, mapped) ||
            posix_memalign(&between, page, mapped) || posix_memalign(&out, page, mapped)) stop("out of memory");
        memcpy(in, bytes ? (void *)plane : (void *)image, length);
        memcpy(under, other, bytes ? 0 : length);
        // Touch the outputs, as the zero filled arrays of the other languages.
        memset(between, 0, mapped);
        memset(out, 0, mapped);
        id<MTLBuffer> buffers[4];

        for (long r = 0; r < reps; r++) {
            @autoreleasepool {
                puts("begin");
                uint64_t start = nanos();
                if (!device) {
                    device = MTLCopyAllDevices().firstObject;
                    if (!device) stop("no Metal device");
                    setup(names);
                    void *all[4] = {in, out, under, between};
                    for (int i = 0; i < 4; i++)
                        buffers[i] = [device newBufferWithBytesNoCopy:all[i] length:mapped
                                                              options:MTLResourceStorageModeShared deallocator:nil];
                }
                id<MTLCommandBuffer> command = [queue commandBuffer];
                id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
                for (NSUInteger pass = 0; pass < names.count; pass++) {
                    BOOL two = names.count == 2;
                    [encoder setComputePipelineState:pipelines[pass]];
                    [encoder setBuffer:two && pass ? buffers[3] : buffers[0] offset:0 atIndex:0];
                    [encoder setBuffer:two && !pass ? buffers[3] : buffers[1] offset:0 atIndex:1];
                    [encoder setBuffer:buffers[2] offset:0 atIndex:2];
                    [encoder setBytes:weights length:sizeof weights atIndex:3];
                    [encoder setBytes:&shape length:sizeof shape atIndex:4];
                    NSUInteger wide = pipelines[pass].threadExecutionWidth;
                    if (flat)
                        [encoder dispatchThreads:MTLSizeMake(count, 1, 1)
                           threadsPerThreadgroup:MTLSizeMake(pipelines[pass].maxTotalThreadsPerThreadgroup, 1, 1)];
                    else
                        [encoder dispatchThreads:MTLSizeMake((NSUInteger)side, (NSUInteger)side, 1)
                           threadsPerThreadgroup:MTLSizeMake(wide, 8, 1)];
                }
                [encoder endEncoding];
                [command commit];
                [command waitUntilCompleted];
                uint64_t wall = nanos() - start;
                if (command.status != MTLCommandBufferStatusCompleted) stop("command buffer failed");
                fprintf(stderr, "metal: dispatch kernel=%s place=%s n=%u gpu_ns=%llu wall_ns=%llu zero_copy=%d copied_bytes=0\n",
                        names.lastObject.UTF8String, argv[1], count,
                        (unsigned long long)((command.GPUEndTime - command.GPUStartTime) * 1e9), wall,
                        name.length && [name isEqualToString:@"mandelbrot"] ? 1 : names.count == 2 || [name isEqualToString:@"over"] ? 3 : 2);
                printf("sample %llu\n", wall);
            }
        }
        uint64_t h = 14695981039346656037ull;
        for (uint32_t i = 0; i < count; i++)
            h = (h ^ (bytes ? ((uint8_t *)out)[i] : ((uint32_t *)out)[i])) * 1099511628211ull;
        printf("checksum %llu\n", h);
    }
    return 0;
}
