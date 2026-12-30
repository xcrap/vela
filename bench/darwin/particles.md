# Particles on Apple Silicon

Particles is one row of the [pinned 41-row suite](../upstream/full/README.md). It moves 4,096 particles through 20,000 steps and reflects them at two walls on both axes. [particles.py](particles.py) links the row as compiled by standalone Vela, Blood and Rust into one worker. It is an extra comparison. It belongs to no strict gate and changes none.

```sh
python3 -B bench/darwin/particles.py                         # answers only
python3 -B bench/darwin/particles_test.py                    # walls, tails and overflow
python3 -B bench/darwin/particles.py --count                 # retired instructions, no times
python3 -B bench/darwin/particles.py --time --json OUT.json  # 24 rounds on an idle machine
```

The build cuts the functions out of the pinned sources byte for byte and stops if a marker moves or an attribute appears above one. The generated Vela module holds the pinned `particles` and an import of a copy of the pinned `common.vel`. Rust compiles the whole pinned `compute.rs`. Blood keeps its `opaque` sizes, and Rust gets both sizes through `black_box` as in the pinned worker. The C driver is a separate object, so no size is known to any compiler.

Timing follows [run.py](../run.py): thread CPU time, all six call orders equally often, `stats` and `compare` imported from that file, and every raw sample in the JSON. One call takes far more than the 10 ms that the shared driver batches for, so one call is one sample. The report also records retired instructions from `proc_pid_rusage`. Those include a little kernel work.

This page has no times. The instruction counts below come from the listings and from `--count` on an M4 Pro with rustc 1.98.1, Blood 0.0.24 and the tools of revision 1ca50e7.

## Where the instructions go

Reflections are rare. About 0.11% of the updates in the pinned run take any reflection, so the path on which every reflection is skipped is nearly the whole cost.

| Instructions per particle and step | Vela | Rust | Blood |
| --- | ---: | ---: | ---: |
| Field loads | 4 | 3 | 0.5 |
| Field stores | 4 | 3 | 0.5 |
| Arithmetic | 3 | 4 | 5.5 |
| Compares | 2 | 2 | 2 |
| Lane selection | 0 | 0 | 3 |
| Branches | 5 | 5 | 0.5 |
| Loop counter and pointer | 2 | 2 | 0.5 |
| Constants | 5 | 0 | 0 |
| Register copies | 14 | 0 | 2 |
| Bounds checks | 0 | 0 | 0 |
| Helper calls | 0 | 0 | 0 |
| Frame loads and stores | 0 | 0 | 0 |
| **Total from the listing** | **39** | **19** | **14.5** |
| Retired, with reflections | 39.02 | 19.01 | 14.50 |

Rust stays scalar and branches. Blood is the only one that vectorizes. It takes two rows at a time in 29 instructions with `ld4` and `st4`, and every reflection becomes a mask. Its two-row loop post-increments the pointer in `st4`.

The guard in `bufferLoop` already removes all eight bounds checks from Vela's loop and runs once per step. Without it the checked loop takes 124 instructions, of which 32 are checks and address arithmetic and 47 are register copies. That loop is still emitted as the fallback. It never runs here.

What is left is not particular to this row. Half of Vela's loop, 19 of 39 instructions, moves values between a local's register and the two scratch registers of the emitter or loads small constants into them. The first excerpt adds one word to a speed and a speed to a place.

```asm
// Vela, .Lrow7                     // Rust, LBB1_13
ldr x0, [x2, #24]                   ldp  x15, x14, [x12, #-8]
movz x1, #1                         add  x13, x14, #1
add x0, x0, x1                      str  x13, [x12]
mov x23, x0                         ldur x16, [x12, #-24]
ldr x0, [x2, #0]                    adds x16, x16, x15
mov x1, x22                         stur x16, [x12, #-24]
add x0, x0, x1                      b.mi LBB1_17
mov x20, x0                         cmp  x16, #256, lsl #12
.Lcore10_row:                       b.ge LBB1_18
mov x0, x20
movz x1, #0          // dead        // Blood, two rows, first axis
tbz x0, #63, .Lcore11_row           add.2d  v16, v5, v3
...                                 cmlt.2d v18, v16, #0
.Lcore12_row:                       neg.2d  v19, v5
mov x0, x20                         bsl.16b v18, v19, v5
movz x1, #16, lsl #16               abs.2d  v16, v16
cmp x0, x1                          cmgt.2d v19, v16, v1
b.lo .Lcore13_row                   sub.2d  v7, v2, v16
```

