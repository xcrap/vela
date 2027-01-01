// The particle workloads in hand-written Metal, as a reference for the speed
// that the device allows. See ../../PROTOCOL.md.
//
//     main WORK[:STEPS] SIZE REPS [wait|batch|checked|batch-checked]
//
// `wait` commits one command buffer per loop and waits for it, which is what a
// compiler does when it sends each loop to the device on its own. `batch` puts
// every step into one command buffer and waits once. The `checked` forms also
// detect subnormal operands and results, which the device would silently turn
// into zero. Without them the results are only right if none occur.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static NSString *const source = @"\n\
#include <metal_stdlib>\n\
using namespace metal;\n\
// Safe math alone still fuses a product with a following sum.\n\
#pragma METAL fp contract(off)\n\
#if CHECKED\n\
// Collects whether any f32 operation lost a subnormal value. Normal operands\n\
// can only lose one where the flushed result is zero and the exact one is not.\n\
struct Real {\n\
    thread bool &bad;\n\
    float load(float a) { bad |= (as_type<uint>(a) & 0x7fffffffu) - 1u < 0x7fffffu; return a; }\n\
    float add(float a, float b) { float r = a + b; bad |= r == 0 && a != -b; return r; }\n\
    float sub(float a, float b) { float r = a - b; bad |= r == 0 && a != b; return r; }\n\
    float mul(float a, float b) { float r = a * b; bad |= r == 0 && a != 0 && b != 0; return r; }\n\
    float div(float a, float b) { float r = a / b; bad |= r == 0 && a != 0; return r; }\n\
};\n\
#define BEGIN bool bad = false; Real m{bad};\n\
#define END if (bad) atomic_store_explicit(fault, 4u, memory_order_relaxed);\n\
#else\n\
struct Real {\n\
    float load(float a) { return a; }\n\
    float add(float a, float b) { return a + b; }\n\
    float sub(float a, float b) { return a - b; }\n\
    float mul(float a, float b) { return a * b; }\n\
    float div(float a, float b) { return a / b; }\n\
};\n\
#define BEGIN Real m;\n\
#define END\n\
#endif\n\
#define FAULT device atomic_uint *fault [[buffer(15)]]\n\
\n\
kernel void bench_drift(device float *x [[buffer(0)]], device float *y [[buffer(1)]], device float *z [[buffer(2)]],\n\
                        device float *vx [[buffer(3)]], device float *vy [[buffer(4)]], device float *vz [[buffer(5)]],\n\
                        FAULT, uint i [[thread_position_in_grid]]) {\n\
    BEGIN\n\
    const float side = 16, dt = 0.015625f;\n\
    float a = m.load(vx[i]), b = m.load(vy[i]), c = m.load(vz[i]);\n\
    float rx = m.sub(3.0f, a), ry = -b, rz = m.sub(1.25f, c);\n\
    float square = m.add(m.add(m.mul(rx, rx), m.mul(ry, ry)), m.mul(rz, rz));\n\
    float pull = m.mul(0.1f, precise::sqrt(square));\n\
    float u = m.add(a, m.mul(m.mul(rx, pull), dt));\n\
    float v = m.add(b, m.mul(m.sub(m.mul(ry, pull), 9.8125f), dt));\n\
    float w = m.add(c, m.mul(m.mul(rz, pull), dt));\n\
    float px = m.add(m.load(x[i]), m.mul(u, dt));\n\
    float py = m.add(m.load(y[i]), m.mul(v, dt));\n\
    float pz = m.add(m.load(z[i]), m.mul(w, dt));\n\
    if (px < 0) { px = -px; u = m.mul(u, -0.5f); } else if (px > side) { px = m.sub(side, m.sub(px, side)); u = m.mul(u, -0.5f); }\n\
    if (py < 0) { py = -py; v = m.mul(v, -0.5f); } else if (py > side) { py = m.sub(side, m.sub(py, side)); v = m.mul(v, -0.5f); }\n\
    if (pz < 0) { pz = -pz; w = m.mul(w, -0.5f); } else if (pz > side) { pz = m.sub(side, m.sub(pz, side)); w = m.mul(w, -0.5f); }\n\
    x[i] = px; y[i] = py; z[i] = pz;\n\
    vx[i] = u; vy[i] = v; vz[i] = w;\n\
    END\n\
}\n\
\n\
kernel void bench_attract(device const float *x [[buffer(0)]], device const float *y [[buffer(1)]], device const float *z [[buffer(2)]],\n\
                          device float *ax [[buffer(6)]], device float *ay [[buffer(7)]], device float *az [[buffer(8)]],\n\
                          device const float *mass [[buffer(9)]], constant uint &n [[buffer(14)]],\n\
                          FAULT, uint i [[thread_position_in_grid]]) {\n\
    BEGIN\n\
    float xi = m.load(x[i]), yi = m.load(y[i]), zi = m.load(z[i]), sx = 0, sy = 0, sz = 0;\n\
    for (uint j = 0; j < n; j++) {\n\
        float dx = m.sub(m.load(x[j]), xi), dy = m.sub(m.load(y[j]), yi), dz = m.sub(m.load(z[j]), zi);\n\
        float square = m.add(m.add(m.add(m.mul(dx, dx), m.mul(dy, dy)), m.mul(dz, dz)), 0.0009765625f);\n\
        float pull = m.div(m.load(mass[j]), m.mul(square, precise::sqrt(square)));\n\
        sx = m.add(sx, m.mul(dx, pull));\n\
        sy = m.add(sy, m.mul(dy, pull));\n\
        sz = m.add(sz, m.mul(dz, pull));\n\
    }\n\
    ax[i] = sx; ay[i] = sy; az[i] = sz;\n\
    END\n\
}\n\
\n\
kernel void bench_advance(device float *x [[buffer(0)]], device float *y [[buffer(1)]], device float *z [[buffer(2)]],\n\
                          device float *vx [[buffer(3)]], device float *vy [[buffer(4)]], device float *vz [[buffer(5)]],\n\
                          device const float *ax [[buffer(6)]], device const float *ay [[buffer(7)]], device const float *az [[buffer(8)]],\n\
                          FAULT, uint i [[thread_position_in_grid]]) {\n\
    BEGIN\n\
    const float dt = 0.0078125f;\n\
    float u = m.add(m.load(vx[i]), m.mul(m.load(ax[i]), dt));\n\
    float v = m.add(m.load(vy[i]), m.mul(m.load(ay[i]), dt));\n\
    float w = m.add(m.load(vz[i]), m.mul(m.load(az[i]), dt));\n\
    x[i] = m.add(m.load(x[i]), m.mul(u, dt));\n\
    y[i] = m.add(m.load(y[i]), m.mul(v, dt));\n\
    z[i] = m.add(m.load(z[i]), m.mul(w, dt));\n\
    vx[i] = u; vy[i] = v; vz[i] = w;\n\
    END\n\
}\n\
\n\
static void wall(thread uint &p, thread uint &v) {\n\
    const uint side = 16777216, rest = 1048576;\n\
    if (p < side) return;\n\
    p = p >= 0x80000000u ? ~p : side + side - 1 - p;\n\
    v = rest + rest - v;\n\
}\n\
\n\
kernel void bench_tumble(device uint *x [[buffer(0)]], device uint *y [[buffer(1)]],\n\
                         device uint *vx [[buffer(2)]], device uint *vy [[buffer(3)]],\n\
                         uint i [[thread_position_in_grid]]) {\n\
    const uint rest = 1048576;\n\
    uint u = (vx[i] * 63 + 1114112) >> 6, v = ((vy[i] * 63 + rest) >> 6) - 512;\n\
    uint px = x[i] + u - rest, py = y[i] + v - rest;\n\
    wall(px, u);\n\
    wall(py, v);\n\
    x[i] = px; y[i] = py; vx[i] = u; vy[i] = v;\n\
}\n";

