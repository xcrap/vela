// The command buffers of one loop or one batch, in order. Each is kept to
// some tens of milliseconds, so that the screen stays responsive and macOS
// never takes a long loop for a hang. A longer loop runs in pieces of its
// outer range, sized by what the device needed for the pieces before.
#import "bridge.h"
#include <stdlib.h>

// A command buffer ends after this many loops. The first ones are short, to
// give the device something to do while the program records the rest.
enum { FIRST = 4, LONGEST = 128, IN_FLIGHT = 4 };
static const double TARGET_NS = 40e6;
// Loops that need no more than this many times the target stay whole.
static const double PATIENCE = 2.5;
// A piece with fewer threads than this wastes time at its end.
static const double THREADS = 16384;
// And with fewer than this it would not even end sooner. An M4 Pro takes as
// long for one thread as for 4,096.
static const double FULL = 4096;
// An operation of a single thread took 3.4 ns at the full clock of 1,578 MHz
// and 16 ns at the lowest, 338 MHz. Dispatches of 20 ms and more stayed below
// 6, as the clock rises meanwhile.
static const double THREAD_NS = 5;
// No piece may hold the device for longer than this, even if all its threads
// take as long as they possibly can: the first pieces, and those that follow a
// measured one. Most threads need a small part of that time, but the next ones
// can need a thousand times as much as the last, for example behind the masked
// half of an image. Where all lengths are known, the longest time is often near
// the real one, and ordinary loops such as a matrix product of 2,048 by 2,048
// stay far below one second. For the others 5 seconds are a compromise, since
// each further piece took up to 2 ms on a busy machine: the first run of a
// Mandelbrot of 4,095 by 4,095 took 100 ms without a limit, 150 to 290 with
// this one and 1,450 with half a second.
static const double EARLY_NS = 500e6, LATE_NS = 1e9, LATE_UNKNOWN_NS = 5e9;
// A grid with fewer rows than this is cut across its columns.
enum { FEW_ROWS = 64 };
// Device time for one estimated operation before any was measured. The
// examples need between a third and all of this.
static const double USUAL_RATE = 0.01;
// How much longer than in the tables of the planner a first run may take. They
// hold for the full clock of an M4 Pro. A first run often starts at the lowest,
// where some loops of 20 ms took twice as long. And a base M1 is assumed to need
// four times as long. Nobody has measured one.
static const double MARGIN = 2 * 4;

struct flight {
    id<MTLCommandBuffer> commands;
    double work, expected_ns;
    uint64_t kernel; // if it holds one loop or a piece of one, otherwise NONE
    bool piece;
};
static const uint64_t NONE = UINT64_MAX;

static struct flight flights[IN_FLIGHT];
static id<MTLCommandBuffer> current;
static id<MTLComputeCommandEncoder> encoder;
static double *rates; // measured for whole loops, 0 if unknown

static struct {
    uint32_t oldest, flying, recorded, limit;
    uint64_t kernel;
    double work, expected_ns, worst_ns; // in the current command buffer, without scale
    double scale;             // how far this batch is from its estimates
    double piece_ns, piece_work, pace; // of the loop now in pieces
    struct vela_gpu_progress done;
    struct vela_gpu_refusal broken;
} stream;

double vela_gpu_thread_ns(uint64_t work, MTLSize grid) {
    return work / ((double)grid.width * grid.height) * THREAD_NS;
}

// How often a thread may run its iteration. Few start over, so this matters for
// the longest time of a loop and not for the usual one.
static double turns(uint64_t index) { return vela_gpu_kernels[index].flags & VELA_GPU_TWICE ? 2 : 1; }

// What it takes longer to clear the tables of a group and add them to the array.
static const double TABLE_NS = 20000;

double vela_gpu_hold_ns(uint64_t index, uint64_t work, MTLSize grid, uint64_t share) {
    const struct vela_gpu_kernel *kernel = &vela_gpu_kernels[index];
    double each = work / ((double)grid.width * grid.height);
    double tables = index && kernel->table == index ? TABLE_NS : 0;
    return tables + turns(index) * ((double)share * kernel->fixed_ns + each * kernel->operation_ns);
}