The setup calls `common.lcg` and `vc_nonzero1` four times per row, the second for divisors that are nonzero constants. The digest loop keeps one word in the frame. Both run once per call of the row, against 20,000 steps, so they do not matter here. The constant divisors matter for other programs and are covered below.

## One semantic difference

Vela tests the far wall as `x >= 1048576` on `u64`. Blood and Rust test it on `i64`. The first wall has already negated every negative coordinate, so the results differ only for a coordinate that is still negative after it. The single such word is `-2^63`, whose negation wraps to itself. Vela then reflects it at the far wall. Blood and Rust leave it. Release builds of Rust have overflow checks off, so its negation wraps. A debug build would panic. Blood declares `@overflow(wrap)` on the step.

The pinned row cannot get there. Speeds start within 1,000 and grow by at most one per step, so they stay below one width for any run up to 1,047,575 steps. Both walls then return every place to `0..1048575`. The tests probe the arithmetic through a second function, `motion`, that wraps the pinned step loop and digest and takes its start as arguments. The [C reference](particles_oracle.c) follows one particle through all its steps before the next, uses unsigned arithmetic throughout and models both comparisons. It shows that `-2^63` is the only value that separates the ports. Any optimization must keep the unsigned comparison.

## Proposal

Four general passes, in the order they pay off. All belong in `packages/vela/bootstrap/core/optimize.vel` and work on the emitter's text, where `slot`, `bufferLoop` and `promote` already are. None looks at a function name, a size or an answer.

### 1. Fold copies and constants into their users

Add `fold(lines, mut dst)` after `emit`, which would collect its lines instead of printing them. Walk each basic block with the known content of `x0` to `x3` and `x12`: a copy of a home register, a constant or unknown.

- `mov x0, x20` / `mov x1, x22` / `add x0, x0, x1` / `mov x20, x0` becomes `add x20, x20, x22`.
- A constant right operand of `add`, `sub` or `cmp` becomes an immediate when it fits in 12 bits, optionally shifted by 12. Zero minus a word becomes `neg`.
- `ldr x0, [..]` / `mov x23, x0` loads straight into `x23`. Stores do the reverse.
- Adjacent words of one base become `ldp` and `stp` if no store or call lies between and the first load does not replace the base.
- `bl vc_nonzero1` goes away when `x1` holds a nonzero constant on every path to it. Unsigned division and remainder by a power of two become a shift and a mask. `binary` in `compiler.vel` prints that call before every division.

Preconditions:

- A scratch register must be dead before its last write disappears. Compute liveness over the labels of the function, starting from "all live" for anything unknown. `overwritesResult` answers this today for one register over one path. A short-circuit result is live across its join.
- `b.hs .Lbounds..` reads `x1` and `x2`. `.Kbad_index` prints them as the index and length, so both must hold the original values on that edge.
- A call reads `x0` to `x7` and may change every scratch register. A write to a home register ends every pending copy of it, as in `t = a` / `a = b` / `b = t`.
- Immediate and register forms of `add`, `sub` and `cmp` wrap and set flags identically at 64 bits.

If a line is unknown or liveness is not proven, print the original lines.

This is the pass to do first, because it helps nearly everything. Between 26% and 36% of the static instructions in the listings of the 13 kernels, the upstream kernels and the eight apps that the standalone Mac compiler accepts are plain register copies. It also shortens x86-64 code, which is lowered from the same words. Both `packages/vela/native` linkers accept a hand-folded Particles listing unchanged. Those images were built, not run.

### 2. Lift row loops to two lanes

Add this to `bufferLoop`, next to `body`, when `walk` holds. The reference compiler has the same transformation in `src/arm/packed_rows.rs` and its test in `src/opt/word_loops.rs`. Give each body local a vector register, read the row with `ld2`, `ld3` or `ld4`, turn each forward skip into a mask with `bit`, and write the row back. The existing row loop takes the odd last row, so `x2` and `x3` must be left as it expects them.

Preconditions beyond those of `bufferLoop`:

