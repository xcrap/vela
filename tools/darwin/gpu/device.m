// The Metal device, queue, libraries and one pipeline per kernel. They are
// created once, on other threads, and then kept for the process.
#import "bridge.h"
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

struct entry {
    bool settled; // the pipeline or the refusal is final
    bool asked;   // by the program, for the test of a failed pipeline
    id<MTLComputePipelineState> pipeline;
    struct vela_gpu_refusal refusal;
};

// Everything below is written under the lock, or before the setup threads
// exist. A settled entry no longer changes, except in vela_gpu_retire.
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static struct entry *entries;
static id<MTLCommandQueue> queue;
static char device_name[64] = "none";
static uint64_t setup_began, setup_ns; // setup_ns is 0 until the last kernel is compiled
static bool finished;
static id<MTLLibrary> libraries[VELA_GPU_LIBRARIES]; // only during setup

static struct vela_gpu_refusal refuse(enum vela_gpu_reason reason, NSError *error, const char *detail) {
    if (error) detail = strdup(error.localizedDescription.UTF8String ?: "unknown");
    return (struct vela_gpu_refusal){ reason, (uint64_t)error.code, detail };
}

// Safe mode still allows a * b + c to fuse, which rounds once where Vela
// rounds twice. Keep the line numbers of the generated source in errors.
static NSString *source(uint64_t library) {
    NSMutableData *text = [NSMutableData new];
    void (^add)(const char *) = ^(const char *line) { [text appendBytes:line length:strlen(line)]; };
    add("#pragma METAL fp contract(off)\n");
    const char *at = vela_gpu_source;
    uint64_t line = 1;
    bool inside = false;
    for (uint64_t i = 0; i < vela_gpu_piece_count; i++) {
        const struct vela_gpu_piece *piece = &vela_gpu_pieces[i];
        bool needed = piece->libraries >> library & 1;
        if (needed && !inside) add([NSString stringWithFormat:@"#line %llu\n", line].UTF8String);
        if (needed) [text appendBytes:at length:piece->size];
        inside = needed;
        for (const char *end = at + piece->size; at < end; at++) line += *at == '\n';
    }
    return [[NSString alloc] initWithData:text encoding:NSUTF8StringEncoding];
}

// Exact results were only established for Apple silicon, whose Macs have one
// GPU. Asking for the system default device also asks the window server which
// one drives the display, which takes longer than all other steps together.
//
// Kernels that combine values also need Apple7 itself, for simd_sum and the
// like. Source: a search excerpt of Apple's Metal Feature Set Tables, row
// "SIMD-scoped reduction operations", and Apple's tech talk on the A14, which
// introduces them with that family. Nobody has checked the table itself.
static id<MTLDevice> find_device(struct vela_gpu_refusal *refusal) {
    NSArray<id<MTLDevice>> *devices = vela_gpu_fails("device") ? @[] : MTLCopyAllDevices();
    bool unsupported = vela_gpu_fails("family");
    for (id<MTLDevice> device in devices)
        if (!unsupported && [device supportsFamily:MTLGPUFamilyApple7]) return device;
#ifdef VELA_GPU_TEST
    // To try the tests on a virtual Mac. What they find there says nothing
    // about a program, which refuses such a device.
    if (devices.count && getenv("VELA_GPU_ANY_DEVICE")) return devices[0];
#endif
    // A virtual Mac can have a device of another family.
    NSString *why = @"no Metal device";
    if (devices.count)
        why = [NSString stringWithFormat:@"unsupported device %@, which lacks Apple7", devices[0].name];
    *refusal = refuse(VELA_GPU_DEVICE, nil, strdup(why.UTF8String));
    return nil;
}