static uint64_t now(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW); }

static uint32_t noise(uint64_t i, uint64_t lane) {
    uint64_t z = 0x9e3779b97f4a7c15u * (i * 8 + lane + 1);
    z = (z ^ z >> 30) * 0xbf58476d1ce4e5b9u;
    z = (z ^ z >> 27) * 0x94d049bb133111ebu;
    return (uint32_t)((z ^ z >> 31) >> 40);
}

// Fills the starting state. Slots 0 to 2 are positions, 3 to 5 speeds, 6 to 8
// accelerations and 9 the mass. The integer workload uses slots 0 to 3.
static void start(NSString *work, uint64_t n, void *const *slot) {
    for (uint64_t i = 0; i < n; i++) {
        if ([work isEqual:@"tumble"]) {
            uint32_t *const *w = (uint32_t *const *)slot;
            w[0][i] = noise(i, 0);
            w[1][i] = noise(i, 1);
            w[2][i] = (noise(i, 2) >> 4) + 524288;
            w[3][i] = (noise(i, 3) >> 4) + 524288;
            continue;
        }
        float *const *f = (float *const *)slot;
        if ([work isEqual:@"drift"]) {
            for (int k = 0; k < 3; k++) {
                f[k][i] = (float)noise(i, k) * 0x1p-20f;
                f[k + 3][i] = ((float)noise(i, k + 3) - 0x1p23f) * 0x1p-21f;
            }
            continue;
        }
        for (int k = 0; k < 3; k++) f[k][i] = ((float)noise(i, k) - 0x1p23f) * (k == 2 ? 0x1p-26f : 0x1p-23f);
        f[3][i] = -(f[1][i] * 0.75f);
        f[4][i] = f[0][i] * 0.75f;
        f[5][i] = 0;
        float share = (float)noise(i, 3) * 0x1p-23f;
        f[9][i] = (share + 0.5f) / ((float)n * 1.5f);
    }
}

