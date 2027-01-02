# The GPU planner

`vela-gpu` runs only for `--with-gpu`. It reads a program that the ordinary compiler has already accepted, finds counted loops whose iterations are independent and wraps each one in a call to the [Metal bridge](../../../../tools/darwin/gpu/vela_gpu.h). Ordinary builds never start this tool and never link Metal.

```text
vela-gpu PROGRAM.vel OUT.vel OUT.s OUT.report [NAMES]
```

`PROGRAM.vel` is the flattened source from the package loader. `OUT.vel` is the same program with every selected loop rewritten as follows. The original loop stays in place, so the CPU can always run it.

```text
if !vx_gpu_0(work, start, end, k, a, mut out) { for i in start..end { ... } }
```

A matching declaration `extern fn vx_gpu_0(...) -> bool` is appended. `OUT.s` holds the Metal source and the kernel table declared in `vela_gpu.h`. `OUT.report` has one line per counted loop in the form `BYTE DECISION KERNEL FUNCTION:LINE TEXT`. `BYTE` is the offset of the loop in the flattened source, which the launcher translates back to the original file.

Only loops written in the user's own modules can run on the GPU, including local packages, while loops of standard modules and the bundled HTTP package always stay on the CPU. The launcher passes `NAMES`, one line for each declaration that the package loader read from the project, with the flattened name first. Loops in functions outside the list are neither selected nor reported. An empty list selects nothing and an unreadable one stops the tool. Without the argument, as in the planner tests, every function counts.

## Files

| File | Concern |
| --- | --- |
| `main.vel` | Arguments and output files |
| `program.vel` | Parse the flattened program into declarations, interned names and syntax trees |
| `typing.vel` | The type and binding of every expression and name |
| `indices.vel` | Proofs about index values inside one loop |
| `forms.vel` | The distance between two index expressions, as a number or as an expression for the running program |
| `legal.vel` | Whether a loop body can run on the device, with the reason for a refusal |
| `reduce.vel`, `combine.vel` | Loops that combine values into outer integers: which ones qualify, and how the threads combine them |
| `updates.vel`, `scatter.vel` | Loops that change elements which iterations may share: the proof, and the atomic operations for it |
| `tables.vel` | A second version of such a kernel that counts in the memory of each thread group first |
| `cost.vel` | The work estimate as a Vela expression, and the longest time of one iteration |
| `weights.vel` | The time of each kind of operation on the device |
| `linear.vel` | Whether the CPU takes several turns of an inner loop at once |
| `explain.vel` | The text of `vela explain --with-gpu` and of the warning when no loop is suitable |
| `plan.vel` | The choice of loops and the plan layout shared with `shader.vel` |
| `batch.vel` | Loops over time steps that wait for the device once |
| `rewrite.vel` | The wrapped source and extern declarations |
| `shader.vel` | Metal functions and kernels for the plans |
| `facts.vel`, `expressions.vel`, `statements.vel` | The checked version of a kernel: its state, expressions and statements |
| `quick.vel`, `values.vel` | The quick version of a kernel: its statements, and its expressions in 32 bits |
| `ranges.vel`, `bounds.vel` | What the quick version knows about a value, and the largest index as a Metal expression |
| `spelling.vel` | Names, types and literals in Metal |
| `budget.vel` | How much one thread may do inside its loops |
| `prelude.vel` | Metal helpers for operations whose Vela meaning differs from the device's |
| `libraries.vel` | The division of the Metal source into libraries, which the bridge compiles at the same time |
| `table.vel` | The assembly tables |
| `semantics.md` | CPU behavior at each edge that a shader must copy or report |
| `testing/` | A fixture planner and a device runner for the shader tests |
| `suite.py` | Runs the GPU test files and those of `examples/gpu` side by side and sums up what was tested |
| `device_report.m` | Describes a Metal device and checks what the kernels rely on |
| `metal.py` | Asks Metal, not the bridge, whether this Mac has a device that the tests must use |

