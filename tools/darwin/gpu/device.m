// The Metal device, queue, library and one pipeline per kernel. Everything is
// created on a serial queue, on demand, and then kept for the process.
#import "bridge.h"
#import "memory.h"
#include <stdatomic.h>
#include <stdlib.h>

enum { UNASKED, COMPILING, READY, FAILED };

// The worker writes the other fields before it publishes the status.
struct entry {
    _Atomic int status;
    id<MTLComputePipelineState> pipeline;
    struct vela_gpu_refusal refusal;
};

static struct entry *entries;
static dispatch_queue_t worker;
static id<MTLCommandQueue> queue;
static id<MTLLibrary> library;
static struct vela_gpu_refusal broken; // why no kernel can ever run
static bool opened;
static char device_name[64] = "none";
static _Atomic uint64_t setup_ns;
static _Atomic bool named;

static struct vela_gpu_refusal refusal(enum vela_gpu_reason reason, NSError *error, NSString *detail) {
    return (struct vela_gpu_refusal){ reason, (uint64_t)error.code, error ? error.localizedDescription : detail };
}

// Safe mode still allows a * b + c to fuse, which rounds once where Vela
// rounds twice. Keep the line numbers of the generated source in errors.
static NSString *source(void) {
    NSString *body = [[NSString alloc] initWithBytes:vela_gpu_source
        length:vela_gpu_source_size encoding:NSUTF8StringEncoding];
    if (vela_gpu_fails("library")) body = @"not Metal";
    return body ? [@"#pragma METAL fp contract(off)\n#line 1\n" stringByAppendingString:body] : nil;
}

static struct vela_gpu_refusal open_device(void) {
    if (@available(macOS 15.0, *)) {
        // A session without a display has no default device but may have a GPU.
        id<MTLDevice> device = MTLCreateSystemDefaultDevice() ?: MTLCopyAllDevices().firstObject;
        if (!device || vela_gpu_fails("device")) return refusal(VELA_GPU_DEVICE, nil, @"no Metal device");
        // Exact results were only established for Apple silicon.
        if (![device supportsFamily:MTLGPUFamilyApple7])
            return refusal(VELA_GPU_DEVICE, nil, @"not an Apple silicon GPU");
        queue = [device newCommandQueue];
        if (!queue || vela_gpu_fails("queue")) return refusal(VELA_GPU_DEVICE, nil, @"no command queue");
        NSString *name = [device.name stringByReplacingOccurrencesOfString:@" " withString:@"_"];
        strlcpy(device_name, name.UTF8String, sizeof device_name);
        atomic_store(&named, true);

        MTLCompileOptions *options = [MTLCompileOptions new];
        options.mathMode = MTLMathModeSafe;
        options.mathFloatingPointFunctions = MTLMathFloatingPointFunctionsPrecise;
        NSString *text = source();
        if (!text) return refusal(VELA_GPU_LIBRARY, nil, @"the source is not UTF-8");
        NSError *error = nil;
        library = [device newLibraryWithSource:text options:options error:&error];
        if (!library) return refusal(VELA_GPU_LIBRARY, error, nil);
        vela_gpu_memory_open(device);
        return refusal(VELA_GPU_ACCEPTED, nil, nil);
    }
    return refusal(VELA_GPU_DEVICE, nil, @"macOS 15 or later is required");
}

static struct vela_gpu_refusal compile(uint64_t index, struct entry *entry) {
    if (!opened) {
        broken = open_device();
        opened = true;
    }
    if (broken.reason) return broken;
    id<MTLFunction> function = [library newFunctionWithName:@(vela_gpu_kernels[index].name)];
    if (!function || vela_gpu_fails("pipeline")) return refusal(VELA_GPU_PIPELINE, nil, @"the function is missing");
    NSError *error = nil;
    entry->pipeline = [library.device newComputePipelineStateWithFunction:function error:&error];
    return refusal(entry->pipeline ? VELA_GPU_ACCEPTED : VELA_GPU_PIPELINE,
                   entry->pipeline ? nil : error, nil);
}

// Runs only on the worker queue.
static void prepare(uint64_t index) {
    struct entry *entry = &entries[index];
    if (atomic_load(&entry->status) >= READY) return;
    @autoreleasepool {
        uint64_t began = vela_gpu_clock();
        entry->refusal = compile(index, entry);
        atomic_fetch_add(&setup_ns, vela_gpu_clock() - began);
    }
    atomic_store(&entry->status, entry->refusal.reason ? FAILED : READY);
}

id<MTLComputePipelineState> vela_gpu_pipeline(uint64_t index, bool wait,
                                              struct vela_gpu_refusal *why) {
    if (!worker) {
        worker = dispatch_queue_create("vela.gpu", dispatch_queue_attr_make_with_qos_class(
            DISPATCH_QUEUE_SERIAL, QOS_CLASS_USER_INITIATED, 0));
        entries = calloc(vela_gpu_kernel_count, sizeof *entries);
        if (!entries) vela_gpu_stop("out of memory");
    }
    struct entry *entry = &entries[index];
    int status = atomic_load(&entry->status);
    if (status < READY && wait) {
        dispatch_sync(worker, ^{ prepare(index); });
        status = atomic_load(&entry->status);
    } else if (status == UNASKED) {
        // The worker may finish first, so never overwrite what it stored.
        int expected = UNASKED;
        atomic_compare_exchange_strong(&entry->status, &expected, COMPILING);
        dispatch_async(worker, ^{ prepare(index); });
        status = COMPILING;
    }
    if (status == READY) return entry->pipeline;
    *why = status == FAILED ? entry->refusal : refusal(VELA_GPU_COMPILING, nil, nil);
    return nil;
}

void vela_gpu_retire(uint64_t index, struct vela_gpu_refusal refusal) {
    entries[index].refusal = refusal;
    atomic_store(&entries[index].status, FAILED);
}

id<MTLCommandQueue> vela_gpu_queue(void) { return queue; }
const char *vela_gpu_device_name(void) { return atomic_load(&named) ? device_name : "none"; }
uint64_t vela_gpu_setup_ns(void) { return atomic_load(&setup_ns); }
