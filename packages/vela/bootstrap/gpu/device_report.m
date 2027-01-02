// Print what the first Metal device says about itself and whether it does what
// the bridge and the generated kernels rely on. Each check has a kernel of its
// own, so one that fails does not hide the others. Shares no code with the
// bridge on purpose. The argument is a file with the Metal source of a build.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <sys/mman.h>
#include <unistd.h>

#pragma STDC FP_CONTRACT OFF

enum { THREADS = 1000, WIDE = 37, HIGH = 27 };
static id<MTLDevice> device;
static id<MTLCommandQueue> queue;
static int wrong;

static id<MTLLibrary> compile(NSString *text, NSError **error) {
    MTLCompileOptions *options = [MTLCompileOptions new];
    options.mathMode = MTLMathModeSafe;
    options.mathFloatingPointFunctions = MTLMathFloatingPointFunctionsPrecise;
    return [device newLibraryWithSource:[@"#pragma METAL fp contract(off)\n#line 1\n" stringByAppendingString:text]
                                options:options error:error];
}

static void verdict(const char *name, NSString *problem) {
    printf("  %-34s %s\n", name, problem ? problem.UTF8String : "ok");
    wrong += problem != nil;
}

// Run the body on a buffer of zeros and compare it with what the CPU expects.
static void check(const char *name, NSString *body, MTLSize grid, MTLSize group, id<MTLBuffer> buffer,
                  bool (^right)(const void *got)) {
    NSString *head = @"#include <metal_stdlib>\nusing namespace metal;\nkernel void k(device uint *out [[buffer(0)]], "
        "uint2 at2 [[thread_position_in_grid]]) {\n    const uint at = at2.x;\n";
    NSError *error = nil;
    id<MTLLibrary> library = compile([NSString stringWithFormat:@"%@%@\n}\n", head, body], &error);
    id<MTLFunction> function = [library newFunctionWithName:@"k"];
    id<MTLComputePipelineState> pipeline = function ? [device newComputePipelineStateWithFunction:function error:&error] : nil;
    if (!pipeline) {
        verdict(name, [@"does not compile: " stringByAppendingString:error.localizedDescription ?: @"unknown"]);
        return;
    }
    id<MTLCommandBuffer> commands = [queue commandBuffer];
    id<MTLComputeCommandEncoder> encoder = [commands computeCommandEncoder];
    [encoder setComputePipelineState:pipeline];
    [encoder setBuffer:buffer offset:0 atIndex:0];
    [encoder dispatchThreads:grid threadsPerThreadgroup:group];
    [encoder endEncoding];
    [commands commit];
    [commands waitUntilCompleted];
    if (commands.status != MTLCommandBufferStatusCompleted)
        verdict(name, [@"fails: " stringByAppendingString:commands.error.localizedDescription ?: @"unknown"]);
    else if (!right(buffer.contents)) verdict(name, @"WRONG RESULT");
    else if (commands.GPUEndTime <= commands.GPUStartTime) verdict(name, @"right, but without a GPU time");
    else verdict(name, nil);
}

static id<MTLBuffer> zeros(void) {
    return [device newBufferWithLength:THREADS * 8 options:MTLResourceStorageModeShared];
}

