// Run the kernels of one generated table on the real device. shader_test.py
// links this file with the assembly from table.vel. It reads requests from
// stdin and answers on stdout, both in little endian words.
//
//   request  kernel, first, threads, inner first, inner threads, then per free
//            argument a word for a scalar or an element count and the bytes
//   answer   one fault word per thread, then the bytes of every writable array
//
// The fault buffer normally holds a single word. Here every thread of a one
// dimensional kernel gets its own, so that one bad element hides no other.
// With the argument "quick", a thread reports 99 instead of starting over with
// the checked version of its kernel. With "checked", it runs only that one.
// With "reasons", it does too and reports the whole trap word. With "unguarded",
// it runs only that one and shows Metal how each index was calculated.
// With "without" and a part of the source, that part is left out. A third
// argument takes its place.
// With "failed", an earlier kernel of a batch has set the fault word.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdio.h>
#include <stdlib.h>
#include "vela_gpu.h"

static void need(int ok, const char *what) {
    if (!ok) { fprintf(stderr, "device: %s\n", what); exit(1); }
}

static uint64_t word(void) {
    uint64_t w;
    need(fread(&w, 8, 1, stdin) == 1, "short request");
    return w;
}

int main(int argc, char **argv) { @autoreleasepool {
    id<MTLDevice> device = MTLCopyAllDevices().firstObject;
    need(device != nil, "no Metal device");
    NSString *source = [NSString stringWithUTF8String:vela_gpu_source];
    need(source.length == vela_gpu_source_size, "source size differs");
    source = [source stringByReplacingOccurrencesOfString:@"vela_report(fault, " withString:@"vela_report(fault + vela_at(at), "];
    if (argc > 1 && !strcmp(argv[1], "quick")) source = [source stringByReplacingOccurrencesOfString:@"if \\((quick_k.*)\\) return;\n"
        withString:@"if ($1) return;\n    atomic_store_explicit(fault + vela_at(at), 99, memory_order_relaxed);\n    if (at_end) return;\n"
        options:NSRegularExpressionSearch range:NSMakeRange(0, source.length)];
    if (argc > 2 && !strcmp(argv[1], "without")) {
        NSUInteger size = source.length;
        source = [source stringByReplacingOccurrencesOfString:@(argv[2]) withString:argc > 3 ? @(argv[3]) : @""];
        need(argc > 3 || source.length < size, "the source has no such part");
    }
    if (argc > 1 && !strcmp(argv[1], "unguarded")) source = [source stringByReplacingOccurrencesOfString:@" \\^ zero(?=[\\],;])|if \\(quick_k.*\\) return;"
        withString:@"" options:NSRegularExpressionSearch range:NSMakeRange(0, source.length)];
    if (argc > 1 && !strcmp(argv[1], "reasons"))
        source = [source stringByReplacingOccurrencesOfString:@"ctz(trap) + 1" withString:@"trap"];
    if (argc > 1 && (!strcmp(argv[1], "checked") || !strcmp(argv[1], "reasons"))) source = [source stringByReplacingOccurrencesOfString:@"    if (quick_k" withString:@"    if (!at_end && quick_k"];
    source = [@"#include <metal_stdlib>\nconstant bool at_end = true;\nstatic uint vela_at(uint at) { return at; }\n"
        "static uint vela_at(metal::uint2 at) { return 0 * at.x; }\n" stringByAppendingString:source];
    NSError *error = nil;
    MTLCompileOptions *options = [MTLCompileOptions new];
    options.mathMode = MTLMathModeSafe;
    id<MTLLibrary> library = [device newLibraryWithSource:source options:options error:&error];
    if (library == nil) { fprintf(stderr, "%s\n", error.localizedDescription.UTF8String); return 1; }
    id<MTLCommandQueue> queue = [device newCommandQueue];
    for (int c = getchar(); c != EOF; c = getchar()) {
        ungetc(c, stdin);
        @autoreleasepool {
            uint64_t k = word();
            need(k < vela_gpu_kernel_count, "no such kernel");
            const struct vela_gpu_kernel *kernel = &vela_gpu_kernels[k];
            uint64_t args[512] = {0}, head[4]; // the word behind the arguments stays zero
            for (int i = 0; i < 4; i++) head[i] = word();
            args[1] = head[0]; args[2] = head[0] + head[1];
            if (kernel->dims == 2) { args[3] = head[2]; args[4] = head[2] + head[3]; }
            uint64_t threads = head[1] * (kernel->dims == 2 ? head[3] : 1);
            id<MTLFunction> function = [library newFunctionWithName:@(kernel->name)];
            need(function != nil, "the table names an unknown function");
            id<MTLComputePipelineState> state = [device newComputePipelineStateWithFunction:function error:&error];
            need(state != nil, "no pipeline");
            id<MTLCommandBuffer> command = [queue commandBuffer];
            id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
            [encoder setComputePipelineState:state];
            id<MTLBuffer> fault = [device newBufferWithLength:4 * threads + 4 options:0];
            if (argc > 1 && !strcmp(argv[1], "failed"))
                for (uint64_t i = 0; i < threads; i++) ((uint32_t *)fault.contents)[i] = 77;
            [encoder setBuffer:fault offset:0 atIndex:1];
            NSMutableArray<id<MTLBuffer>> *written = [NSMutableArray array];
            NSUInteger at = 2;
            for (uint64_t i = 1 + 2 * kernel->dims; i < kernel->count; i++) {
                args[i] = word();
                int role = kernel->roles[i];
                if ((role & VELA_GPU_ACCESS) == 0) continue;
                size_t size = args[i] << (role >> VELA_GPU_SIZE_SHIFT);
                id<MTLBuffer> buffer = [device newBufferWithLength:size + 16 options:0];
                need(fread(buffer.contents, 1, size, stdin) == size, "short array");
                [encoder setBuffer:buffer offset:0 atIndex:at++];
                if (role & VELA_GPU_WRITE) [written addObject:buffer];
            }
            [encoder setBytes:args length:8 * (kernel->count + 1) atIndex:0];
            MTLSize grid = kernel->dims == 2 ? MTLSizeMake(head[3], head[1], 1) : MTLSizeMake(head[1], 1, 1);
            NSUInteger width = MIN(state.maxTotalThreadsPerThreadgroup, grid.width);
            [encoder dispatchThreads:grid threadsPerThreadgroup:MTLSizeMake(MAX(width, 1), 1, 1)];
            [encoder endEncoding];
            [command commit];
            [command waitUntilCompleted];
            need(command.status == MTLCommandBufferStatusCompleted && command.GPUEndTime > command.GPUStartTime,
                 "the command buffer did not complete on the device");
            fwrite(fault.contents, 4, threads, stdout);
            for (id<MTLBuffer> buffer in written) fwrite(buffer.contents, 1, buffer.length - 16, stdout);
            fflush(stdout);
        }
    }
    return 0;
} }
