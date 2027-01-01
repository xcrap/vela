// The runtime controls of a flagged build and everything it prints. This file
// also runs in forked workers, where Objective-C may not be used.
#import "bridge.h"
#include <ctype.h>
#include <dlfcn.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

enum vela_gpu_mode vela_gpu_mode;
bool vela_gpu_forked;
static bool tracing, summarized;
static uint64_t dispatches, fallbacks;
static uint32_t *reported; // for each kernel, one bit per reason printed

static const char *const names[] = {
    [VELA_GPU_ACCEPTED] = "none",
    [VELA_GPU_SWITCHED_OFF] = "off",
    [VELA_GPU_FORKED] = "fork",
    [VELA_GPU_COST] = "cost",
    [VELA_GPU_COMPILING] = "compiling",
    [VELA_GPU_DEVICE] = "device",
    [VELA_GPU_LIBRARY] = "library",
    [VELA_GPU_PIPELINE] = "pipeline",
    [VELA_GPU_EXTENT] = "range",
    [VELA_GPU_ARGUMENTS] = "arguments",
    [VELA_GPU_MEMORY] = "memory",
    [VELA_GPU_COMMAND] = "command",
    [VELA_GPU_FAULTED] = "fault",
    [VELA_GPU_BACKOFF] = "backoff",
    [VELA_GPU_ABANDONED] = "abandoned",
};

uint64_t vela_gpu_clock(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW); }

// One write per line, so lines from worker processes never interleave.
static void say(const char *format, ...) __attribute__((format(printf, 1, 2)));
static void say(const char *format, ...) {
    char line[1024];
    va_list values;
    va_start(values, format);
    int size = vsnprintf(line, sizeof line - 1, format, values);
    va_end(values);
    if (size < 0) return;
    size_t length = MIN((size_t)size, sizeof line - 2);
    line[length] = '\n';
    (void)!write(STDERR_FILENO, line, length + 1);
}

// The child has the parent's Metal objects but none of the threads and
// connections behind them. It also starts its own counters.
static void child(void) {
    vela_gpu_forked = true;
    summarized = false;
    dispatches = fallbacks = 0;
    if (reported) memset(reported, 0, vela_gpu_kernel_count * sizeof *reported);
}

// The linker prefers this to the fork in libSystem. A child dies at once if
// another thread was initializing a system library, as Metal setup does, so
// let setup finish first. A pthread_atfork handler cannot wait for it: setup
// registers handlers of its own, and fork holds their lock by then. Only the
// objects of this program see it. System libraries keep their own.
__attribute__((visibility("hidden"))) pid_t fork(void) {
    static pid_t (*real)(void);
    if (!real) real = (pid_t (*)(void))dlsym(RTLD_NEXT, "fork");
    vela_gpu_finish_setup();
    return real();
}

__attribute__((constructor)) static void start(void) {
    const char *mode = getenv("VELA_GPU"), *trace = getenv("VELA_GPU_TRACE");
    if (!mode || !*mode) vela_gpu_mode = VELA_GPU_AUTO;
    else if (!strcmp(mode, "off")) vela_gpu_mode = VELA_GPU_OFF;
    else if (!strcmp(mode, "force")) vela_gpu_mode = VELA_GPU_FORCE;
    else if (!strcmp(mode, "require")) vela_gpu_mode = VELA_GPU_REQUIRE;
    else {
        // A misspelled "require" must not pass for a device run.
        say("vela-gpu: VELA_GPU must be off, force or require");
        _exit(70);
    }
    tracing = trace && *trace && strcmp(trace, "0");
    if (tracing) reported = calloc(vela_gpu_kernel_count, sizeof *reported);
    pthread_atfork(NULL, NULL, child);
    atexit(vela_gpu_exit);
}

void vela_gpu_dispatched(uint64_t index, uint64_t n, struct vela_gpu_progress done,
                         uint64_t wall_ns, const struct vela_gpu_use *use) {
    dispatches++;
    if (!tracing) return;
    const struct vela_gpu_kernel *kernel = &vela_gpu_kernels[index];
    char pieces[32] = "";
    if (done.pieces > 1) snprintf(pieces, sizeof pieces, " pieces=%llu", done.pieces);
    say("vela-gpu: dispatch kernel=%s place=%s n=%llu gpu_ns=%llu wall_ns=%llu "
        "zero_copy=%u copied_bytes=%llu%s",
        kernel->name, kernel->place, n, done.gpu_ns, wall_ns,
        use->zero_copy, use->copied_bytes, pieces);
}

