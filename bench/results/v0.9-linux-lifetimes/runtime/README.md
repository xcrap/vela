# Runtime comparisons on x86-64 Linux

We compared the self-hosted compiler at [`1d1dc25`](https://github.com/xcrap/vela/commit/1d1dc25063f1105b85c48547ee368b071791bd97) with [`dadc86d`](https://github.com/xcrap/vela/commit/dadc86d2896a9be53ceafa82b24f49b98641b936). The earlier compiler is the one in [the previous report](../../v0.9-linux-locality/README.md). Both builds used the same program, inputs and timing code. The published [three-language comparison](../full.json) has separate samples.

## Fifteen paired workloads

[Run one](paired.json) used the normal CPU affinity. For [run two](pinned.json), we pinned both executables to the same logical CPU. The two executables take turns running first. The harness checks the result before timing and on each invocation. Each process reports the median of five passes excluding startup and fixture generation. The times below are medians across 12 processes per build in each run, in milliseconds. Negative percentages mean less time. The counts give pairs where the new build took less time.

| Workload | Before | After | Change | Lower after | Before, pinned | After, pinned | Change | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bitset_and` | 0.071 | 0.088 | +23.3% | 6/12 | 0.056 | 0.055 | -1.7% | 6/12 |
| `service_dispatch` | 10.652 | 10.149 | -4.7% | 6/12 | 10.443 | 9.892 | -5.3% | 5/12 |
| `closure_hof_chain` | 2.424 | 2.465 | +1.7% | 5/12 | 2.295 | 2.109 | -8.1% | 6/12 |
| `fails_propagate` | 21.650 | 19.247 | -11.1% | 7/12 | 22.446 | 21.340 | -4.9% | 7/12 |
| `u64_to_str` | 78.443 | 68.973 | -12.1% | 10/12 | 75.103 | 78.981 | +5.2% | 5/12 |
| `str_to_u64` | 3.756 | 3.766 | +0.3% | 5/12 | 4.219 | 4.122 | -2.3% | 6/12 |
| `wire_varint_codec` | 106.186 | 94.974 | -10.6% | 9/12 | 104.977 | 96.937 | -7.7% | 6/12 |
| `alloc_churn_mixed` | 78.970 | 71.567 | -9.4% | 9/12 | 71.685 | 69.713 | -2.7% | 7/12 |
| `arena_alloc_20k` | 0.612 | 0.441 | -28.0% | 10/12 | 0.845 | 0.628 | -25.7% | 11/12 |
| `nested_map_vec_mut` | 47.058 | 46.829 | -0.5% | 9/12 | 45.459 | 41.015 | -9.8% | 5/12 |
| `json_parse` | 8.837 | 9.029 | +2.2% | 5/12 | 11.531 | 10.358 | -10.2% | 8/12 |
| `nbody` | 225.667 | 228.612 | +1.3% | 5/12 | 218.382 | 203.358 | -6.9% | 9/12 |
| `str_push` | 7.057 | 6.789 | -3.8% | 7/12 | 7.145 | 7.895 | +10.5% | 5/12 |
| `str_join` | 44.181 | 45.816 | +3.7% | 6/12 | 33.516 | 30.334 | -9.5% | 9/12 |
| `str_split_lines` | 1.607 | 2.134 | +32.8% | 5/12 | 1.124 | 1.029 | -8.5% | 9/12 |

## Arena allocation over 96 pairs

We checked arena allocation separately using [96 pairs on logical CPU 0](arena.json), alternating which Vela build ran first. The same workers still wrote 20,000 four-word records and folded 80,000 words into a checksum on every pass. The array uses the ordinary allocator. The separate cache for byte mappings used by packets cannot reuse this array.

| Metric | Before | After | Change |
| --- | ---: | ---: | ---: |
| Elapsed ms per pass | 0.7205 | 0.5894 | -18.2% |
| CPU ms per process | 10.8190 | 9.7895 | -9.5% |
| Minor faults per process | 1382 | 1059 | -23.4% |

The worker reports its median elapsed time over five passes. The table shows the median across all 96 processes for each version. The new build took less elapsed time in 78 of 96 pairs. Process CPU and fault counts cover startup, all five passes and shutdown. The compiler clears temporary row pointers at loop exit. This allows the next allocation to reuse memory if there is no surviving owner. The comparison includes all compiler changes, so it cannot isolate the effect of clearing those pointers.

Replay with `python3 -B bench/results/v0.9-linux-lifetimes/runtime/compare.py --arena-only --replay bench/results/v0.9-linux-lifetimes/runtime/arena.json`. To repeat the run, use `taskset -c CPU` with one available logical CPU, replacing `--replay` and its file with `--run BEFORE AFTER OUTPUT`. Use the two worker directories below and a fresh output file.

## Three languages on one CPU

To check the effect of scheduling, we [repeated four workloads](repeat.json) with all three languages pinned to the same logical CPU. Each binary matches the SHA-256 digest recorded in [the full run](../full.json). We ran all six language orders twice. The entries are elapsed medians in milliseconds from 12 processes per language, with five passes per process. We kept the original samples in the main report and dashboard.

| Workload | Vela | Rust | Blood |
| --- | ---: | ---: | ---: |
| `bitset_and` | 0.0750 | 0.1374 | 0.1192 |
| `arena_alloc_20k` | 0.5194 | 0.5154 | 0.4885 |
| `alloc_churn_mixed` | 83.0722 | 35.3927 | 39.8744 |
| `nbody` | 219.9064 | 169.6686 | 133.9145 |

Both CPU affinity and the time of the run changed. The repeat alone cannot tell us why absolute times moved. Replay with `python3 -B bench/results/v0.9-linux-lifetimes/runtime/repeat.py`. To repeat the measurement, supply `--run` with the directory holding all three matching binaries (`vx`, `rs`, `bvr`), `--full` with the reference report and `--report` with a fresh file path.

## Minor page faults

The parent process counted minor page faults for each invocation of the two Vela workers. Counts include startup, input preparation and all five timed passes. Each entry is the median across 12 processes. A minor fault can occur on first access to a page. A lower count does not, by itself, establish lower CPU time or lower peak memory.

| Workload | Before | After | Before, pinned | After, pinned |
| --- | ---: | ---: | ---: | ---: |
| `bitset_and` | 2,130.0 | 2,128.0 | 2,129.5 | 2,128.0 |
| `service_dispatch` | 895.5 | 894.0 | 895.0 | 895.0 |
| `closure_hof_chain` | 1,875.0 | 1,874.0 | 1,875.0 | 1,875.0 |
| `fails_propagate` | 895.5 | 894.5 | 895.0 | 894.5 |
| `u64_to_str` | 8,712.0 | 8,710.0 | 8,712.0 | 8,710.0 |
| `str_to_u64` | 2,691.0 | 2,688.0 | 2,691.5 | 2,688.5 |
| `wire_varint_codec` | 9,387.5 | 9,385.0 | 9,387.5 | 9,385.5 |
| `alloc_churn_mixed` | 2,625.0 | 2,623.0 | 2,625.0 | 2,623.0 |
| `arena_alloc_20k` | 1,382.5 | 1,059.0 | 1,382.0 | 1,059.0 |
| `nested_map_vec_mut` | 4,455.0 | 4,451.0 | 4,455.0 | 4,452.0 |
| `json_parse` | 3,932.0 | 3,931.0 | 3,932.0 | 3,930.0 |
| `nbody` | 896.0 | 894.0 | 896.0 | 895.0 |
| `str_push` | 905.0 | 904.0 | 906.0 | 904.0 |
| `str_join` | 3,175.0 | 3,172.0 | 3,174.0 | 3,172.0 |
| `str_split_lines` | 3,110.0 | 3,107.0 | 3,109.0 | 3,107.0 |

## Memory use during bitset intersection

The [bitset comparison](../full.json) builds two input arrays once per process. Each timed pass computes the intersection of 10 million bits and counts the set bits. The intermediate array would occupy 156,250 words or 1,250,000 bytes. Both [Vela](../../../upstream/full/vela/numerics.vel) and [Rust](../../../upstream/full/rust/src/collections.rs) specify a temporary inside the operation. In both builds Vela combines the loops into a single reduction, removing the intermediate buffer. The original code still runs if runtime checks fail.

The [separate experiment](pages.json) runs the same executables in two modes. One runs one pass without a clock and the other runs five passes. The harness verifies the binary hashes and result, and counts minor page faults for each whole process. We alternated worker order and pass order across eight pairs per language on one logical CPU. Blood’s worker does not provide the single-pass mode, so it only appears in the elapsed comparisons.

| Worker | One pass | Five passes | Extra faults per additional pass |
| --- | ---: | ---: | ---: |
| Vela | 2126.0 | 2128.0 | 0.500 |
| Rust | 1453.0 | 1761.5 | 77.125 |

The last column is the difference of the two medians divided by four. A minor fault can occur on first access to a virtual page without reading from disk. The system page size was 4,096 bytes. These counts include process setup and input preparation. They cannot establish how much time a fault took or identify an individual allocation.

## Packets

The [packet experiment](packets.json) rotates two long-lived Vela workers. Each session starts with one excluded warm-up for each build. We used four sessions of 24 pairs. Each measured sample averages three calls on identical inputs. The worker checks every call against the C reference. Median thread CPU time per call changed from **1.0274 to 1.0115 ms** (-1.5%). The new build used less CPU time in **42 of 96 pairs**.

The packet kernel builds a byte stream, validates headers and sums readings. The [strict kernel suite](../kernels.json) interleaves packets with other workloads. The number of calls per Vela sample changed from 2 to 1 after calibration. The median changed from 8.803 to 1.045 ms per call. See [the strict verdicts](../README.md#strict-cpu-results) for comparisons with Rust and Blood.

In isolation, all 96 pairs reproduced the answers for the same 24 inputs as the strict suite. Median minor page faults per three-call batch were 0 before and 0 after.

## All kernels on one logical CPU

Packet times varied in the main suite. We repeated all 13 kernels on logical CPU 0 with the same test inputs, compiler tools, Vela assembly and optimization flags. The race executable also matched byte for byte. All 819 edge cases and every sampled answer passed the independent reference. The [repeat](kernels.json) used a fresh pilot and the original statistical rules. Vela beat both rivals on 7 of 13 kernels in this repeat. We kept the first run in the overall score.

Each time is a median in milliseconds of thread CPU time per call. The verdicts and the number of calls per Vela sample apply to the repeat. Both the CPU affinity and the time of the run changed.

| Kernel | Initial Vela | Vela repeat | Rust repeat | Blood repeat | vs Rust | vs Blood | Calls |
| --- | ---: | ---: | ---: | ---: | --- | --- | ---: |
| fib | 0.910 | 1.019 | 3.209 | 3.242 | win | win | 8 |
| lcg | 0.295 | 0.284 | 0.875 | 0.806 | win | win | 33 |
| remainder | 5.935 | 6.154 | 7.847 | 7.267 | win | win | 2 |
| hailstone | 2.656 | 2.926 | 2.497 | 2.795 | inconclusive | inconclusive | 3 |
| strings | 0.999 | 1.069 | 4.163 | 2.994 | win | win | 6 |
| structs | 4.885 | 5.169 | 6.525 | 6.609 | inconclusive | inconclusive | 2 |
| heap | 4.503 | 4.197 | 3.248 | 3.654 | loss | inconclusive | 2 |
| modules | 0.086 | 0.086 | 0.673 | 0.696 | win | win | 81 |
| signed | 3.114 | 3.025 | 2.782 | 2.684 | inconclusive | inconclusive | 4 |
| smooth | 3.884 | 3.674 | 3.455 | 3.587 | inconclusive | inconclusive | 2 |
| window | 3.389 | 3.581 | 3.668 | 3.468 | inconclusive | inconclusive | 2 |
| counts | 3.061 | 3.146 | 4.495 | 5.452 | win | win | 4 |
| packets | 1.045 | 1.049 | 1.889 | 1.988 | win | win | 5 |

To audit the results, run `python3 -B bench/replay_native.py bench/results/v0.9-linux-lifetimes/runtime/kernels.json`. To repeat the measurement, follow the native Linux setup and run `taskset -c CPU python3 -B bench/run.py --strict --json .build/kernels-one.json` with one available logical CPU and a fresh output path.

## Packet batches

We compared the same two compiled Vela objects with [a separate driver](interleaved.py). The [raw results](interleaved.json) vary the number of packet calls and the work between batches. The light mix builds strings and counts dictionary keys once before each batch. The heavy mix runs 13 string builds, seven byte histograms, four rolling windows and four dictionary counts. These fixed counts come from the [previous strict suite](../../v0.9-linux-locality/kernels.json). They keep the pressure on each worker the same even if this round calibrates differently. Each of the nine conditions starts a fresh worker for each version, discards one warm-up batch, then alternates which worker runs first for 24 pairs. The driver checks every answer against the C reference.

The first two time columns show median thread CPU milliseconds per packet call. The middle columns show minor page faults over the packet batch, excluding any preceding work. The last two columns include the entire batch and all preceding work in that sample. Reference calculations run outside both timers. A lower page fault count alone does not establish a time saving.

| Calls | Work before batch | Before | After | Quicker pairs | Faults before | Faults after | Total before (ms) | Total after (ms) |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | None | 0.7712 | 0.9039 | 7/24 | 0.0 | 0.0 | 0.7737 | 0.9069 |
| 1 | Light mix | 0.9668 | 1.0393 | 12/24 | 0.0 | 0.0 | 4.5993 | 5.3533 |
| 1 | Heavy mix | 5.2762 | 0.9967 | 23/24 | 257.0 | 0.0 | 57.4878 | 65.7765 |
| 2 | None | 0.7725 | 0.8325 | 8/24 | 0.0 | 0.0 | 1.5476 | 1.6679 |
| 2 | Light mix | 0.8836 | 1.0404 | 11/24 | 0.0 | 0.0 | 5.1036 | 6.9960 |
| 2 | Heavy mix | 6.1849 | 1.1041 | 22/24 | 514.0 | 0.0 | 78.5442 | 80.7390 |
| 7 | None | 0.9691 | 0.9693 | 11/24 | 0.0 | 0.0 | 6.7854 | 6.7896 |
| 7 | Light mix | 1.3237 | 0.9669 | 19/24 | 0.0 | 0.0 | 14.8322 | 11.5508 |
| 7 | Heavy mix | 3.9281 | 1.0878 | 21/24 | 1799.0 | 0.0 | 103.2883 | 98.5126 |

These nine conditions help separate the effect of batch size from the cost of other allocations. They do not model every workload in the strict suite and have no pass threshold. Replay with `python3 -B bench/results/v0.9-linux-lifetimes/runtime/interleaved.py`. After building both workers below, add `--run "$out/before-packet" "$out/after-packet" --report "$out/interleaved.json"` to collect fresh samples.

## Reproduce

From the repository root, follow the [native setup](../../../README.md#native-linux-x86-64). Use the same toolchains as the archived reports. Copy the path of this directory into `reports` before changing checkouts. Build each worker from the corresponding clean checkout. Use separate, fresh directories and keep both outputs on the same host.

```sh
export VELA_DRIVER=self-hosted
reports="$PWD/bench/results/v0.9-linux-lifetimes/runtime"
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

Replay page counts with `python3 -B "$reports/pages.py"`. To repeat with the archived builds, put the Rust worker from `.build/bvr-rust/release/bvr-rust` next to the new `vx` with the name `rs` and pass `--run "$out/after" --report "$out/pages.json"`. For another build, pass `--full` with its corresponding full report.

To audit the two archived runs without timing, use `python3 -B "$reports/compare.py"` and `python3 -B "$reports/compare.py" --replay "$reports/pinned.json"`. The script compares the assembly, compiler, checksums and build settings with each corresponding full report.
