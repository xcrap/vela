# Isolated checked vector reads on Linux x86-64

A read from a `vector` or `byteVector` must check the current length and use the latest backing allocation. The independent [read fixture](slot_reads.vel) grows and clears both types, changes the backing allocation during assignment and checks traps for an empty vector, a maximum index and a cleared target. Its main loop sums one word and one byte at each of 4,194,304 permuted indices. The driver computes the answer independently using 4,096 complete traversals of 1,024 indices.

## Compiler inputs

Each build used [cf8bce3](https://github.com/xcrap/vela/commit/cf8bce3501d9052118b6c9587d06ed103281623c) with only `packages/vela/native/x86link.vel` taken from the indicated revision. The source hashes below identify the bytes used by the prototypes before integration. The [full comparison](../README.md) includes the other compiler changes too.

| Build | Linker source | SHA-256 prefix | Cumulative change |
| --- | --- | --- | --- |
| Base | cf8bce3 | `1d9785cf54d6` | Starting compiler |
| R2 | b81bb1b | `144bbf53af7d` | Inline the exact checked slot helper with a fallback |
| R3 | 74ffcda | `1895528e788d` | Fuse the saved index, call, stack restore and optional read |
| R4 | 7b3df61 | `a3e2252707cb` | Skip saving flags if the next direct call replaces them before use |
| R5 | 4042c36 | `4bc71bbfe1a4` | Move stack repair to the failure path and skip provably dead return addresses |

The later alias correction in `a29b276` takes the element width from the validated helper when two labels share an address. Rebuilding the combined R5 worker and the four application binaries with this correction produced byte-identical executables.

## Paired process CPU time

Each sample starts a fresh process. Times include startup and user plus system CPU from Linux `wait4`. Each pair shares one logical CPU. The driver alternates which build runs first and rotates CPUs every two pairs. The JSON files preserve the original nanoseconds, binary hashes and CPU list. Full workloads use the [pinned checksums](../../../upstream/full/sums.tsv) and one excluded validation run per binary and workload. The fixture runs all three failure cases and one successful case per binary before measurement. Every measured run checks the result.

Before and after are separate medians in milliseconds. Paired change is the median of `100 × (after / before − 1)` across pairs. This can differ in sign from the change between medians. The final column counts pairs in which the later build used less CPU. These shared-host diagnostic runs are separate from strict language comparisons and the elapsed-time survey.

| Raw data | Workload | Pairs | Before ms | After ms | Paired change | Lower after |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [Base to R2](isolated-base-r2.json) | `alloc_churn_mixed` | 10 | 209.057 | 204.402 | +0.3% | 5 |
| [Base to R2](isolated-base-r2.json) | `nested_map_vec_mut` | 10 | 56.599 | 65.539 | +0.3% | 5 |
| [Base to R2](isolated-base-r2.json) | `vec_sum_i64` | 10 | 58.028 | 60.758 | -0.7% | 5 |
| [R2 to R3](isolated-r2-r3.json) | `alloc_churn_mixed` | 10 | 169.946 | 159.668 | -3.6% | 7 |
| [R2 to R3](isolated-r2-r3.json) | `nested_map_vec_mut` | 10 | 70.080 | 62.161 | -7.7% | 7 |
| [R2 to R3](isolated-r2-r3.json) | `vec_sum_i64` | 10 | 70.797 | 65.809 | -9.3% | 6 |
| [R2 to R3](r2-r3-slot.json) | `reads` | 10 | 34.736 | 39.502 | +17.0% | 3 |
| [Base to R4](isolated-base-r4.json) | `alloc_churn_mixed` | 24 | 223.194 | 215.196 | -9.0% | 15 |
| [Base to R4](isolated-base-r4.json) | `nested_map_vec_mut` | 24 | 58.229 | 57.888 | -16.3% | 16 |
| [Base to R4](read-base-r4.json) | `reads` | 40 | 57.077 | 31.299 | -43.1% | 39 |
| [Base to R5](isolated-base-r5.json) | `alloc_churn_mixed` | 24 | 231.799 | 206.687 | -14.1% | 16 |
| [Base to R5](isolated-base-r5.json) | `nested_map_vec_mut` | 24 | 68.432 | 65.018 | -0.6% | 12 |
| [Base to R5](read-base-r5.json) | `reads` | 40 | 49.251 | 26.276 | -48.8% | 40 |

The early R2 to R3 read comparison showed a slowdown in seven of ten pairs. In the later comparisons with the starting compiler, R4 and R5 used less CPU on the read fixture in 39 and 40 pairs out of 40. Mixed allocation showed more variation, with R5 lower in 16 of 24 pairs. The nested-map result was evenly split. The two later comparisons each used the starting compiler as the control, so they cannot isolate the effect of R5 over R4.

## Reproduction

Use a full Git checkout with the [native Linux prerequisites](../../../README.md#native-linux-x86-64) and the locked Cargo dependencies cached. From the repository root, build the five versions inside a fresh temporary directory. The original checkout stays intact. The commands leave the binaries in the temporary directory for verification.

```sh
set -eu
export VELA_DRIVER=self-hosted
scripts=$PWD/bench/results/v0.9-linux-compiler-scans/slots
work=$(mktemp -d)
git archive cf8bce3 | tar -xf - -C "$work"
mkdir -p "$work/.build"
cp "$scripts/slot_reads.vel" "$work/.build/"
for name in base r2 r3 r4 r5
do
    case "$name" in
        base) rev=cf8bce3 ;;
        r2) rev=b81bb1b ;;
        r3) rev=74ffcda ;;
        r4) rev=7b3df61 ;;
        r5) rev=4042c36 ;;
    esac
    git archive "$rev" packages/vela/native/x86link.vel | tar -xf - -C "$work"
    (
        cd "$work"
        python3 -B "$scripts/paired.py" build "$name"
        printf 'cf8bce3 with x86link.vel from %s\n' "$rev" > ".build/$name/revision"
        python3 -B - ".build/$name" <<'PY'
from pathlib import Path
import sys
from bench.upstream.full.build import build_vela
build_vela(Path(sys.argv[1]).resolve())
PY
    )
done
```

Run the trials serially in the same shell. The [full driver](../full.py) and [fixture driver](paired.py) write JSON to standard output.

```sh
cd "$work"
python3 -B "$scripts/paired.py" compare r2 r3 10
python3 -B "$scripts/../full.py" .build/base .build/r2 10 alloc_churn_mixed nested_map_vec_mut vec_sum_i64
python3 -B "$scripts/../full.py" .build/r2 .build/r3 10 alloc_churn_mixed nested_map_vec_mut vec_sum_i64
for name in r5 r4
do
    python3 -B "$scripts/../full.py" .build/base ".build/$name" 24 alloc_churn_mixed nested_map_vec_mut
    python3 -B "$scripts/paired.py" compare base "$name" 40
done
```