If the planner ends with an error or a signal, writes an invalid program or needs more than 20 seconds of CPU time, `vela build` and `vela run` print one warning with the cause and produce the ordinary program. `vela explain --with-gpu` fails. With `VELA_GPU_PLANNER=require`, the build fails too. A test must set it, or it would compare two CPU programs and pass. `environment()` in `metal.py` does that, so use it for every build and run. `suite.py` fails a test that starts `./vela` without it.

A test that needs the device uses `needs_device` from `metal.py`, so a Mac without one lists it as skipped. Where a suitable device exists, a refusal by the bridge is a failure. `fallback_test.py` checks the programs of `examples/gpu` without a device on every Mac.

GitHub's Mac has a virtual GPU without Apple7. `suite.py --trial SECONDS` tries it anyway. The workflow `gpu-trial.yml` starts it after each successful run of `self-hosted.yml` on `main` and never fails because of a test, so read its last lines. It describes the first device, checks what the kernels rely on with `device_report.m` and runs only the tests that use a device. For that it makes test builds, in which `VELA_GPU_ANY_DEVICE` accepts a device of any family. Ordinary builds do not contain this switch. Mark a test that also passes without a device, but then compares less, with `uses_device`, or the trial leaves it out. A test that fails only there is a reason to keep refusing such devices, not to relax the test. That device also hangs or refuses a pipeline now and then, each time in another test. `own_failures` and `start_again` in `metal.py` let a trial accept this where a test asks for it, and the end of the output lists each case. Values, output and exit status stay strict. `LEFT_OUT` in `suite.py` names the tests that are too slow for a trial.

## Shader calling convention

- `buffer(0)` is `constant ulong *args`, one word per call argument in call order. A scalar holds its raw 64-bit Vela word. An array holds its element count. The first word is the work estimate. One more word follows the last argument. The bridge always writes zero there. A kernel reads it only to hide the numbers of a division and the calculation of an index from Metal's compiler, see [semantics.md](semantics.md), so nothing may compare it or calculate with it otherwise. A `string` is passed like a `u8[]`, because its length stands in the word before its first byte too. No kernel stores into one.
- `buffer(1)` is `device atomic_uint *fault`.
- `buffer(2 + k)` is the k-th array argument in call order.
- With one dimension `at` is a `uint` thread position and the index is `args[1] + at`. With two, `at.y` is the offset from `args[1]` in the outer range and `at.x` the offset from `args[3]` in the inner one.
- The bridge compiles the source as up to four libraries at the same time, because Metal reads the text of one on a single core. `vela_gpu_pieces` says which part of the source each of them needs. A kernel is in exactly one, with every function that it calls. Line numbers in Metal's errors count over the whole source. An error in one library refuses all kernels. A kernel that Metal does not find in any library is refused alone.
- Only one thread of a process may call the bridge. Vela programs have one, and their workers are processes. A program that starts threads through a native link must not run GPU loops on two of them, because nothing protects the setup or a dispatch against that.
- The bridge adds `#pragma METAL fp contract(off)` before the source. Safe math mode alone still fuses `a * b + c` and changes bits.
- The work estimate saturates below 2^63. The bridge treats larger values as not worth a dispatch. A kernel has at most 29 arrays and 511 arguments.
- The flag `VELA_GPU_BOUNDED` promises that no run of the loop executes more operations than its work estimate says, or twice as many with the flag `VELA_GPU_TWICE`. Moves between variables and the checks that belong to an operation, such as the bounds of an access, do not count as operations. Only the planner may set it, and only if each factor of the estimate is exact or an upper bound. An inner `while`, a range whose length the estimate does not know, such as one that ends at a loaded value, and an estimate that reached a limit all rule it out. That holds for called functions as well. The bridge starts a loop whole on its first run only with this flag and a low estimate, because a dispatch that runs for seconds holds up the screen. A kernel without the flag starts with small pieces, which costs a little time and nothing else. The flag says nothing about the time of an operation. The next two numbers do.
- `fixed_ns` and `operation_ns` say how long one iteration can take, because the device cannot interrupt it and the screen stands still meanwhile: at most `fixed_ns + work / iterations * operation_ns`. With two dimensions, an iteration is one pair of indices. The unit is a nanosecond of one thread on an M4 Pro at its full clock, with 4,096 threads at once. The bridge accounts for other clocks and devices. `cost.vel` adds the numbers up from the times in [weights.vel](weights.vel). Without an inner loop whose steps are known only at run time, `operation_ns` is 0. Without `VELA_GPU_BOUNDED` both use a guess of 16 steps for a loop of unknown length, and the bridge adds the full budget of a thread. The times never decide between CPU and device, because a division costs the CPU hardly more than an addition. Only the work does.
- The work counts every turn of an inner loop. The CPU does not always make them: `affine.vel` lets the optimizer replace 64 turns of a linear `u64` or `i64` recurrence such as `t = t * 5 + p` by one step. `linear.vel` asks the same function about the only inner loop of a kernel. If it is such a loop, bits 8 to 15 of the flags hold the operations of one turn and bits 16 to 31 those of the rest of an iteration, both as the work counts them. From these the bridge calculates what the CPU really does. It uses that only in the default mode, to decide between CPU and device and how long to wait for a shader. Without a mark, as in a kernel with two inner loops or for a loop in a called function, the full work counts.

