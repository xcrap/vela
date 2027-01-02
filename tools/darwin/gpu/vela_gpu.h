// The boundary between a program built with --with-gpu and the Metal bridge.
// vela-gpu emits the tables below as assembly next to the rewritten program.
// Ordinary builds contain none of this and link no framework.
#ifndef VELA_GPU_H
#define VELA_GPU_H
#include <stdint.h>

// One byte per call argument. Bits 0 and 1 hold the access, bits 2 and 3 the
// base two logarithm of the element size in bytes.
enum {
    VELA_GPU_SCALAR = 0,
    VELA_GPU_READ = 1,
    VELA_GPU_WRITE = 2,      // every access is a store, never a load
    VELA_GPU_READ_WRITE = 3, // loads and stores only at the same index
    VELA_GPU_ACCESS = 3,
    VELA_GPU_SIZE_SHIFT = 2,
    VELA_GPU_SHARED = 16, // iterations change elements of it together
};

// Kernel flags.
enum {
    VELA_GPU_MAY_FAULT = 1, // the shader can write the fault word
    VELA_GPU_BEGIN = 2,     // opens a batch, has no shader
    VELA_GPU_END = 4,       // closes a batch, has no shader
    VELA_GPU_BOUNDED = 16,  // the work estimate is an upper bound for the loop
    VELA_GPU_TWICE = 32,    // a thread may start over, so it can take twice its estimate
    // Eight bits from the first one hold the operations in a turn of the only
    // inner loop, if the CPU takes many turns of that at once, see linear.vel.
    // Otherwise they are zero. Sixteen from the second one then hold all other
    // operations of an iteration. Both count as in the work estimate.
    VELA_GPU_TURN_SHIFT = 8,
    VELA_GPU_OUTSIDE_SHIFT = 16,
};

// A batch runs the offered loops of a whole step loop without waiting after
// each. BEGIN takes the work and range of the step loop and every array that
// the batch uses, each with the union of its roles. It returns 1 if the batch
// is open. A kernel call then only records its loop. It returns 1 if that
// worked, and 0 once the batch is broken. An empty range breaks it, because
// the bridge cannot know what else the loop would evaluate. The planner skips
// a kernel itself, but only where the original loop evaluates nothing at all,
// which means no rows or an empty range in one dimension. So an empty range
// gets here only through a mistake.
//
// Every open batch must reach END, whose arguments are 0, 0 and a verdict. END
// returns 1 only if the verdict is 1 and the device completed every loop
// without a fault. Otherwise it puts back what the arrays held at BEGIN and
// returns 0. Between BEGIN and END the program must not touch an element of
// the arrays.

// Values of the fault word. Any nonzero value discards the device result and
// makes the caller run the original loop, which reports the exact failure.
enum {
    VELA_GPU_FAULT_BOUNDS = 1,
    VELA_GPU_FAULT_DIVIDE = 2,
    VELA_GPU_FAULT_RANGE = 3,
    VELA_GPU_FAULT_FLOAT = 4, // subnormal or NaN, where bits could differ
    VELA_GPU_FAULT_LONG = 5,  // an iteration did more than one thread may
};

struct vela_gpu_kernel {
    const char *name;     // function in the Metal source, empty without one
    const char *place;    // enclosing Vela function, for traces
    const uint8_t *roles; // count bytes, see above
    uint64_t count;       // number of call arguments, at most 511
    uint64_t dims;        // 1 or 2
    uint64_t flags;
    // The longest time of one iteration on its thread, in nanoseconds: fixed_ns
    // and operation_ns for each operation of its share of the work estimate. The
    // numbers describe an M4 Pro at its full clock with 4,096 threads at once.
    // The bridge allows for a lower clock and for other devices. Loops of
    // unknown length count with the same few steps as in the estimate. Without
    // BOUNDED an iteration can therefore take longer, by VELA_GPU_THREAD_NS at
    // most, because then its thread has used up its budget.
    uint64_t fixed_ns, operation_ns;
    // Zero, or the index of a version that first counts in the memory of each
    // thread group and has room there for every array with VELA_GPU_SHARED. The
    // record of that version holds its own index. It takes the same arguments,
    // but each thread runs several iterations, and the grid consists of whole
    // groups. So the version itself compares with the ends of the ranges. The
    // memory for the arrays follows in the order of their roles.
    uint64_t table;
};
enum { VELA_GPU_THREAD_NS = 160000000 };

extern const struct vela_gpu_kernel vela_gpu_kernels[];
extern const uint64_t vela_gpu_kernel_count;
extern const char vela_gpu_source[]; // NUL terminated Metal source
extern const uint64_t vela_gpu_source_size;

// The source divides into libraries, which the bridge compiles at the same
// time. Its pieces follow one another without a gap, and each begins a line. Bit
// i of libraries says that library i needs the piece. Each kernel is in one of
// them, together with everything that it uses.
enum { VELA_GPU_LIBRARIES = 4 }; // at most, without a gap from the first one
struct vela_gpu_piece { uint64_t size, libraries; };
extern const struct vela_gpu_piece vela_gpu_pieces[];
extern const uint64_t vela_gpu_piece_count;

// Argument i is at args[-2 * i], because the compiler saves one word per
// 16-byte stack slot. Argument 0 is an estimate of the scalar operations in
// the whole loop. Arguments 1 and 2 are the first index and the end of the
// outer range. With two dimensions, 3 and 4 bound the inner range. The free
// scalars and arrays follow in the order of their roles.
//
// An array is the address of its first element with the element count in the
// preceding word. With bit 63 set it is a view descriptor instead. Clear the
// bit, read the element address from the word there and the count before it.
//
// The shader finds the same words in buffer 0, with the element count in place
// of an array. The bridge adds one more behind the last: args[count] is zero.
// No program can ask for it, so Metal's compiler never learns what it is. The
// divisions of prelude.vel need such a number. It is not an argument of the
// call and has no role. A version with tables finds its iterations for each
// thread behind that zero, in args[count + 1].
//
// Return 1 after the device wrote every result. Return 0 to have the caller
// run the loop on the CPU. All arrays then hold what the loop must see.
uint64_t vela_gpu_run(uint64_t kernel, const uint64_t *args);

// Called before the runtime returns a mapping to the system.
void vela_gpu_unmap(uint64_t address, uint64_t size);

// Called before the process exits. The runtime leaves through _exit, which
// runs no atexit handler. Prints the trace summary once and does nothing else.
void vela_gpu_exit(void);
#endif
