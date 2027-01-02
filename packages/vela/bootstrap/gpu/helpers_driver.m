// Run kernels on the device and the same functions on the CPU.
//
//   helpers_driver KERNELS.metal REFERENCE.dylib INPUT THREADS
//
// helpers_test.py writes all three files. INPUT holds THREADS numbers for each
// of x, y (64 bits), w and v (32 bits). A kernel leaves a result and a trap word
// per thread. Each line of the output names a kernel that went wrong, how often
// and where first. The last line counts the kernels.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <dlfcn.h>
#include <unistd.h>

enum { Inputs = 4, Batch = 32, Seconds = 20 };
typedef void (*Reference)(const void *x, const void *y, const void *w, const void *v, const uint64_t *args, uint64_t *out, uint32_t *traps, uint32_t i);
// How many threads went wrong, the first of them and what the CPU has there.
typedef struct { uint32_t many, first, stop; uint64_t want; } Wrong;

static int failed(const char *what, NSError *error) {
    fprintf(stderr, "%s: %s\n", what, error.localizedDescription.UTF8String ?: "no reason given");
    return 2;
}

// The device may also stop for an f32 that it cannot keep (bit 8). The CPU then
// repeats the loop, so that costs time and no result.
static bool agree(uint64_t out, uint32_t trap, uint64_t want, uint32_t stop) {
    if (stop) return trap != 0;
    return trap ? trap & 8 : out == want;
}

static Wrong compare(Reference reference, const void *const *in, const uint64_t *args, const uint64_t *out, const uint32_t *traps, uint32_t threads) {
    uint64_t *want = calloc(threads, 8);
    uint32_t *stops = calloc(threads, 4);
    Wrong wrong = {0, 0, 0, 0};
    for (uint32_t i = 0; i < threads; i++) {
        reference(in[0], in[1], in[2], in[3], args, want, stops, i);
        if (agree(out[i], traps[i], want[i], stops[i]) || wrong.many++) continue;
        wrong.first = i;
        wrong.stop = stops[i];
        wrong.want = want[i];
    }
    free(want);
    free(stops);
    return wrong;
}