## Two versions of a kernel

Every kernel holds a checked version, which tests each access and each `f32` operation and computes in the width of the Vela types. Many kernels first call a quick version, a function `quick_k<n>` that computes in 32 bits and replaces most tests by a few at its start. It returns `true` once it has done the work of its thread. It returns `false` before its first store if one of its assumptions does not hold. Then the same thread runs the checked version from the start. So a thread that starts over leaves nothing half written, and neither the other threads nor a later kernel of a batch can tell.

A kernel has no quick version if it combines values of all threads, if its threads may change the same element, if it would have to test an `f32` after a store or if `quick.vel` cannot express its loop. Nothing else decides the choice. In particular, no fact is assumed because a program is likely to fulfil it.

| Fact | Settled by | If it does not hold |
| --- | --- | --- |
| Each length, range end and `u64` argument that takes part in an index, a size or a comparison is at most 2^30 | A test at the start of the thread | Checked version |
| An index that runs in every iteration stays below the length of its array, at the largest values of all loops around it | The bound is an expression over the arguments, found at compile time by `bounds.vel`. A test at the start compares it with the length | Checked version |
| A difference in such an index does not wrap below zero | A comparison that the program has just made, or else a test at the start | Checked version |
| An inner loop runs at most 2^24 times, or 2^16 times if a sum over several loops needs it | A test at the start | Checked version |
| An `i64` argument lies within 2^20 of zero | A test at the start | Checked version |
| An `i64` from a `u64[]` that is a factor or the value of a name lies within 2^16 of zero | A test at the load, which marks the thread in `low` | Checked version. After a store no such fact is used |
| An `f32` from an array, an argument or a division is zero or at least 2^-51, and no operation has a subnormal operand or result | A test at the load, which marks the thread in `low`. The rest follows at compile time from two exponents, see [semantics.md](semantics.md#f32-in-the-quick-version) | Checked version. A kernel that would test one after a store has only that version |
| No NaN that was computed is stored, and none is compared | A test at the store or the comparison | Checked version. In a store that follows another one it is a fault, as in the checked version |
| A value declared with 32 bits fits, and no `int` operation overflows | Compile time. `ranges.vel` derives it from the facts above, the types, the conditions around a statement and the steps of counted loops | The value keeps 64 bits |
| An index under a condition, or one that comes from an element, is inside its array | A test at the access | Fault |
| A divisor is not zero, `u32(x)` keeps its value and a stored byte is at most 255 | Compile time, or a test at the operation | Fault |

Tests at an operation only mark the thread. It reads the marks before every store and in the condition of every loop that a wrong value could keep running. A wrong value therefore never decides about a store. There are two marks. `trap` holds a fault that the checked version would find as well, so the thread reports it at once and the loop goes to the CPU. `low` says that an assumption has failed, so the thread starts over. It is read first, because a fault found with a wrong value would mean nothing.

Both versions take from one budget, and a thread that starts over keeps only what is left. One that has used it up reports that and does not try again. The work estimate does not include a second start. If a thread can start over after it has begun its work, the kernel has the flag `VELA_GPU_TWICE`, and wherever the bridge limits how long a loop may hold the device, it counts twice the estimate. The tests at the start do not need the flag, as nothing is done before them.

`quick_test.py` has a test for each fact that removes its code from the Metal source and fails unless the result is then wrong. It also compares random loops with the checked version and with the CPU.

`random_loops_test.py` runs many small random loops through the whole compiler, all close to an earlier mistake: indices that subtract, signed divisions, elements that iterations share, quotients, and stops after a store. The suite gives it a few seconds. With `--seeds 1-100` it runs as long as you like.

## Reductions

A loop may combine values into integer variables from outside, as in `total = total + a[i]` or `if x > best { best = x }`, if it names each of them nowhere else. The planner, the rewritten program and the shader follow this form.

```text
gpuTotals = array(2)
gpuTotals[1] = ~0
if n == 0 || !vx_gpu_0(work, 0, n, a, mut gpuTotals) { for i in 0..n { ... } } else {
total = total + gpuTotals[0]
if gpuTotals[1] < least { least = gpuTotals[1] }
}
```

- The last array argument is the hidden `u64[]` with one slot for each reduction. The bridge treats it like any other array that a kernel loads and stores.
- The record in `plans` ends with the number of reductions and then a name, a type and an operation for each: 1 add, 2 or, 3 xor, 4 and, 5 min, 6 max. Subtraction from the variable is operation 1. Reduction `j` owns slot `j`. Its variable is not among the arguments.
- Every thread declares the variable itself, starts it at the identity and runs the unchanged statements of the body on it. At its end, also after `continue`, the thread adds its value to the slot with the same operation. A thread that reports a fault offers nothing. How threads, SIMD groups and thread groups share that work is up to the shader, because the order cannot change the result. Today a SIMD group combines its values first, and one of its threads changes the slot.
- The program presets a slot to the identity: 0 for add, or, xor and max, and all bits of the type for and and min. So 4294967295 for `u32` and `~0` for `u64` and `i64`.
- There is no 64-bit atomic addition on Apple GPUs. Two 32-bit halves with a carry give the same sum once all threads are done.
- `u32` results are read back as `u32(slot & 4294967295)`. The upper half of a `u32` slot has no meaning.
- Minimum and maximum exist for `u32`, and for `u64` only if the planner proves that every offered value is below 2^32. A thread whose `u64` minimum still holds `~0` has nothing to offer. The others clear the upper half of the slot, so a slot that still holds `~0` received no value.
- After a fault the slots mean nothing. The program reads them only after a call that returned true, and the original loop starts from the untouched variables.
- `f32` and `f64` are refused, because their sums depend on the order and their minimum on NaN and the sign of zero. So is a reduction within a batch, since the next step may need the value.

## Updates of shared elements

Several iterations may change the same element of an array, as in `bins[v] = bins[v] + 1`, if the loop does nothing else with that array. Both sides follow this form.

- The statement is `a[j] = a[j] op x`, with the same index on both sides and any chain of operations that belong together: `+` with `-`, or one of `&`, `|` and `^`. `a[j]` may not stand on the right of a `-`. `a` is a `u32[]` or a `u64[]`.
- Inside the loop `a` may appear only in such statements and as `a.len`, and all of them use the same kind of operation. So no iteration can see what another one did, and the order of the updates cannot change the result.
- This applies only where the planner cannot prove that each iteration has its own elements. With that proof a plain store is faster.
- The store and the element inside its value carry the operation in bits 27 to 29 of `kinds`. In the shader the element stands for the identity, so the value that is left is the one to combine.
- The index and every trap are checked before the update. A fault in one thread can still come after the updates of others. The bridge saves every array that a kernel reads and changes, and restores it then.
- Flag 64 in `plans` marks such a kernel for `batch.vel`, which refuses it. It never reaches the bridge. The time of an update depends on how many threads meet, and `weights.vel` has the longest.
- The device adds only 32 bits at once, so a sum of `u64` takes two additions: the lower half of the value to the lower half of the element, then the upper half and the carry to the upper half. Write `v` for the lower half of a value, `b` for what the addition found in memory and `c` for its carry, which is 1 if `b + v` reached 2^32 and 0 otherwise. The addition leaves `b + v - c * 2^32`. The device performs the additions to one half in some order, and each finds what the one before it left. So after all of them the lower half is its first value plus the sum of every `v`, minus 2^32 times the sum of every `c`. It is also below 2^32, and only one number of carries makes that true. This number depends on the first value and the sum, and both are the same in any order. Each carry reaches the upper half in an addition of its own, and additions modulo 2^32 commute, so the upper half is right as well. Between the two additions an element may hold a wrong value, and nobody reads it then: the loop has no other use of the array, and the program continues after all threads are done.
- Atomic operations alone give the right result. To keep threads from waiting for each other, those of a SIMD group that want the same element combine their values first. That must not depend on which threads the device runs together, see `scatter.vel`.

If such a kernel has `VELA_GPU_BOUNDED`, `tables.vel` writes a second version of it, `vela_k<n>_table`. Every thread group counts in a table in its own memory and adds the table to the array at its end.

- The record of this version stands behind those of all ordinary kernels, and both hold its index in the field `table`. Everything else in the two records is the same.
- The role of each shared array has the bit `VELA_GPU_SHARED`. `vela_gpu_version` in `encode.m` adds up the lengths of these arrays when the loop is reached. It takes the version with tables only if they fit into the memory of a thread group and the loop is long enough to pay for clearing and adding them. The ordinary kernel serves every other call, and also those before the other pipeline is ready.
- A thread runs several iterations, whose number is in `args[count + 1]`. It holds back its changes of one element until it gets to another one. This keeps an image in one color fast, where all threads would wait for the same element of the table.
- The body of the loop is a function that runs once for each iteration. What ends an iteration, such as `continue` or a fault, returns from it. So every thread reaches both barriers of the kernel. After a fault the bridge restores the arrays as before.
- The bridge starts whole groups, and the kernel compares with `args[2]` and `args[4]` itself. So they hold the end of the piece here, not of the loop.
- The longest time of a thread is that of all its iterations and a fixed time for its part of the tables. The times in `weights.vel` for an update of the array serve for one of the table, too. All threads changing two elements in turn was the worst case found: with 64 updates of `u64` each, 4,096 threads took 0.13 ms on an M4 Pro, and the estimate for one thread is 0.28 ms.

## Rules that keep results exact

1. A loop is eligible only if every store goes to an index that no other iteration can use, and no iteration loads an element that another one stores. For `out[i]` and `out[count + i]` this depends on `count`, so the program compares the distance with the length of the loop before it offers the loop.
2. A possible trap never executes on the device. The thread stores a fault code and returns. The bridge discards the result and the original loop runs on the CPU, where it stops with the ordinary message and status.
3. `f32` results must match the CPU bit for bit. Apple GPUs flush subnormal numbers and replace NaN payloads, so a shader that meets either one reports a fault. `precise::sqrt` is required. The default `sqrt` is not correctly rounded.
4. There is no `f64` on the device. A loop that needs it stays on the CPU.
5. Never select a loop by a function name, a file name or an input size known from a benchmark.
6. Every loop in a shader has an end that Metal's compiler can see. It may remove a loop without one and go on with an invented number, as [semantics.md](semantics.md#loops-that-never-end) shows. So every `while` pays for each turn from a budget of its thread. In a kernel without `VELA_GPU_BOUNDED`, ranges pay from the same budget, except short ones with fixed ends. All inner loops of a thread share one budget of 160 milliseconds, also those in called functions. A thread without enough left reports `VELA_GPU_FAULT_LONG`, and the original loop runs on the CPU. `budget.vel` adds up what a turn takes from the times in `weights.vel`, always with the slowest loads and divisions, so most loops end long before that time. And `trap_order.py` refuses a `while` that does not pay.
