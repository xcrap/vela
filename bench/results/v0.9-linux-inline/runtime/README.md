# Runtime comparisons on x86-64 Linux

We compared the self-hosted compiler at [`f77b4de`](https://github.com/xcrap/vela/commit/f77b4de54eace6578871fc3ae66c4b794c2b3d54) with [`cddfc5b`](https://github.com/xcrap/vela/commit/cddfc5b93ce9a04da04bb831ca624c41af1c3b89). The earlier compiler is the one in [the previous report](../../v0.9-linux-strings/README.md). Both builds used the same program, inputs and timing code. The published [three-language comparison](../full.json) has separate samples.

## Fourteen paired workloads

[Run one](paired.json) used the normal CPU affinity. For [run two](pinned.json), we pinned both executables to the same logical CPU. The two executables take turns running first. The harness checks the result before timing and on each invocation. Each process reports the median of five passes excluding startup and fixture generation. The times below are medians across 12 processes per build in each run, in milliseconds. Negative percentages mean less time. The counts give pairs where the new build took less time.

| Workload | Before | After | Change | Lower after | Before, pinned | After, pinned | Change | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `service_dispatch` | 24.561 | 11.424 | -53.5% | 12/12 | 26.748 | 11.952 | -55.3% | 11/12 |
| `closure_hof_chain` | 6.171 | 2.941 | -52.4% | 10/12 | 5.811 | 2.409 | -58.5% | 12/12 |
| `fails_propagate` | 24.687 | 21.841 | -11.5% | 9/12 | 23.053 | 24.335 | +5.6% | 3/12 |
| `u64_to_str` | 96.978 | 79.459 | -18.1% | 12/12 | 106.795 | 80.239 | -24.9% | 12/12 |
| `str_to_u64` | 5.232 | 4.576 | -12.6% | 8/12 | 6.903 | 5.627 | -18.5% | 10/12 |
| `wire_varint_codec` | 110.493 | 105.658 | -4.4% | 7/12 | 113.317 | 97.890 | -13.6% | 9/12 |
| `alloc_churn_mixed` | 171.143 | 137.591 | -19.6% | 11/12 | 161.251 | 124.304 | -22.9% | 12/12 |
| `arena_alloc_20k` | 2.340 | 2.224 | -5.0% | 6/12 | 1.348 | 1.242 | -7.8% | 7/12 |
| `nested_map_vec_mut` | 53.236 | 53.568 | +0.6% | 4/12 | 49.567 | 41.209 | -16.9% | 9/12 |
| `json_parse` | 16.273 | 12.678 | -22.1% | 9/12 | 13.970 | 12.736 | -8.8% | 8/12 |
| `nbody` | 255.860 | 292.265 | +14.2% | 4/12 | 252.657 | 236.089 | -6.6% | 5/12 |
| `str_push` | 11.308 | 8.506 | -24.8% | 9/12 | 7.170 | 7.478 | +4.3% | 6/12 |
| `str_join` | 73.540 | 42.995 | -41.5% | 12/12 | 77.269 | 31.305 | -59.5% | 12/12 |
| `str_split_lines` | 1.805 | 2.075 | +15.0% | 7/12 | 1.286 | 1.302 | +1.2% | 8/12 |

## What repeated

The new build was quicker in 23 of 24 pairs for service dispatch, 22 of 24 for filter and fold, all 24 for integer formatting and 23 of 24 for mixed allocation. Both runs also saw lower medians for string joins. These counts compare two versions of Vela. The three-language run still puts mixed allocation and string joins behind Rust and Blood.

N-body went from 14.2% longer in the first run to 6.6% shorter on one logical CPU. The ten pair calculations in the x86-64 inner loop have the same arithmetic instructions in the two workers. The branch and address offsets differ. The newly inlined fold combines two energy values once after two million steps. The measurements do not establish a speedup for this loop.

Error propagation, nested collections and appending text also changed direction between runs. For line splitting the new median rose in both runs, by 15.0% and 1.2%, even though the new worker finished first in 15 of 24 individual pairs. The median of each group and the number of faster pairs answer different questions.

## Packets

The [packet experiment](packets.json) rotates two long-lived Vela workers. Each session starts with one excluded warm-up for each build. We used four sessions of 24 pairs. Each measured sample averages three calls on identical inputs. The worker checks every call against the C reference. Median thread CPU time per call changed from **1.3098 to 0.9689 ms** (-26.0%). The new build used less CPU time in **75 of 96 pairs**.

The packet kernel builds a byte stream, validates headers and sums readings. On AVX2, the generator now stores 16 bytes at once. The decoder uses an inline SSE2 reduction when the compiler proves the width of the range and the runtime confirms its bounds. This experiment isolates the change between Vela versions. See the [strict results](../README.md#strict-cpu-results) for the comparison with Blood and Rust.

## Reproduce

From the repository root, follow the [native setup](../../../README.md#native-linux-x86-64). Use the same toolchains as the archived reports. Copy the path of this directory into `reports` before changing checkouts. Build each worker from the corresponding clean checkout. Use separate, fresh directories and keep both outputs on the same host.

```sh
export VELA_DRIVER=self-hosted
reports="$PWD/bench/results/v0.9-linux-inline/runtime"
resident="$PWD/bench/results/v0.9-linux-packets/paired/resident.py"
out=$(mktemp -d)
# Set these to the two checkout roots.
(cd "$before_checkout" && python3 -B "$reports/compare.py" --build "$out/before" &&
 python3 -B "$resident" build "$out/before-packet")
(cd "$after_checkout" && python3 -B "$reports/compare.py" --build "$out/after" &&
 python3 -B "$resident" build "$out/after-packet")
python3 -B "$reports/compare.py" --run "$out/before" "$out/after" "$out/first.json"
cpu=$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')
taskset -c "$cpu" python3 -B "$reports/compare.py" --run "$out/before" "$out/after" "$out/second.json"
python3 -B "$resident" compare "$out/before-packet" "$out/after-packet" > "$out/packets.json"
```

To audit the two archived runs without timing, use `python3 -B "$reports/compare.py"` and `python3 -B "$reports/compare.py" --replay "$reports/pinned.json"`. The script compares the assembly, compiler, checksums and build settings with each corresponding full report.