// Metal reads the text of one library on a single core, which takes most of a
// first start with many kernels. Several libraries at once take less time. If
// one of them fails, no kernel runs, as if they were one.
static struct vela_gpu_refusal open_libraries(void) {
    if (@available(macOS 15.0, *)) {
        struct vela_gpu_refusal refusal = { .reason = VELA_GPU_ACCEPTED };
        id<MTLDevice> device = find_device(&refusal);
        if (!device) return refusal;
        id<MTLCommandQueue> created = [device newCommandQueue];
        if (!created || vela_gpu_fails("queue")) return refuse(VELA_GPU_DEVICE, nil, "no command queue");
        pthread_mutex_lock(&lock);
        queue = created;
        strlcpy(device_name, device.name.UTF8String, sizeof device_name);
        for (char *c = device_name; *c; c++) if (*c == ' ') *c = '_';
        pthread_mutex_unlock(&lock);

        MTLCompileOptions *options = [MTLCompileOptions new];
        options.mathMode = MTLMathModeSafe;
        options.mathFloatingPointFunctions = MTLMathFloatingPointFunctionsPrecise;
        uint64_t used = 0, count = 0;
        for (uint64_t i = 0; i < vela_gpu_piece_count; i++) used |= vela_gpu_pieces[i].libraries;
        while (count < VELA_GPU_LIBRARIES && used >> count) count++;
        NSString *instead = vela_gpu_fails("library") ? @"not Metal" : nil;
        struct vela_gpu_refusal *refusals = calloc(MAX(count, 1), sizeof *refusals);
        if (!refusals) vela_gpu_stop("out of memory");
        dispatch_apply(count, DISPATCH_APPLY_AUTO, ^(size_t i) {
            @autoreleasepool {
                NSString *text = instead ?: source(i);
                NSError *error = nil;
                if (text) libraries[i] = [device newLibraryWithSource:text options:options error:&error];
                if (!text) refusals[i] = refuse(VELA_GPU_LIBRARY, nil, "the source is not UTF-8");
                else if (!libraries[i]) refusals[i] = refuse(VELA_GPU_LIBRARY, error, NULL);
            }
        });
        for (uint64_t i = 0; i < count && !refusal.reason; i++) refusal = refusals[i];
        free(refusals);
        if (refusal.reason) return refusal;
        vela_gpu_memory_open(device);
        return refuse(VELA_GPU_ACCEPTED, nil, NULL);
    }
    return refuse(VELA_GPU_DEVICE, nil, "macOS 15 or later is required");
}

static void settle(uint64_t index, struct entry entry) {
    pthread_mutex_lock(&lock);
    entries[index] = entry;
    pthread_cond_broadcast(&changed);
    pthread_mutex_unlock(&lock);
}

// Return false if the compiler, which is a process of its own, crashed. Any
// of the kernels that it had in hand can be the reason.
//
// Metal remembers each of them as broken and would repeat the error. Another
// limit for the threads of a group makes it a different pipeline.
static bool compile(uint64_t index, bool again) {
    struct entry entry = { .settled = true };
    id<MTLFunction> function = nil;
    for (uint64_t i = 0; i < VELA_GPU_LIBRARIES && !function; i++)
        function = [libraries[i] newFunctionWithName:@(vela_gpu_kernels[index].name)];
    NSError *error = nil;
    if (function) {
        MTLComputePipelineDescriptor *wanted = [MTLComputePipelineDescriptor new];
        wanted.computeFunction = function;
        if (again) wanted.maxTotalThreadsPerThreadgroup = 256;
        entry.pipeline = [function.device newComputePipelineStateWithDescriptor:wanted
                                                                        options:MTLPipelineOptionNone
                                                                     reflection:nil
                                                                          error:&error];
    }
    if (!entry.pipeline)
        entry.refusal = refuse(VELA_GPU_PIPELINE, error, function ? "no pipeline" : "the function is missing");
    if (vela_gpu_fails("compiler"))
        entry = (struct entry){ .settled = true, .refusal = { VELA_GPU_PIPELINE, MTLLibraryErrorInternal, "crashed" } };
    if (!again && entry.refusal.code == MTLLibraryErrorInternal) return false;
    settle(index, entry);
    return true;
}