static _Noreturn void stop(NSString *why) {
    fprintf(stderr, "%s\n", why.UTF8String);
    exit(1);
}

static uint64_t whole(NSString *s) {
    char *end;
    uint64_t n = strtoull(s.UTF8String, &end, 10);
    if (!s.length || *end) stop([@"expected a whole number, got " stringByAppendingString:s]);
    return n;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        setvbuf(stdout, NULL, _IOLBF, 0);
        if (argc != 4 && argc != 5) stop(@"expected WORK[:STEPS] SIZE REPS [wait|batch|checked|batch-checked]");
        NSArray *parts = [@(argv[1]) componentsSeparatedByString:@":"];
        NSString *work = parts[0], *mode = argc == 5 ? @(argv[4]) : @"wait";
        uint64_t steps = parts.count > 1 ? whole(parts[1]) : 1, n = whole(@(argv[2])), reps = whole(@(argv[3]));
        NSDictionary *kernels = @{@"drift": @[@"bench_drift"], @"bodies": @[@"bench_attract", @"bench_advance"],
                                  @"tumble": @[@"bench_tumble"]};
        if (!kernels[work]) stop(@"expected drift, bodies or tumble");
        if (![@[@"wait", @"batch", @"checked", @"batch-checked"] containsObject:mode]) stop(@"unknown mode");
        BOOL batch = [mode hasPrefix:@"batch"], checked = [mode hasSuffix:@"checked"];
        int lanes = [work isEqual:@"tumble"] ? 4 : 6, slots = [work isEqual:@"bodies"] ? 10 : lanes;

        uint64_t t0 = now();
        // Like the Vela bridge. The default device would ask the window server first.
        id<MTLDevice> device = MTLCopyAllDevices().firstObject;
        if (!device) stop(@"no Metal device");
        uint64_t t1 = now();
        NSError *error = nil;
        MTLCompileOptions *options = [MTLCompileOptions new];
        options.mathMode = MTLMathModeSafe;
        options.preprocessorMacros = @{@"CHECKED": checked ? @1 : @0};
        id<MTLLibrary> library = [device newLibraryWithSource:source options:options error:&error];
        if (!library) stop(error.description);
        uint64_t t2 = now();
        NSMutableArray<id<MTLComputePipelineState>> *pipelines = [NSMutableArray new];
        for (NSString *name in kernels[work]) {
            id<MTLFunction> function = [library newFunctionWithName:name];
            id<MTLComputePipelineState> made = function ? [device newComputePipelineStateWithFunction:function error:&error] : nil;
            if (!made) stop(error.description ?: @"missing kernel");
            [pipelines addObject:made];
        }
        uint64_t t3 = now();
        fprintf(stderr, "metal: setup device_ns=%llu library_ns=%llu pipeline_ns=%llu\n", t1 - t0, t2 - t1, t3 - t2);

        id<MTLCommandQueue> queue = [device newCommandQueue];
        id<MTLBuffer> buffers[10];
        void *slot[10], *first[10];
        size_t bytes = n * 4;
        for (int k = 0; k < slots; k++) {
            buffers[k] = [device newBufferWithLength:bytes + 4 options:MTLResourceStorageModeShared];
            first[k] = malloc(bytes + 4);
            if (!buffers[k] || !first[k]) stop(@"out of memory");
            slot[k] = buffers[k].contents;
        }
        id<MTLBuffer> fault = [device newBufferWithLength:4 options:MTLResourceStorageModeShared];
        start(work, n, first);
        uint32_t size = (uint32_t)n;
        uint64_t per = batch ? steps * pipelines.count : 1, buffersInRun = n ? steps * pipelines.count / (per ?: 1) : 0;
        struct { uint64_t gpu, wall; } *log = calloc(buffersInRun + 1, sizeof *log);

        for (uint64_t r = 0; r < reps; r++) {
            for (int k = 0; k < slots; k++) memcpy(slot[k], first[k], bytes);
            *(uint32_t *)fault.contents = 0;
            printf("begin\n");
            uint64_t began = now();
            for (uint64_t c = 0; c < buffersInRun; c++) {
                @autoreleasepool {
                    uint64_t sent = now();
                    id<MTLCommandBuffer> commands = [queue commandBuffer];
                    // Serial dispatches in one encoder see the writes before them.
                    id<MTLComputeCommandEncoder> encoder = [commands computeCommandEncoder];
                    for (int k = 0; k < slots; k++) [encoder setBuffer:buffers[k] offset:0 atIndex:k];
                    [encoder setBytes:&size length:4 atIndex:14];
                    [encoder setBuffer:fault offset:0 atIndex:15];
                    for (uint64_t d = 0; d < per; d++) {
                        id<MTLComputePipelineState> pipeline = pipelines[(c * per + d) % pipelines.count];
                        [encoder setComputePipelineState:pipeline];
                        [encoder dispatchThreads:MTLSizeMake(n, 1, 1)
                            threadsPerThreadgroup:MTLSizeMake(pipeline.maxTotalThreadsPerThreadgroup, 1, 1)];
                    }
                    [encoder endEncoding];
                    [commands commit];
                    [commands waitUntilCompleted];
                    if (commands.status != MTLCommandBufferStatusCompleted) stop(commands.error.description ?: @"command failed");
                    if (checked && *(uint32_t *)fault.contents) stop(@"a subnormal value occurred");
                    log[c].gpu = (uint64_t)((commands.GPUEndTime - commands.GPUStartTime) * 1e9);
                    log[c].wall = now() - sent;
                }
            }
            uint64_t took = now() - began;
            // Written after the clock has stopped, so the trace costs nothing.
            for (uint64_t c = 0; c < buffersInRun; c++) {
                NSString *name = batch ? [kernels[work] componentsJoinedByString:@"+"] : kernels[work][c % pipelines.count];
                fprintf(stderr, "metal: dispatch kernel=%s place=%s n=%llu gpu_ns=%llu wall_ns=%llu zero_copy=%d copied_bytes=0\n",
                        name.UTF8String, work.UTF8String, n, log[c].gpu, log[c].wall, slots);
            }
            printf("sample %llu\n", took);
        }
        uint64_t h = 14695981039346656037u;
        for (int k = 0; k < lanes; k++)
            for (uint64_t i = 0; i < n; i++) h = (h ^ ((uint32_t *)slot[k])[i]) * 1099511628211u;
        printf("checksum %llu\n", h);
    }
    return 0;
}