// Iterations that may take long by themselves do not share a command buffer
// with other loops, nor with more of their own than run at once, unless a
// measurement showed that they are faster than that.
static bool slow(uint64_t index, uint64_t work, MTLSize grid, uint64_t share) {
    return vela_gpu_hold_ns(index, work, grid, share) > PATIENCE * TARGET_NS;
}

// The longest that a thread can take, with a whole budget on top where the
// estimate is no upper bound. A loop of unknown length that was fast in its
// last run counts as harmless, because even the limit of 5 seconds made later
// runs take up to three times as long. Its data may have changed.
static double worst_ns(uint64_t index, uint64_t work, MTLSize grid, uint64_t share) {
    const struct vela_gpu_kernel *kernel = &vela_gpu_kernels[index];
    if (kernel->flags & VELA_GPU_BOUNDED) return vela_gpu_hold_ns(index, work, grid, share);
    return rates[index] > 0 ? 0 : turns(index) * kernel->fixed_ns + VELA_GPU_THREAD_NS;
}

static double late_ns(uint64_t index) {
    return vela_gpu_kernels[index].flags & VELA_GPU_BOUNDED ? LATE_NS : LATE_UNKNOWN_NS;
}

// How many threads cannot exceed a limit, in full rounds of the device.
static double crowd(double worst, double limit) { return MAX(floor(limit / worst), 1) * FULL; }

static double target_ns(void) {
#ifdef VELA_GPU_TEST
    const char *wanted = getenv("VELA_GPU_PIECE_NS");
    if (wanted) return strtod(wanted, NULL);
#endif
    return TARGET_NS;
}

static bool refuse(struct vela_gpu_refusal refusal) {
    if (!stream.broken.reason) stream.broken = refusal;
    return false;
}

static void finish_oldest(void) {
    struct flight *flight = &flights[stream.oldest];
    id<MTLCommandBuffer> commands = flight->commands;
    flight->commands = nil;
    stream.oldest = (stream.oldest + 1) % IN_FLIGHT;
    stream.flying--;
    [commands waitUntilCompleted];
    if (commands.status != MTLCommandBufferStatusCompleted || vela_gpu_fails("command"))
        refuse(vela_gpu_command_failure(commands));
    uint32_t code = *vela_gpu_fault_word();
    if (code) refuse((struct vela_gpu_refusal){ .reason = VELA_GPU_FAULTED, .code = code,
        .detail = code == VELA_GPU_FAULT_LONG ? "an iteration ran too long" : NULL });
    double ns = MAX((commands.GPUEndTime - commands.GPUStartTime) * 1e9, 1);
    stream.done.gpu_ns += (uint64_t)ns;
    if (stream.broken.reason) return;
    // Even an empty command buffer takes some microseconds. Without a
    // correction, a small loop makes a large one look too slow. That costs an
    // extra piece. Too fast would be worse, since it could then run whole.
    if (flight->kernel == NONE) stream.scale = ns / flight->expected_ns;
    else rates[flight->kernel] = ns / flight->work;
    if (!flight->piece) return;
    stream.pace = ns / flight->work;
    stream.piece_ns += ns;
    stream.piece_work += flight->work;
    rates[flight->kernel] = stream.piece_ns / stream.piece_work;
}

static void submit(bool piece) {
    if (stream.flying == IN_FLIGHT) finish_oldest();
    [encoder endEncoding];
    [current commit];
    flights[(stream.oldest + stream.flying++) % IN_FLIGHT] =
        (struct flight){ current, stream.work, stream.expected_ns, stream.kernel, piece };
    encoder = nil;
    current = nil;
    stream.recorded = 0;
    stream.work = stream.expected_ns = stream.worst_ns = 0;
    stream.limit = MIN(stream.limit * 2, LONGEST);
}