void vela_gpu_batched(uint64_t index, uint64_t steps, struct vela_gpu_progress done,
                      uint64_t wall_ns, const struct vela_gpu_use *use) {
    dispatches += done.loops;
    if (!tracing) return;
    say("vela-gpu: batch place=%s steps=%llu dispatches=%llu gpu_ns=%llu wall_ns=%llu "
        "zero_copy=%u copied_bytes=%llu",
        vela_gpu_kernels[index].place, steps, done.loops, done.gpu_ns, wall_ns,
        use->zero_copy, use->copied_bytes);
}

// A loop can be refused a million times for the same lasting reason. Print
// that once per kernel. Each fault is a separate event, and so is the start of
// each pause after one, which has a code.
static bool repeats(uint64_t index, struct vela_gpu_refusal refusal) {
    enum vela_gpu_reason reason = refusal.reason;
    if (reason == VELA_GPU_BACKOFF) return !refusal.code;
    if (reason == VELA_GPU_FAULTED || !reported) return false;
    uint32_t bit = 1u << reason;
    bool seen = reported[index] & bit;
    reported[index] |= bit;
    return seen;
}

static void explain(uint64_t index, struct vela_gpu_refusal refusal) {
    const struct vela_gpu_kernel *kernel = &vela_gpu_kernels[index];
    const char *reason = names[refusal.reason];
    bool batch = kernel->flags & VELA_GPU_BEGIN;
    if (tracing && !repeats(index, refusal)) {
        // The values of a trace line contain no spaces.
        char detail[300] = "";
        if (refusal.detail) strlcpy(detail, refusal.detail, sizeof detail);
        for (char *c = detail; *c; c++) if (isspace((unsigned char)*c)) *c = '_';
        say("vela-gpu: fallback kernel=%s place=%s reason=%s code=%llu%s%s",
            batch ? "batch" : kernel->name, kernel->place, reason, refusal.code,
            *detail ? " detail=" : "", detail);
    }
    if (vela_gpu_mode != VELA_GPU_REQUIRE || batch) return;
    char message[700];
    snprintf(message, sizeof message,
             "VELA_GPU=require, but the loop in %s (%s) did not complete on the device: %s %llu%s%.400s",
             kernel->place, kernel->name, reason, refusal.code,
             refusal.detail ? ", " : "", refusal.detail ? refusal.detail : "");
    vela_gpu_stop(message);
}

void vela_gpu_refuse(uint64_t index, struct vela_gpu_refusal refusal) {
    fallbacks++;
    if (tracing || vela_gpu_mode == VELA_GPU_REQUIRE) explain(index, refusal);
}

#ifdef VELA_GPU_TEST
bool vela_gpu_fails(const char *point) {
    const char *wanted = getenv("VELA_GPU_FAIL");
    size_t length = strlen(point);
    if (!wanted || strncmp(wanted, point, length)) return false;
    if (wanted[length] && wanted[length] != ':') return false;
    static _Atomic uint64_t seen; // only one point is active
    uint64_t which = wanted[length] ? strtoull(wanted + length + 1, NULL, 10) : 1;
    return ++seen == which || !which;
}
#endif

_Noreturn void vela_gpu_stop(const char *message) {
    say("vela-gpu: %s", message);
    vela_gpu_exit();
    _exit(70);
}

void vela_gpu_exit(void) {
    if (!tracing || summarized) return;
    summarized = true;
    // A worker that was never offered a loop has nothing to report.
    if (vela_gpu_forked && !fallbacks) return;
    char device[64] = "none";
    uint64_t setup = vela_gpu_forked ? 0 : vela_gpu_setup(device, sizeof device);
    say("vela-gpu: summary device=%s dispatches=%llu fallbacks=%llu setup_ns=%llu",
        device, dispatches, fallbacks, setup);
}