- One array, already guaranteed. Rows are disjoint because every offset is below the stride, so no lane can see another lane's store. A second array could overlap and rules the pass out.
- Each field is loaded at most once and before every store. Stores come after the last label and store every loaded field, so masking never writes a row that the scalar loop left alone.
- Every local written in the body is written before it is read, and is dead after the loop. This excludes sums and other values carried between rows.
- Only wrapping `add`, `sub`, `neg`, `and`, `or`, `xor` and constant shifts. Multiplication and division have no two-lane form for words. No call, trap, `break` or nested loop.
- Unsigned comparisons use `cmhs` and `cmhi`, signed ones `cmge` and `cmlt`. They are not interchangeable.
- At most 24 registers, `v0` to `v7` and `v16` to `v31`. `v8` to `v15` belong to the caller.

If any condition fails, emit today's row loop. If the length guard fails, today's checked loop runs and reports the same index after the same stores.

### 3. Keep rows in registers across an outer repetition

When a counted loop contains nothing but one loop from pass 2, exchange the two. Load two rows, run all outer iterations, store them, continue with the next two. The reference compiler does this as `sweep` and `sweep_rows`. It needs all of pass 2 and also:

- The outer body is only the inner loop. The array, the row count and the outer limit do not change in the nest, and the body does not read the outer index.
- The guard is evaluated once, after the outer loop is known to run at least once. If it fails, enter the original nest at its first step. That step stops at the same element as before.
- An odd row count uses the original nest, as in the reference compiler. A single-lane `ld4` would also work but `a64simd.vel` does not encode that form.

Each row depends only on its own previous step, so every row sees the same values in the same order. A group whose tested words all lie in range can skip its masks with one test, if nothing unconditional sits between the first test and the last label. Four pairs at a time may hide the latency of the additions better than one. That needs a measurement.

This one changes how much work runs. It removes nearly all loads and stores from the row, which neither Rust nor Blood do. The [suite notes](../upstream/full/README.md) already say so for the reference compiler. A report must say it again if the standalone compiler gains it.

### 4. Reach

Of the standalone listings above and the suite modules that compile here with a stub timer, only `particles`, `init` in `numerics.vel` and `copy` in the Linux system module contain a guarded row loop today. Passes 2 and 3 would therefore change few of our own programs, mostly flat record buffers such as simulations, images and matrices. Pass 1 would change nearly all of them. `bufferLoop` also ignores loops with fewer than two checks, which leaves out simple fills and sums over one array.

On x86-64 passes 2 and 3 need new lowering. `x86link.vel` rejects the vector words today, so the ARM64 emitter must not hand them over for that target.

## Tests the passes need

Compare against the unoptimized listing with `verify` in `optimize_test.py`, on every supported host.

- Pass 1: swaps and chains of copies, `a = b - a`, constants 0, 1, 4095, 4096, 4097, `4095 << 12` and `2^64 - 1`, a constant on the left, short-circuit results across a join, division by a constant zero, and the exact index and length printed by a failed check. Two loads with a store to the same or an overlapping word between them.
- Pass 2: 0 to 9 rows, strides 1 to 5, a nonzero start, arrays one word short of the last row, a local that survives the loop, a sum across rows, a skipped store, `break` and `continue`, two names for overlapping rows, and `-2^63` through both walls.
- Pass 3: 0, 1 and 2 outer iterations, zero rows, a body that reads the outer index, a limit or length changed in the nest, printing between traversals, and a guard that fails at the first step.
- All: the cases in [particles_test.py](particles_test.py), three identical compiler generations, and `bench/hot_code.py` for unchanged failure paths.

## A hand-edited experiment

These are not compiler results. The row loop in a copy of the listing was rewritten by hand to see what each pass could remove. Every variant gave the pinned checksum and matched the C reference on 4,948 probes, including overflow and odd tails. The edits are not in the runner.

| Hand-edited loop | Retired instructions per particle step |
| --- | ---: |
| As emitted | 39.02 |
| Pass 1 | 16.01 |
| Pass 2 with an unchanged scalar tail | 13.01 |
| Pass 3, two rows | 5.02 |
| Pass 3, eight rows | 3.20 |

Fewer instructions do not promise a proportional gain in time. The listing was not timed.