static bool record(uint64_t index, MTLSize grid, id<MTLComputePipelineState> pipeline,
                   const struct vela_gpu_call *call, double work) {
    if (!current) current = vela_gpu_open_commands(&encoder);
    if (!current) return refuse((struct vela_gpu_refusal){ .reason = VELA_GPU_COMMAND });
    // The encoder runs its loops in order, each after the writes of the one
    // before. So do tracked buffers from one command buffer to the next.
    vela_gpu_encode(encoder, index, grid, pipeline, call);
    stream.kernel = stream.recorded++ ? NONE : index;
    stream.work += work;
    stream.expected_ns += MAX(work * (rates[index] > 0 ? rates[index] : USUAL_RATE), vela_gpu_thread_ns(work, grid));
    return true;
}

// How many threads cannot hold any device for too long, even in a first run.
static double harmless(double worst) { return crowd(MARGIN * worst, PATIENCE * target_ns()); }

// One piece runs while the next one waits behind it, so the device is never
// idle. The size of a piece follows the measured time of the one before the
// last. Rows can differ a lot, so it grows slowly and shrinks at once, but
// not below the number of threads that fills the device.
//
// A loop that runs for the first time has no measured rate. Its estimate may
// be far too low, as for an inner while loop. So it starts with two small
// pieces and takes a quarter at most at a time. Where the planner vouches for
// the estimate, the rows can only differ by what they skip, and the pieces
// grow faster and without that limit. What a piece could take at worst limits
// it in both cases.
//
// The cores run dry at the end of each piece, which costs about the time of
// half the threads that fill them. Where that would be over some 3%, because
// few threads do much work each, pieces may be longer.
//
// Uneven rows cost more, since each piece waits for its longest thread. Each
// further piece of a Mandelbrot of 512 by 512 took 4 ms longer with 40,000
// turns and 15 ms with 190,000. Buffers without hazard tracking let pieces
// overlap, but that saved only 15 to 35% of it.
//
// An idea that nobody has built: give each thread a share of the budget instead
// of cutting a loop of unknown length into pieces. The share is the time that
// the whole loop may hold the device, divided by its rounds of 4,096 threads,
// so 3,200 operations for 16 million iterations and a half second. An iteration
// that runs out marks itself in a bit field, and the bridge runs only those
// again, fewer at a time and with larger shares. That would also cover a later
// run that stays whole today. It only works if an iteration stores nothing
// before the end of its last long loop, since the second attempt would
// otherwise meet the results of the first. A counter that all threads share
// would be worse, as the first threads could leave nothing for the others.
static void split(uint64_t index, MTLSize grid, id<MTLComputePipelineState> pipeline,
                  struct vela_gpu_call *call, double work, double rate, double fewest, bool guess) {
    bool two = vela_gpu_kernels[index].dims == 2;
    bool bounded = vela_gpu_kernels[index].flags & VELA_GPU_BOUNDED;
    // The rows of a piece are iterations of the outer range, or of the inner
    // one where the outer one has too few. The shader adds the start of each.
    // So is one with rows that could take too long.
    double worst = worst_ns(index, work, grid, call->share), early = crowd(worst, EARLY_NS), late = crowd(worst, late_ns(index));
    bool across = two && grid.width > grid.height && (grid.height < FEW_ROWS || grid.width > early);
    uint64_t rows = two && !across ? grid.height : grid.width;
    uint64_t breadth = across ? grid.height : two ? grid.width : 1;
    uint64_t *first = &call->words[across ? 3 : 1], start = *first, end = first[1];
    // Only the columns of a version with tables hold several iterations.
    uint64_t share = two && !across ? 1 : call->share;
    double row = work / rows, target = target_ns(), average = guess ? 0 : rate;
    double least = fewest / breadth;
    double most = guess ? MAX(work / 64, harmless(worst) / breadth * row) : target / 2 / rate;
    if (guess && (!bounded || slow(index, work, grid, call->share))) most = least * row;
    most = MIN(most, early / breadth * row);
    double largest = MIN(guess && !bounded ? work / 4 : work, late / breadth * row);
    double quick = guess && bounded ? 8 : 4;
    if (current) submit(false);
    stream.piece_ns = stream.piece_work = stream.pace = 0;
    for (uint64_t at = 0; at < rows && !stream.broken.reason;) {
        uint64_t count = (uint64_t)MIN(MAX(MAX(most / row, least), 1), rows - at);
        MTLSize piece = two && !across ? MTLSizeMake(breadth, count, 1) : MTLSizeMake(count, breadth, 1);
        *first = start + at * share;
        if (call->share > 1 || vela_gpu_kernels[index].table == index) first[1] = MIN(end, start + (at + count) * share);
        if (!record(index, piece, pipeline, call, count * row)) return;
        submit(true);
        stream.done.pieces++;
        at += count;
        while (stream.flying > 1) finish_oldest();
        if (!(stream.pace > 0)) continue;
        // The rows ahead may need more than the last ones. Assume at least
        // the average of earlier runs, and grow in steps without one.
        double grown = most * (most * stream.pace < target / 8 ? quick : 2);
        double slowest = MAX(stream.pace, average), efficient = 16 * least * row * slowest;
        double longest = MIN(MAX(target, efficient), PATIENCE * target);
        most = MIN(MIN(grown, largest), longest / slowest);
        // A piece that stays short even if its rows are a thousand times
        // slower than the last ones needs no such care.
        most = MIN(MAX(most, PATIENCE * target / 1000 / slowest), largest);
    }
}