int main(int count, char **words) { @autoreleasepool {
    if (count != 5) return 2;
    const uint32_t threads = (uint32_t)atoi(words[4]);
    void *library = dlopen(words[2], RTLD_NOW);
    const Reference *references = library ? dlsym(library, "references") : NULL;
    const uint32_t *kernels = library ? dlsym(library, "kernels") : NULL;
    if (!references || !kernels) { fprintf(stderr, "no reference: %s\n", dlerror()); return 2; }

    NSError *error = nil;
    id<MTLDevice> device = MTLCopyAllDevices().firstObject;
    NSString *source = [NSString stringWithContentsOfFile:@(words[1]) encoding:NSUTF8StringEncoding error:&error];
    if (!source) return failed("no source", error);
    // As in device.m of the bridge.
    MTLCompileOptions *options = [MTLCompileOptions new];
    options.mathMode = MTLMathModeSafe;
    options.mathFloatingPointFunctions = MTLMathFloatingPointFunctionsPrecise;
    id<MTLLibrary> compiled = [device newLibraryWithSource:source options:options error:&error];
    if (!compiled) return failed("no library", error);
    NSMutableArray *pipelines = [NSMutableArray array];
    for (uint32_t k = 0; k < *kernels; k++) [pipelines addObject:NSNull.null];
    dispatch_apply(*kernels, DISPATCH_APPLY_AUTO, ^(size_t k) {
        NSError *reason = nil;
        id<MTLFunction> function = [compiled newFunctionWithName:[NSString stringWithFormat:@"k%zu", k]];
        id made = function ? [device newComputePipelineStateWithFunction:function error:&reason] : nil;
        @synchronized(pipelines) { pipelines[k] = made ?: reason ?: [NSError errorWithDomain:@"no function" code:0 userInfo:nil]; }
    });
    for (id made in pipelines) if ([made isKindOfClass:NSError.class]) return failed("no pipeline", made);

    NSData *input = [NSData dataWithContentsOfFile:@(words[3])];
    if (input.length != threads * (8ul + 8 + 4 + 4)) { fprintf(stderr, "the input has another size\n"); return 2; }
    id<MTLBuffer> in[Inputs], out[Batch], traps[Batch];
    const void *numbers[Inputs];
    const char *from = input.bytes;
    for (int k = 0; k < Inputs; k++) {
        const size_t size = threads * (k < 2 ? 8ul : 4ul);
        in[k] = [device newBufferWithBytes:from length:size options:MTLResourceStorageModeShared];
        numbers[k] = in[k].contents;
        from += size;
    }
    for (int k = 0; k < Batch; k++) {
        out[k] = [device newBufferWithLength:threads * 8ul options:MTLResourceStorageModeShared];
        traps[k] = [device newBufferWithLength:threads * 4ul options:MTLResourceStorageModeShared];
    }
    // As in a generated kernel: the start and the end of the loop, then the
    // length of every array, a number that the program passes and the zero that
    // the bridge adds.
    const uint64_t args[] = {0, 0, threads, threads, threads, 0};

    id<MTLCommandQueue> queue = [device newCommandQueue];
    uint32_t bad = 0;
    for (uint32_t at = 0; at < *kernels; at += Batch) { @autoreleasepool {
        const uint32_t many = MIN((uint32_t)Batch, *kernels - at);
        id<MTLCommandBuffer> commands = [queue commandBuffer];
        id<MTLComputeCommandEncoder> encoder = [commands computeCommandEncoder];
        for (uint32_t k = 0; k < many; k++) {
            id<MTLComputePipelineState> pipeline = pipelines[at + k];
            [encoder setComputePipelineState:pipeline];
            for (int j = 0; j < Inputs; j++) [encoder setBuffer:in[j] offset:0 atIndex:(NSUInteger)j];
            [encoder setBytes:args length:sizeof args atIndex:Inputs];
            [encoder setBuffer:out[k] offset:0 atIndex:Inputs + 1];
            [encoder setBuffer:traps[k] offset:0 atIndex:Inputs + 2];
            const NSUInteger width = pipeline.threadExecutionWidth;
            [encoder dispatchThreadgroups:MTLSizeMake(threads / width, 1, 1) threadsPerThreadgroup:MTLSizeMake(width, 1, 1)];
        }
        [encoder endEncoding];
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        [commands addCompletedHandler:^(id<MTLCommandBuffer> ended) { (void)ended; dispatch_semaphore_signal(done); }];
        [commands commit];
        // A kernel that goes wrong may not end. Only the end of this process
        // takes the device away from it.
        if (dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, Seconds * NSEC_PER_SEC))) {
            fprintf(stderr, "kernels k%u to k%u take longer than %d s\n", at, at + many - 1, Seconds);
            _exit(2);
        }
        if (commands.status != MTLCommandBufferStatusCompleted) return failed("the device failed", commands.error);
        // A block cannot capture arrays.
        Wrong found[Batch], *wrong = found;
        const void *const *given = numbers;
        const uint64_t *words_of_loop = args;
        __strong id<MTLBuffer> *results = out, *stops = traps;
        dispatch_apply(many, DISPATCH_APPLY_AUTO, ^(size_t k) {
            wrong[k] = compare(references[at + k], given, words_of_loop, results[k].contents, stops[k].contents, threads);
        });
        for (uint32_t k = 0; k < many; k++) {
            if (!wrong[k].many) continue;
            const uint32_t i = wrong[k].first;
            printf("k%u: %u of %u threads, first %u: the device has %llu with trap %u, the CPU %llu with trap %u\n", at + k, wrong[k].many, threads, i,
                   ((const uint64_t *)out[k].contents)[i], ((const uint32_t *)traps[k].contents)[i], wrong[k].want, wrong[k].stop);
            bad++;
        }
    } }
    printf("%u kernels, %u wrong\n", *kernels, bad);
    return 0;
} }
