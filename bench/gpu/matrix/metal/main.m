// A hand-written Metal version of examples/gpu/matrix/linear.vel, as a reference
// for what the device can do. See ../../PROTOCOL.md for the arguments and output.
//
// The inputs are generated directly in shared buffers, so nothing is copied. The
// shaders do not check for subnormal numbers, NaN or bounds, which a compiler
// must do before it can promise the CPU's results.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

// Separate statements with contraction off keep each rounding step. A fused
// multiply-add would round once and change the last bit.
static const char *source =
"#include <metal_stdlib>\n"
"using namespace metal;\n"
"#pragma METAL fp contract(off)\n"
"kernel void bench_multiply(device const float *x [[buffer(0)]], device const float *y [[buffer(1)]],\n"
"    device float *out [[buffer(2)]], constant uint &n [[buffer(3)]], uint i [[thread_position_in_grid]]) {\n"
"    out[i] = x[i] * y[i];\n"
"}\n"
"kernel void bench_scaleAdd(device const float *x [[buffer(0)]], constant float &k [[buffer(1)]],\n"
"    device float *y [[buffer(2)]], constant uint &n [[buffer(3)]], uint i [[thread_position_in_grid]]) {\n"
"    float t = k * x[i];\n"
"    y[i] = t + y[i];\n"
"}\n"
"kernel void bench_timesVector(device const float *a [[buffer(0)]], device const float *x [[buffer(1)]],\n"
"    device float *out [[buffer(2)]], constant uint &n [[buffer(3)]], uint row [[thread_position_in_grid]]) {\n"
"    device const float *line = a + row * n;\n"
"    float sum = 0.0f;\n"
"    for (uint col = 0; col < n; col++) { float t = line[col] * x[col]; sum = sum + t; }\n"
"    out[row] = sum;\n"
"}\n"
"template <typename T> void product(device const T *a, device const T *b, device T *out, uint n, uint2 at) {\n"
"    device const T *line = a + at.y * n;\n"
"    T sum = T(0);\n"
"    for (uint k = 0; k < n; k++) { T t = line[k] * b[k * n + at.x]; sum = sum + t; }\n"
"    out[at.y * n + at.x] = sum;\n"
"}\n"
"kernel void bench_product(device const float *a [[buffer(0)]], device const float *b [[buffer(1)]],\n"
"    device float *out [[buffer(2)]], constant uint &n [[buffer(3)]], uint2 at [[thread_position_in_grid]]) {\n"
"    product(a, b, out, n, at);\n"
"}\n"
"kernel void bench_productWords(device const uint *a [[buffer(0)]], device const uint *b [[buffer(1)]],\n"
"    device uint *out [[buffer(2)]], constant uint &n [[buffer(3)]], uint2 at [[thread_position_in_grid]]) {\n"
"    product(a, b, out, n, at);\n"
"}\n"
"kernel void bench_transpose(device const float *a [[buffer(0)]], device float *out [[buffer(2)]],\n"
"    constant uint &n [[buffer(3)]], uint2 at [[thread_position_in_grid]]) {\n"
"    out[at.y * n + at.x] = a[at.x * n + at.y];\n"
"}\n";

static uint64_t now(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW); }

static void stop(NSString *why) {
    fprintf(stderr, "metal: %s\n", why.UTF8String);
    exit(1);
}

static uint64_t draw(uint64_t *state) {
    *state = *state * 6364136223846793005u + 1442695040888963407u;
    return *state;
}

static id<MTLBuffer> buffer(id<MTLDevice> device, size_t n) {
    id<MTLBuffer> made = [device newBufferWithLength:n ? n * 4 : 4 options:MTLResourceStorageModeShared];
    if (!made) stop(@"no buffer");
    return made;
}

static id<MTLBuffer> numbers(id<MTLDevice> device, uint64_t seed, size_t n) {
    id<MTLBuffer> made = buffer(device, n);
    float *p = made.contents;
    for (size_t i = 0; i < n; i++) p[i] = (float)(((double)(draw(&seed) >> 40 & 65535) - 32768.0) / 4096.0);
    return made;
}