void vela_gpu_stream_open(void) {
    if (!rates) rates = calloc(vela_gpu_kernel_count, sizeof *rates);
    if (!rates) vela_gpu_stop("out of memory");
    *vela_gpu_fault_word() = 0;
    memset(&stream, 0, offsetof(typeof(stream), broken));
    stream.broken = (struct vela_gpu_refusal){ .reason = VELA_GPU_ACCEPTED };
    stream.limit = FIRST;
    stream.scale = 1;
}

bool vela_gpu_stream_add(uint64_t index, uint64_t work, MTLSize grid,
                         id<MTLComputePipelineState> pipeline, struct vela_gpu_call *call) {
    if (stream.broken.reason) return false;
    double rate = (rates[index] > 0 ? rates[index] : USUAL_RATE) * stream.scale;
    double expected = MAX(work, 1) * rate, target = target_ns();
    bool guess = !(rates[index] > 0), bounded = vela_gpu_kernels[index].flags & VELA_GPU_BOUNDED;
    double threads = grid.width * (double)grid.height;
    double worst = worst_ns(index, work, grid, call->share), early = crowd(worst, EARLY_NS);
    double fewest = MIN(expected > PATIENCE * target ? FULL : THREADS, early);
    bool lone = slow(index, work, grid, call->share);
    bool small = threads <= (lone ? FULL : MIN(2 * fewest - 1, early));
    bool quick = guess ? bounded && threads <= harmless(worst) : expected <= PATIENCE * target;
    bool whole = small || (quick && threads <= crowd(worst, late_ns(index)));
    // Several loops without a measured rate could add up to too much, even
    // small ones if their length is unknown. Alone, this one also gets its
    // rate for the next time.
    bool alone = whole && guess && (!bounded || !small);
    worst *= ceil(threads / FULL);
    @autoreleasepool {
        stream.done.loops++;
        if (current && (alone || lone || stream.worst_ns + worst > late_ns(index))) submit(false);
        if (!whole) split(index, grid, pipeline, call, MAX(work, 1), rate, fewest, guess);
        else if (record(index, grid, pipeline, call, MAX(work, 1))) {
            stream.done.pieces++;
            stream.worst_ns += worst;
            if (alone || lone || stream.recorded >= stream.limit || stream.expected_ns * stream.scale >= target) submit(false);
        }
    }
    return !stream.broken.reason;
}

void vela_gpu_stream_break(struct vela_gpu_refusal refusal) { refuse(refusal); }

struct vela_gpu_refusal vela_gpu_stream_close(struct vela_gpu_progress *done) {
    @autoreleasepool {
        if (current && !stream.broken.reason) submit(false);
        [encoder endEncoding];
        encoder = nil;
        current = nil;
        while (stream.flying) finish_oldest();
    }
    if (vela_gpu_fails("fault"))
        refuse((struct vela_gpu_refusal){ .reason = VELA_GPU_FAULTED, .code = VELA_GPU_FAULT_FLOAT });
    *done = stream.done;
    return stream.broken;
}