// Compile every kernel at once. macOS compiles them in parallel, so all take
// little longer than one, and a program tends to need the others soon. After
// a crash, those that were lost get another chance one by one.
static void prepare(void) {
    if (vela_gpu_fails("slow")) usleep(200000);
    struct vela_gpu_refusal broken = open_libraries();
    bool *lost = calloc(vela_gpu_kernel_count, sizeof *lost);
    if (!lost) vela_gpu_stop("out of memory");
    dispatch_apply(vela_gpu_kernel_count, DISPATCH_APPLY_AUTO, ^(size_t index) {
        // A batch may use any kernel, so its own records wait for all.
        if (vela_gpu_kernels[index].flags & (VELA_GPU_BEGIN | VELA_GPU_END)) return;
        @autoreleasepool {
            if (broken.reason) settle(index, (struct entry){ .settled = true, .refusal = broken });
            else lost[index] = !compile(index, false);
        }
    });
    for (uint64_t index = 0; index < vela_gpu_kernel_count; index++)
        if (lost[index]) compile(index, true);
    free(lost);
    for (uint64_t i = 0; i < VELA_GPU_LIBRARIES; i++) libraries[i] = nil;
    for (uint64_t index = 0; index < vela_gpu_kernel_count; index++)
        if (vela_gpu_kernels[index].flags & (VELA_GPU_BEGIN | VELA_GPU_END))
            settle(index, (struct entry){ .settled = true, .refusal = broken });
    pthread_mutex_lock(&lock);
    setup_ns = vela_gpu_clock() - setup_began;
    pthread_mutex_unlock(&lock);
}

void vela_gpu_begin_setup(void) {
    if (entries) return;
    entries = calloc(vela_gpu_kernel_count, sizeof *entries);
    if (!entries) vela_gpu_stop("out of memory");
    setup_began = vela_gpu_clock();
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        @autoreleasepool { prepare(); }
        pthread_mutex_lock(&lock);
        finished = true;
        pthread_cond_broadcast(&changed);
        pthread_mutex_unlock(&lock);
    });
}

void vela_gpu_finish_setup(void) {
    pthread_mutex_lock(&lock);
    while (entries && !finished) pthread_cond_wait(&changed, &lock);
    pthread_mutex_unlock(&lock);
}

id<MTLComputePipelineState> vela_gpu_pipeline(uint64_t index, uint64_t patience_ns,
                                              struct vela_gpu_refusal *refusal) {
    vela_gpu_begin_setup();
    pthread_mutex_lock(&lock);
    while (!entries[index].settled) {
        // Counted from the start of setup, all waits of a program together last
        // no longer than that of its most patient loop.
        uint64_t elapsed = vela_gpu_clock() - setup_began;
        if (elapsed >= patience_ns) break;
        // macOS may end a wait late by half its length, so take short ones.
        uint64_t left = MIN(patience_ns - elapsed, 2 * NSEC_PER_MSEC);
        struct timespec limit = { (time_t)(left / NSEC_PER_SEC), (long)(left % NSEC_PER_SEC) };
        pthread_cond_timedwait_relative_np(&changed, &lock, &limit);
    }
    struct entry *known = &entries[index];
    if (known->pipeline && !known->asked) {
        // Count kernels in the order of their use. They compile in any order.
        known->asked = true;
        if (vela_gpu_fails("pipeline")) {
            known->pipeline = nil;
            known->refusal = refuse(VELA_GPU_PIPELINE, nil, "no pipeline");
        }
    }
    struct entry entry = *known;
    pthread_mutex_unlock(&lock);
    *refusal = entry.settled ? entry.refusal : refuse(VELA_GPU_COMPILING, nil, NULL);
    return entry.pipeline;
}

void vela_gpu_retire(uint64_t index, struct vela_gpu_refusal refusal) {
    settle(index, (struct entry){ .settled = true, .refusal = refusal });
}

id<MTLCommandQueue> vela_gpu_queue(void) { return queue; }

// Setup may still run when the process exits. Then this is the time so far.
uint64_t vela_gpu_setup(char *name, size_t size) {
    pthread_mutex_lock(&lock);
    strlcpy(name, device_name, size);
    uint64_t elapsed = setup_ns || !entries ? setup_ns : vela_gpu_clock() - setup_began;
    pthread_mutex_unlock(&lock);
    return elapsed;
}