static id<MTLBuffer> words(id<MTLDevice> device, uint64_t seed, size_t n) {
    id<MTLBuffer> made = buffer(device, n);
    uint32_t *p = made.contents;
    for (size_t i = 0; i < n; i++) p[i] = (uint32_t)(draw(&seed) >> 32);
    return made;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        setvbuf(stdout, NULL, _IOLBF, 0);
        if (argc != 4) stop(@"usage: matrix WORKLOAD SIZE REPS");
        NSString *name = @(argv[1]);
        uint32_t n = (uint32_t)strtoul(argv[2], NULL, 10);
        unsigned long reps = strtoul(argv[3], NULL, 10);

        uint64_t start = now();
        // Like the Vela bridge. The default device would ask the window server first.
        id<MTLDevice> device = MTLCopyAllDevices().firstObject;
        if (!device) stop(@"no device");
        uint64_t opened = now();
        NSError *error = nil;
        MTLCompileOptions *options = [MTLCompileOptions new];
        options.mathMode = MTLMathModeSafe;
        id<MTLLibrary> library = [device newLibraryWithSource:@(source) options:options error:&error];
        if (!library) stop(error.description);
        uint64_t compiled = now();
        id<MTLFunction> function = [library newFunctionWithName:[@"bench_" stringByAppendingString:name]];
        if (!function) stop(@"unknown workload");
        id<MTLComputePipelineState> pipeline = [device newComputePipelineStateWithFunction:function error:&error];
        if (!pipeline) stop(error.description);
        uint64_t ready = now();
        id<MTLCommandQueue> queue = [device newCommandQueue];
        fprintf(stderr, "metal: setup device_ns=%llu library_ns=%llu pipeline_ns=%llu\n",
                opened - start, compiled - opened, ready - compiled);

        BOOL linear = [name isEqualToString:@"multiply"] || [name isEqualToString:@"scaleAdd"];
        BOOL vector = [name isEqualToString:@"timesVector"];
        BOOL adds = [name isEqualToString:@"scaleAdd"];
        size_t square = (size_t)n * n, results = linear || vector ? n : square;
        id<MTLBuffer> first, second = nil, original = nil, out = buffer(device, results);
        if (linear) {
            first = numbers(device, 1, n);
            second = numbers(device, 2, n);
            if (adds) { original = second; second = nil; }
        } else if ([name isEqualToString:@"productWords"]) {
            first = words(device, 6, square);
            second = words(device, 7, square);
        } else {
            first = numbers(device, 3, square);
            if (vector) second = numbers(device, 5, n);
            if ([name isEqualToString:@"product"]) second = numbers(device, 4, square);
        }

        float k = 1.7f;
        NSUInteger width = pipeline.threadExecutionWidth, most = pipeline.maxTotalThreadsPerThreadgroup;
        MTLSize grid = linear || vector ? MTLSizeMake(n, 1, 1) : MTLSizeMake(n, n, 1);
        MTLSize group = linear || vector ? MTLSizeMake(most, 1, 1) : MTLSizeMake(width, most / width, 1);
        for (unsigned long rep = 0; rep < reps; rep++) {
            @autoreleasepool {
                if (adds) memcpy(out.contents, original.contents, (size_t)n * 4);
                puts("begin");
                uint64_t begin = now();
                id<MTLCommandBuffer> commands = nil;
                if (n) {
                    commands = [queue commandBuffer];
                    id<MTLComputeCommandEncoder> encoder = [commands computeCommandEncoder];
                    [encoder setComputePipelineState:pipeline];
                    [encoder setBuffer:first offset:0 atIndex:0];
                    if (second) [encoder setBuffer:second offset:0 atIndex:1];
                    if (adds) [encoder setBytes:&k length:sizeof k atIndex:1];
                    [encoder setBuffer:out offset:0 atIndex:2];
                    [encoder setBytes:&n length:sizeof n atIndex:3];
                    [encoder dispatchThreads:grid threadsPerThreadgroup:group];
                    [encoder endEncoding];
                    [commands commit];
                    [commands waitUntilCompleted];
                    if (commands.status != MTLCommandBufferStatusCompleted) stop(commands.error.description);
                }
                uint64_t spent = now() - begin;
                if (commands)
                    fprintf(stderr, "metal: dispatch kernel=%s place=%s n=%zu gpu_ns=%.0f wall_ns=%llu "
                            "zero_copy=%d copied_bytes=0\n", function.name.UTF8String, argv[1], results,
                            (commands.GPUEndTime - commands.GPUStartTime) * 1e9, spent, second ? 3 : 2);
                printf("sample %llu\n", spent);
            }
        }
        const uint32_t *p = out.contents;
        uint64_t hash = 14695981039346656037u;
        for (size_t i = 0; i < results; i++) hash = (hash ^ p[i]) * 1099511628211u;
        printf("checksum %llu\n", hash);
    }
    return 0;
}
