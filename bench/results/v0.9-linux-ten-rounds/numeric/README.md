# Numerical compiler experiments

These are isolated Linux x86-64 comparisons of Vela builds. Each checkpoint starts from `446c963` and applies only the numerical changes listed below. The [integrated kernel report](../kernels.json) separately compares the combined compiler with Rust and Blood.

## Paired CPU results

Each row retains all 12 pairs. The ratio is the median of the individual after/before ratios. Values below 1 mean less CPU time in the later build. Before and after are separate medians in milliseconds per invocation. Dividing those medians can give a different result.

| Builds | Workload | Paired ratio | Before ms | After ms | Faster | Tied | Slower |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [base-r3](base-r3.json) | smooth | 0.9653 | 5.396 | 5.014 | 8 | 0 | 4 |
| [base-r3](base-r3.json) | nbody | 0.8887 | 777.137 | 748.552 | 9 | 0 | 3 |
| [base-r3](base-r3.json) | particles | 0.9631 | 186.859 | 174.898 | 7 | 0 | 5 |
| [base-r7](base-r7.json) | smooth | 0.9246 | 4.699 | 4.033 | 10 | 0 | 2 |
| [base-r7](base-r7.json) | nbody | 0.9440 | 824.073 | 731.016 | 7 | 0 | 5 |
| [base-r7](base-r7.json) | particles | 0.8436 | 173.029 | 140.226 | 9 | 0 | 3 |
| [r3-r7](r3-r7.json) | smooth | 0.8765 | 4.835 | 4.113 | 10 | 0 | 2 |
| [r3-r7](r3-r7.json) | nbody | 0.9770 | 721.432 | 686.854 | 7 | 0 | 5 |
| [r3-r7](r3-r7.json) | particles | 0.8520 | 130.796 | 107.731 | 12 | 0 | 0 |
| [base-r10](base-r10.json) | smooth | 0.9386 | 4.174 | 4.125 | 8 | 0 | 4 |
| [base-r10](base-r10.json) | nbody | 0.8445 | 877.393 | 724.139 | 11 | 0 | 1 |
| [base-r10](base-r10.json) | particles | 0.9022 | 162.166 | 138.513 | 7 | 0 | 5 |
| [r7-r10](r7-r10.json) | smooth | 0.9598 | 4.300 | 4.047 | 7 | 0 | 5 |
| [r7-r10](r7-r10.json) | nbody | 0.9463 | 705.946 | 711.319 | 7 | 0 | 5 |
| [r7-r10](r7-r10.json) | particles | 0.8930 | 154.070 | 135.936 | 8 | 0 | 4 |

N-body had the strongest final result, with lower CPU time in 11 of 12 baseline pairs. Against R7 its paired median also fell, though the two individual medians moved in the opposite direction. The final Smooth and Particles comparisons had more split pairs. The Particles common path did not change after R5, yet its R7-to-R10 paired ratio moved by about 11%. Layout differences and variation on this shared host limit what can be inferred from these short runs. All ten numerical changes were retained. No timing samples or measured variants were dropped.

## Code generation

The instruction counts below follow the common path through one loop iteration in the emitted x86-64 object. They exclude cold exits and setup. They describe the generated code and cannot establish the speed of any individual change.

- R1 `6c32f79` removes X1 staging when overwritten before use. N-body went from 131 to 125 instructions and Smooth from 48 to 47.
- R2 `76211b0` takes the direct nonnegative path for unsigned truncation and handles high inputs, NaNs and saturation separately. Smooth went from 47 to 45.
- R3 `48ca702` publishes D0 and D1 on the loop exit when the next iteration replaces them. Smooth went from 45 to 43.
- R4 `4680e49` forwards integer operands across sign checks in row updates. Particles went from 22 to 20.
- R5 `6665ebd` gives in-range row updates a short path to the next iteration. Particles went from 20 to 18.
- R6 `090fdf4` updates a resident scalar directly in its XMM register. Smooth went from 43 to 40.
- R7 `541eaa4` stages stable operands directly in X12. Smooth went from 40 to 39 and N-body from 125 to 119.
- R8 `1a4f0c0` uses exact sign-extended integer immediates and casts bounded inputs directly. Smooth went from 39 to 36.
- R9 `cd88325` delays a stable local load across a pure nested expression to avoid a stack push and pop. N-body went from 119 to 115.
- R10 `d3ef138` computes a final result in XMM1 when XMM0 already holds the right operand and both floating registers are replaced before use. N-body went from 115 to 111.

