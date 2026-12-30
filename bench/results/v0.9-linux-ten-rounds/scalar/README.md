# Paired scalar kernel trials on Linux x86-64

These trials compare isolated Vela versions on a shared AMD EPYC 9V74 host. They answer whether a change helped the targeted kernels. See the [combined report](../README.md) for whole-compiler results against other languages.

## Compiler inputs

Each checkpoint starts with `446c963` and uses only the five x86 source files named by [replay.sh](replay.sh) from the indicated commit. Changes are cumulative. The ARM64 listings from the compiler frontend were identical across these builds. Only the native x86-64 output changed.

| Build | Source | Change |
| --- | --- | --- |
| Base | `446c963` | Compiler before these rounds |
| R1 | `2983e3c` | Use immediate multiply and add instructions in scalar loops |
| R2 | `37f40f0` | Skip dead operand copies before comparisons and shifts |
| R3 | `d1f78ed` | Try a partial byte update |
| R4 | `d8810b2` | Replace the partial update with full-register arithmetic and zero extension |
| R5 | `8d1493c` | Keep a matched spill in memory and adjust the stack pointer only on the checked fault exit |
| R6 | `5b54e9e` | Shift a tested value in its final register when both choice arms permit it |
| R7 | `0e4899a` | Try two overlapping masked loads for sums of 16 to 32 bytes |
| Trim | `7b53668` | Drop the R3, R4 and R7 alternatives and keep the boundary tests |
| R8 | `9b5520b` | Update a loop accumulator directly when the staged operands are dead |
| R9 | `63c6e31` | Select the bias for signed division by a power of two using a bounded displacement |
| R10 | `85c40e1` | Select byte-aligned lanes with the existing AVX2 shuffle and skip a separate shift |

## Thread CPU per call

The [driver](trial.c) uses the normal [kernel workloads](../../../driver.c) and their independent C answers. Each process runs one excluded warmup, then measures six full calls with answer checks. Each of the 24 pairs uses a new input and one pinned logical CPU. The [runner](pair.py) alternates which build runs first and rotates CPUs every two pairs. The JSON files preserve the input, expected answer, binary hashes and total thread CPU nanoseconds for each six-call sample.

Before and after are separate medians in milliseconds per call. Paired change is the median of `100 × (after / before − 1)` across the 24 pairs. This can differ in sign from the change between medians. The last column counts pairs in which the later build used less CPU.

| Raw data | Kernel | Before ms | After ms | Paired change | Lower after |
| --- | --- | ---: | ---: | ---: | ---: |
| [Base to R3](base-r3.json) | `window` | 5.282 | 4.650 | -9.7% | 18 |
| [Base to R3](base-r3.json) | `hailstone` | 4.062 | 3.909 | -1.0% | 13 |
| [Base to R3](base-r3.json) | `heap` | 5.536 | 6.779 | +6.3% | 9 |
| [Base to R7](base-r7.json) | `window` | 5.309 | 4.048 | -22.4% | 21 |
| [Base to R7](base-r7.json) | `hailstone` | 3.418 | 3.302 | +5.9% | 10 |
| [Base to R7](base-r7.json) | `heap` | 4.743 | 5.028 | +1.7% | 12 |
| [Base to R7](base-r7.json) | `packets` | 1.386 | 1.493 | +0.8% | 12 |
| [R2 to R3](r2-r3.json) | `heap` | 4.532 | 4.839 | +10.7% | 8 |
| [R2 to R4](r2-r4.json) | `heap` | 4.728 | 4.741 | +2.3% | 10 |
| [R3 to R4](r3-r4.json) | `heap` | 4.540 | 4.727 | -4.8% | 15 |
| [R6 to R7](r6-r7.json) | `packets` | 1.588 | 1.559 | +2.5% | 11 |
| [Base to R10](base-r10.json) | `window` | 5.670 | 4.431 | -15.9% | 17 |
| [Base to R10](base-r10.json) | `hailstone` | 3.067 | 3.242 | +0.5% | 12 |
| [Base to R10](base-r10.json) | `heap` | 4.505 | 5.090 | +7.8% | 8 |
| [Base to R10](base-r10.json) | `signed` | 3.585 | 3.815 | -1.1% | 12 |
| [Base to R10](base-r10.json) | `packets` | 1.841 | 1.755 | -6.7% | 13 |
| [R5 to R6](r5-r6.json) | `hailstone` | 3.157 | 3.097 | -3.1% | 14 |
| [Trim to R8](trim-r8.json) | `window` | 4.943 | 4.165 | -12.8% | 16 |
| [Trim to R8](trim-r8.json) | `signed` | 3.879 | 4.250 | +10.2% | 9 |
| [R8 to R9](r8-r9.json) | `signed` | 3.973 | 3.460 | -9.2% | 14 |
| [R9 to R10](r9-r10.json) | `packets` | 1.481 | 1.409 | -4.0% | 14 |

Window used less CPU in the paired median at each checkpoint against the base. R8 reduced the staged arithmetic on this path from four instructions to two. The change for signed arithmetic was mixed, with a higher paired median after R8 and a lower one after R9. The final Hailstone and signed comparisons split evenly. R10 saved a five-byte vector shift in packet generation and was faster in 14 of 24 pairs against R9.

The partial-register byte update slowed Heap against R2. The replacement showed no clear improvement against R2. The masked short sum also showed no clear benefit on Packets. We removed these three variants before R8. Heap still used more CPU in the final paired median against the base. The 92-byte update loop was byte-identical in both builds, at offsets `0xcf19` and `0xcf11` of `.vela_code`. These measurements include machine variation and changes in code placement. They do not establish a speedup for every kernel.

## Reproduction

Use a full Git checkout with the [native Linux prerequisites](../../../README.md#native-linux-x86-64) and the benchmark toolchains on the path. Run from the repository root with other timing jobs stopped.

```sh
sh bench/results/v0.9-linux-ten-rounds/scalar/replay.sh
```

Pass `--build-only` to stop before timings. The script prints the temporary working directory and checks each Vela object against the original SHA-256 digest. The final executable hashes can vary when rebuilding the host libraries. It builds the ordinary Rust and Blood archives required by the shared driver once. Only the Vela workers and independent C answers run during these diagnostic comparisons. The [builder](worker.py) and [link step](link.sh) produce a binary per checkpoint. The final runs write fresh JSON under the temporary directory’s `.build` folder, leaving the archive and checkout untouched.