static void features(void) {
    MTLSize line = MTLSizeMake(THREADS, 1, 1), group = MTLSizeMake(64, 1, 1);
    bool (^counted)(const void *) = ^bool(const void *got) {
        for (uint32_t i = 0; i < THREADS; i++) if (((const uint32_t *)got)[i] != i * 3 + 1) return false;
        return true;
    };
    check("groups that do not fill the grid", @"out[at] = at * 3 + 1;", line, group, zeros(), counted);
    check("two dimensions", @"out[at2.y * 37 + at2.x] = at2.x * 1000 + at2.y;", MTLSizeMake(WIDE, HIGH, 1),
          MTLSizeMake(16, 4, 1), zeros(), ^bool(const void *got) {
        for (uint32_t i = 0; i < WIDE * HIGH; i++)
            if (((const uint32_t *)got)[i] != i % WIDE * 1000 + i / WIDE) return false;
        return true;
    });
    check("64-bit integers", @"const ulong x = at * 0x9E3779B97F4A7C15ul;\n"
          "((device ulong *)out)[at] = (x * x) ^ (x / (at + 3)) ^ (x % 1000003) ^ (x >> (at & 63));",
          line, group, zeros(), ^bool(const void *got) {
        for (uint64_t i = 0; i < THREADS; i++) {
            uint64_t x = i * 0x9E3779B97F4A7C15ul;
            if (((const uint64_t *)got)[i] != ((x * x) ^ (x / (i + 3)) ^ (x % 1000003) ^ (x >> (i & 63)))) return false;
        }
        return true;
    });
    check("rounding after each operation", @"const float a = 1.0f + float(at) * 0x1p-12f;\n"
          "out[at] = as_type<uint>(a * a - (1.0f + float(at) * 0x1p-11f));", line, group, zeros(), ^bool(const void *got) {
        for (uint32_t i = 0; i < THREADS; i++) {
            float a = 1.0f + (float)i * 0x1p-12f, square = a * a, want = square - (1.0f + (float)i * 0x1p-11f);
            if (memcmp((const float *)got + i, &want, 4)) return false;
        }
        return true;
    });
    bool (^totals)(const void *) = ^bool(const void *got) {
        const uint32_t *all = got;
        return all[0] == THREADS * (THREADS + 1) / 2 && all[1] == THREADS && ~all[2] == 1;
    };
    // The buffer starts as zeros, so the smallest value is kept inverted.
    check("atomic sum and maximum", @"device atomic_uint *all = (device atomic_uint *)out;\n"
          "atomic_fetch_add_explicit(all, at + 1, memory_order_relaxed);\n"
          "atomic_fetch_max_explicit(all + 1, at + 1, memory_order_relaxed);\n"
          "atomic_fetch_max_explicit(all + 2, ~(at + 1), memory_order_relaxed);", line, group, zeros(), totals);
    check("sum and maximum of a SIMD group", @"device atomic_uint *all = (device atomic_uint *)out;\n"
          "const uint sum = simd_sum(at + 1), most = simd_max(at + 1), least = simd_min(at + 1);\n"
          "if (!simd_is_first()) return;\n"
          "atomic_fetch_add_explicit(all, sum, memory_order_relaxed);\n"
          "atomic_fetch_max_explicit(all + 1, most, memory_order_relaxed);\n"
          "atomic_fetch_max_explicit(all + 2, ~least, memory_order_relaxed);", line, group, zeros(), totals);
    size_t size = 4 * (size_t)getpagesize();
    void *memory = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    id<MTLBuffer> shared = memory == MAP_FAILED ? nil
        : [device newBufferWithBytesNoCopy:memory length:size options:MTLResourceStorageModeShared deallocator:nil];
    if (!shared) verdict("memory of the program", @"no buffer");
    else check("memory of the program", @"out[at] = at * 3 + 1;", line, group, shared, ^bool(const void *got) {
        (void)got;
        return counted(memory);
    });
}

static void generated(const char *path) {
    NSError *error = nil;
    NSString *text = [NSString stringWithContentsOfFile:@(path) encoding:NSUTF8StringEncoding error:&error];
    id<MTLLibrary> library = text ? compile(text, &error) : nil;
    if (!library) {
        verdict("generated kernels", [@"do not compile: " stringByAppendingString:error.localizedDescription ?: @"unknown"]);
        return;
    }
    NSUInteger threads = NSUIntegerMax, narrow = NSUIntegerMax, wide = 0;
    for (NSString *name in library.functionNames) {
        id<MTLComputePipelineState> pipeline =
            [device newComputePipelineStateWithFunction:[library newFunctionWithName:name] error:&error];
        if (!pipeline) {
            verdict(name.UTF8String, [@"no pipeline: " stringByAppendingString:error.localizedDescription ?: @"unknown"]);
            continue;
        }
        threads = MIN(threads, pipeline.maxTotalThreadsPerThreadgroup);
        narrow = MIN(narrow, pipeline.threadExecutionWidth);
        wide = MAX(wide, pipeline.threadExecutionWidth);
    }
    printf("  %lu generated kernels: at least %lu threads in a group, %lu to %lu in a SIMD group\n",
           (unsigned long)library.functionNames.count, (unsigned long)threads, (unsigned long)narrow, (unsigned long)wide);
}

int main(int argc, char **argv) { @autoreleasepool {
    setvbuf(stdout, NULL, _IOLBF, 0);
    device = MTLCopyAllDevices().firstObject;
    queue = [device newCommandQueue];
    if (!queue) { printf("Metal lists no usable device\n"); return 1; }
    printf("%s on macOS %s\n  families:", device.name.UTF8String,
           NSProcessInfo.processInfo.operatingSystemVersionString.UTF8String);
    struct { const char *name; int first, count; } families[] = {
        { "Apple", 1001, 12 }, { "Mac", 2001, 2 }, { "Common", 3001, 3 }, { "Metal", 5001, 2 } };
    for (int i = 0; i < 4; i++)
        for (int k = 0; k < families[i].count; k++)
            if ([device supportsFamily:(MTLGPUFamily)(families[i].first + k)])
                printf(" %s%d", families[i].name, k + (i == 3 ? 3 : 1));
    MTLSize most = device.maxThreadsPerThreadgroup;
    printf("\n  threads in a group: %lu x %lu x %lu\n", (unsigned long)most.width, (unsigned long)most.height, (unsigned long)most.depth);
    printf("  largest buffer %llu MiB, recommended working set %llu MiB, unified memory %s, page %d bytes\n",
           (unsigned long long)device.maxBufferLength >> 20, (unsigned long long)device.recommendedMaxWorkingSetSize >> 20,
           device.hasUnifiedMemory ? "yes" : "no", getpagesize());
    features();
    if (argc > 1) generated(argv[1]);
    return wrong != 0;
} }