The scalar transformations preserve separate rounding and original operand order. The tests include division traps, visible registers, signed zeros and distinct NaN payloads. The Particles updates use wrapping integer arithmetic.

## Method

The host was a shared five-vCPU Linux 6.18.64 guest on AMD EPYC 9V74. Each build ran once per workload before measurement. Each pair used two fresh processes on the same logical CPU, alternating which build ran first. The CPU rotated after two pairs. All measured processes were serial.

N-body and Particles ran the [full worker](../../../upstream/full/) with `BVR_CHECK=1`. Every result matched the [pinned answers](../../../upstream/full/sums.tsv). Linux `wait4` measured user plus system CPU time including process startup. All builds reused the same native provider objects. The baseline worker matched a regular full-worker build byte for byte.

Smooth called the unmodified [kernel](../../../kernels.vel) with 12 deterministic seeds and lengths between 1,000,000 and 1,000,063. Each process checked one warm-up and 16 measured calls against the C reference from [driver.c](../../../driver.c). The raw nanoseconds cover the 16 calls together on `CLOCK_THREAD_CPUTIME_ID`. Each reported time divides by 16.

## Replay

From the repository root, recompute all answers and ratios. The script also checks that repeated build labels have consistent binary hashes.

```sh
dir=bench/results/v0.9-linux-ten-rounds/numeric
python3 -B "$dir/replay.py"
```

To reproduce the builds on Linux x86-64, use a checkout with the dependencies for the [full suite](../../../upstream/full/) available offline. Run the following from the repository root. The private source tree starts at the baseline and accumulates the ten listed patches in order. Other experiments in the intervening commits are excluded.

```sh
set -eu
dir="$PWD/bench/results/v0.9-linux-ten-rounds/numeric"
work=$(mktemp -d)
mkdir "$work/src"
git archive 446c963 | tar -xf - -C "$work/src"
export VELA_DRIVER=self-hosted
i=0
for rev in base 6c32f79 76211b0 48ca702 4680e49 6665ebd 090fdf4 541eaa4 1a4f0c0 cd88325 d3ef138
do
    if [ "$rev" != base ]; then
        git show --format= "$rev" -- packages/vela > "$work/change.patch"
        (cd "$work/src" && patch -s -p1 < "$work/change.patch")
    fi
    case "$i" in
        0) dst="$work/base" ;;
        3|7|10) dst="$work/r$i" ;;
        *) i=$((i + 1)); continue ;;
    esac
    (
        cd "$work/src"
        python3 -B bench/results/v0.9-linux-native-arithmetic/paired/worker.py build "$dst"
        sh packages/vela/bootstrap/core/hosted.sh native-object "$PWD/bench/kernels.vel" "$dst/kernel.o" vela_smooth:uu
        cc -O3 -march=native -std=c11 "$dir/smooth.c" "$dst/kernel.o" -Xlinker -T -Xlinker "$dst/kernel.o.ld" -Wl,--gc-sections -lm -ldl -pthread -o "$dst/smooth"
    )
    i=$((i + 1))
done
python3 -B "$dir/paired.py" "$work/base" "$work/r10" > "$work/base-r10.json"
```

The example repeats the final baseline comparison. Substitute other build directories to repeat each remaining row group. Keep runs serial and use fresh output files.
