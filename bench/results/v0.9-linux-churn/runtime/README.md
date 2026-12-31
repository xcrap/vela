# Runtime comparisons on x86-64 Linux

We compared the self-hosted compiler at [`dadc86d`](https://github.com/xcrap/vela/commit/dadc86d2896a9be53ceafa82b24f49b98641b936) with [`2459f8c`](https://github.com/xcrap/vela/commit/2459f8c94c316d4ee1252eaa1f5e55ce139f8947). The [previous report](../../v0.9-linux-lifetimes/README.md) records the first compiler. Its 41-workload executable is byte-identical to the one built from `1b34290`. The packet comparison uses [`3d3ed28`](../../v0.9-linux-lifetimes/counter/README.md), which produced the same kernel object as `1b34290`. Both builds used the same program, inputs and timing code. The published [three-language comparison](../full.json) has separate samples.

## N-body state check

[Check the trajectory](trajectory.py) separately from the timed worker. The script uses the same initialization, update and energy functions as the [41-workload program](../../../upstream/full/vela/numerics.vel). It compares the standalone compiler’s output before and after the assembly optimizer at 0, 1, 2, 11, 101, 8,192 and 2,000,000 steps. All 252 words matched, including positions, velocities, masses and energy. The script also checks the archived SHA-256 digest of the decimal bit patterns.

From the Linux x86-64 checkout after building the standalone tools, run `python3 -B bench/results/v0.9-linux-churn/runtime/trajectory.py`. The [N-body comparison](https://xcrap.github.io/vela/benchmarks/#nbody) shows elapsed medians for the three languages on both schedules.

## Fifteen paired workloads

[Run one](paired.json) used the normal CPU affinity. For [run two](pinned.json), we pinned both executables to the same logical CPU. The two executables take turns running first. The harness checks the result before timing and on each invocation. Each process reports the median of five passes excluding startup and fixture generation. The times below are medians across 12 processes per build in each run, in milliseconds. Negative percentages mean less time. The counts give pairs where the new build took less time.

| Workload | Before | After | Change | Lower after | Before, pinned | After, pinned | Change | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bitset_and` | 0.094 | 0.060 | -36.0% | 9/12 | 0.060 | 0.060 | +0.9% | 5/12 |
| `service_dispatch` | 10.872 | 11.184 | +2.9% | 7/12 | 10.707 | 10.690 | -0.2% | 5/12 |
| `closure_hof_chain` | 2.396 | 1.872 | -21.9% | 6/12 | 2.193 | 1.985 | -9.5% | 8/12 |
| `fails_propagate` | 24.541 | 20.850 | -15.0% | 8/12 | 19.434 | 15.856 | -18.4% | 10/12 |
| `u64_to_str` | 72.788 | 73.356 | +0.8% | 7/12 | 78.397 | 70.938 | -9.5% | 6/12 |
| `str_to_u64` | 4.687 | 3.978 | -15.1% | 9/12 | 3.964 | 3.450 | -13.0% | 7/12 |
| `wire_varint_codec` | 95.516 | 101.954 | +6.7% | 6/12 | 97.078 | 88.539 | -8.8% | 8/12 |
| `alloc_churn_mixed` | 84.197 | 59.881 | -28.9% | 10/12 | 81.988 | 65.072 | -20.6% | 11/12 |
| `arena_alloc_20k` | 0.496 | 0.447 | -9.9% | 9/12 | 0.973 | 1.037 | +6.6% | 4/12 |
| `nested_map_vec_mut` | 45.564 | 44.650 | -2.0% | 5/12 | 43.228 | 47.197 | +9.2% | 4/12 |
| `json_parse` | 9.198 | 9.765 | +6.2% | 4/12 | 8.639 | 8.574 | -0.7% | 7/12 |
| `nbody` | 224.211 | 196.094 | -12.5% | 10/12 | 223.456 | 190.381 | -14.8% | 11/12 |
| `str_push` | 6.617 | 6.577 | -0.6% | 4/12 | 6.535 | 6.613 | +1.2% | 4/12 |
| `str_join` | 34.625 | 37.510 | +8.3% | 4/12 | 30.581 | 30.404 | -0.6% | 7/12 |
| `str_split_lines` | 1.273 | 1.401 | +10.1% | 5/12 | 1.259 | 1.141 | -9.4% | 6/12 |

## Whole-process CPU time

For each of the same 12 pairs, the parent recorded the child’s user and system CPU time with `getrusage`. These medians include startup, input preparation, all five passes and shutdown. The elapsed table above measures one pass. Compare before and after within a table. The [interactive chart](https://xcrap.github.io/vela/benchmarks/#process-cpu) shows both schedules.

| Workload | Before (ms) | After (ms) | Before, pinned (ms) | After, pinned (ms) |
| --- | ---: | ---: | ---: | ---: |
| `bitset_and` | 306.137 | 282.481 | 267.046 | 264.509 |
| `service_dispatch` | 68.026 | 68.702 | 63.263 | 64.915 |
| `closure_hof_chain` | 34.410 | 29.381 | 22.494 | 21.968 |
| `fails_propagate` | 136.684 | 119.298 | 104.615 | 90.374 |
| `u64_to_str` | 456.536 | 455.519 | 466.453 | 401.440 |
| `str_to_u64` | 85.380 | 80.749 | 65.293 | 58.028 |
| `wire_varint_codec` | 575.324 | 580.540 | 549.860 | 500.812 |
| `alloc_churn_mixed` | 475.880 | 327.719 | 443.320 | 370.315 |
| `arena_alloc_20k` | 10.530 | 10.829 | 14.108 | 16.875 |
| `nested_map_vec_mut` | 254.726 | 255.761 | 221.334 | 271.965 |
| `json_parse` | 87.473 | 84.225 | 67.004 | 66.233 |
| `nbody` | 1178.994 | 1018.845 | 1153.695 | 949.354 |
| `str_push` | 41.235 | 39.676 | 40.844 | 41.538 |
| `str_join` | 182.219 | 201.386 | 171.089 | 158.496 |
| `str_split_lines` | 82.415 | 76.140 | 61.435 | 66.945 |

## Arena allocation over 96 pairs

We checked arena allocation separately using [96 pairs on logical CPU 0](arena.json), alternating which Vela build ran first. The same workers still wrote 20,000 four-word records and folded 80,000 words into a checksum on every pass. The array uses the ordinary allocator. The separate cache for byte mappings used by packets cannot reuse this array.

| Metric | Before | After | Change |
| --- | ---: | ---: | ---: |
| Elapsed ms per pass | 0.5897 | 0.5905 | +0.1% |
| CPU ms per process | 9.6000 | 9.5045 | -1.0% |
| Minor faults per process | 1060 | 1059 | -0.1% |

The worker reports its median elapsed time over five passes. The table shows the median across all 96 processes for each version. The new build took less elapsed time in 56 of 96 pairs. Process CPU and fault counts cover startup, all five passes and shutdown. Both versions clear temporary row pointers at loop exit. This comparison checks how the new compiler affects the same arena workload.

Replay with `python3 -B bench/results/v0.9-linux-churn/runtime/compare.py --arena-only --replay bench/results/v0.9-linux-churn/runtime/arena.json`. To repeat the run, use `taskset -c CPU` with one available logical CPU, replacing `--replay` and its file with `--run BEFORE AFTER OUTPUT`. Use the two worker directories below and a fresh output file.

## Three languages on one CPU

To check the effect of scheduling, we [repeated four workloads](repeat.json) with all three languages pinned to the same logical CPU. Each binary matches the SHA-256 digest recorded in [the full run](../full.json). We ran all six language orders twice. The entries are elapsed medians in milliseconds from 12 processes per language, with five passes per process. We kept the original samples in the main report and dashboard.

| Workload | Vela | Rust | Blood |
| --- | ---: | ---: | ---: |
| `bitset_and` | 0.0609 | 0.1031 | 0.1192 |
| `arena_alloc_20k` | 0.6240 | 0.6956 | 0.6179 |
| `alloc_churn_mixed` | 45.2492 | 38.9161 | 40.4077 |
| `nbody` | 175.4440 | 161.8120 | 127.3928 |

Both CPU affinity and the time of the run changed. The repeat alone cannot tell us why absolute times moved. Replay with `python3 -B bench/results/v0.9-linux-churn/runtime/repeat.py`. To repeat the measurement, supply `--run` with the directory holding all three matching binaries (`vx`, `rs`, `bvr`), `--full` with the reference report and `--report` with a fresh file path.

## Minor page faults

The parent process counted minor page faults for each invocation of the two Vela workers. Counts include startup, input preparation and all five timed passes. Each entry is the median across 12 processes. A minor fault can occur on first access to a page. A lower count does not, by itself, establish lower CPU time or lower peak memory.

| Workload | Before | After | Before, pinned | After, pinned |
| --- | ---: | ---: | ---: | ---: |
| `bitset_and` | 2,129.5 | 2,128.0 | 2,129.0 | 2,128.0 |
| `service_dispatch` | 895.0 | 895.0 | 896.0 | 895.0 |
| `closure_hof_chain` | 1,875.5 | 1,874.0 | 1,876.0 | 1,874.0 |
| `fails_propagate` | 895.0 | 894.0 | 895.0 | 895.0 |
| `u64_to_str` | 8,711.5 | 8,710.0 | 8,711.0 | 8,711.0 |
| `str_to_u64` | 2,691.0 | 2,689.0 | 2,690.5 | 2,688.0 |
| `wire_varint_codec` | 9,387.0 | 9,385.0 | 9,387.0 | 9,385.5 |
| `alloc_churn_mixed` | 2,624.5 | 2,022.0 | 2,624.0 | 2,022.5 |
| `arena_alloc_20k` | 1,060.0 | 1,059.0 | 1,060.5 | 1,059.0 |
| `nested_map_vec_mut` | 4,455.0 | 4,452.0 | 4,455.0 | 4,451.5 |
| `json_parse` | 3,932.0 | 3,931.0 | 3,932.0 | 3,930.0 |
| `nbody` | 895.0 | 895.0 | 895.0 | 894.0 |
| `str_push` | 905.5 | 904.5 | 906.0 | 904.0 |
| `str_join` | 3,174.0 | 3,172.0 | 3,174.0 | 3,172.0 |
| `str_split_lines` | 3,109.0 | 3,107.5 | 3,109.0 | 3,107.0 |

## Memory use during bitset intersection

The [bitset comparison](../full.json) builds two input arrays once per process. Each timed pass computes the intersection of 10 million bits and counts the set bits. The intermediate array would occupy 156,250 words or 1,250,000 bytes. Both [Vela](../../../upstream/full/vela/numerics.vel) and [Rust](../../../upstream/full/rust/src/collections.rs) specify a temporary inside the operation. In both builds Vela combines the loops into a single reduction, removing the intermediate buffer. The original code still runs if runtime checks fail.

The [separate experiment](pages.json) runs the same executables in two modes. One runs one pass without a clock and the other runs five passes. The harness verifies the binary hashes and result, and counts minor page faults for each whole process. We alternated worker order and pass order across eight pairs per language on one logical CPU. Blood’s worker does not provide the single-pass mode, so it only appears in the elapsed comparisons.

| Worker | One pass | Five passes | Extra faults per additional pass |
| --- | ---: | ---: | ---: |
| Vela | 2126.0 | 2128.0 | 0.500 |
| Rust | 1453.5 | 1761.5 | 77.000 |

The last column is the difference of the two medians divided by four. A minor fault can occur on first access to a virtual page without reading from disk. The system page size was 4,096 bytes. These counts include process setup and input preparation. They cannot establish how much time a fault took or identify an individual allocation.

## Packets

The [packet experiment](packets.json) rotates two long-lived Vela workers. Each session starts with one excluded warm-up for each build. We used four sessions of 24 pairs. Each measured sample averages three calls on identical inputs. The worker checks every call against the C reference. Median thread CPU time per call changed from **0.9588 to 0.9411 ms** (-1.8%). The new build used less CPU time in **57 of 96 pairs**.

The packet kernel builds a byte stream, validates headers and sums readings. The [strict kernel suite](../kernels.json) interleaves packets with other workloads. The earlier run used 6 calls per Vela sample and the new run used 10. The median changed from 1.054 to 0.906 ms per call. See [the strict verdicts](../README.md#strict-cpu-results) for comparisons with Rust and Blood.

In isolation, all 96 pairs reproduced the answers for the same 24 inputs as the strict suite. Median minor page faults per three-call batch were 0 before and 0 after.

## All kernels on one logical CPU

We repeated all 13 kernels on logical CPU 0 with the same test inputs, compiler tools, Vela assembly and optimization flags. The race executable also matched byte for byte. All 819 edge cases and every sampled answer passed the independent reference. The [repeat](kernels.json) used a fresh pilot and the original statistical rules. Vela beat both rivals on 8 of 13 kernels in this repeat. We kept the first run in the overall score.

Each time is a median in milliseconds of thread CPU time per call. The verdicts and the number of calls per Vela sample apply to the repeat. Both the CPU affinity and the time of the run changed.

| Kernel | Initial Vela | Vela repeat | Rust repeat | Blood repeat | vs Rust | vs Blood | Calls |
| --- | ---: | ---: | ---: | ---: | --- | --- | ---: |
| fib | 0.954 | 0.950 | 3.555 | 3.232 | win | win | 11 |
| lcg | 0.338 | 0.349 | 0.896 | 0.892 | win | win | 20 |
| remainder | 6.819 | 6.305 | 7.253 | 6.863 | win | inconclusive | 2 |
| hailstone | 2.917 | 2.896 | 3.054 | 2.806 | inconclusive | inconclusive | 4 |
| strings | 1.023 | 0.955 | 4.375 | 2.773 | win | win | 14 |
| structs | 5.549 | 4.925 | 6.791 | 6.620 | win | win | 2 |
| heap | 1.412 | 1.269 | 3.297 | 3.534 | win | win | 3 |
| modules | 0.080 | 0.084 | 0.696 | 0.780 | win | win | 108 |
| signed | 3.259 | 2.975 | 2.986 | 2.658 | inconclusive | inconclusive | 3 |
| smooth | 4.068 | 4.197 | 4.006 | 4.348 | inconclusive | inconclusive | 3 |
| window | 3.573 | 3.661 | 3.428 | 3.517 | inconclusive | inconclusive | 4 |
| counts | 2.905 | 2.709 | 4.616 | 5.177 | win | win | 5 |
| packets | 0.906 | 1.101 | 1.949 | 2.033 | win | win | 8 |

To audit the results, run `python3 -B bench/replay_native.py bench/results/v0.9-linux-churn/runtime/kernels.json`. To repeat the measurement, follow the native Linux setup and run `taskset -c CPU python3 -B bench/run.py --strict --json .build/kernels-one.json` with one available logical CPU and a fresh output path.

## Packet batches

We compared the same two compiled Vela objects with [a separate driver](interleaved.py). The [raw results](interleaved.json) vary the number of packet calls and the work between batches. The light mix builds strings and counts dictionary keys once before each batch. The heavy mix runs 13 string builds, seven byte histograms, four rolling windows and four dictionary counts. These fixed counts come from the [previous strict suite](../../v0.9-linux-lifetimes/kernels.json). They keep the pressure on each worker the same even if this round calibrates differently. Each of the nine conditions starts a fresh worker for each version, discards one warm-up batch, then alternates which worker runs first for 24 pairs. The driver checks every answer against the C reference.

The first two time columns show median thread CPU milliseconds per packet call. The middle columns show minor page faults over the packet batch, excluding any preceding work. The last two columns include the entire batch and all preceding work in that sample. Reference calculations run outside both timers. A lower page fault count alone does not establish a time saving.

| Calls | Work before batch | Before | After | Quicker pairs | Faults before | Faults after | Total before (ms) | Total after (ms) |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | None | 1.1788 | 1.0508 | 14/24 | 0.0 | 0.0 | 1.1817 | 1.0551 |
| 1 | Light mix | 0.8980 | 0.9747 | 12/24 | 0.0 | 0.0 | 4.8709 | 4.9913 |
| 1 | Heavy mix | 0.9535 | 1.1079 | 14/24 | 0.0 | 0.0 | 51.9204 | 56.0982 |
| 2 | None | 1.0241 | 0.8194 | 13/24 | 0.0 | 0.0 | 2.0860 | 1.6405 |
| 2 | Light mix | 1.6324 | 1.5805 | 11/24 | 0.0 | 0.0 | 8.1488 | 8.7019 |
| 2 | Heavy mix | 1.0358 | 0.9896 | 15/24 | 0.0 | 0.0 | 59.7511 | 59.9467 |
| 7 | None | 1.0172 | 0.8648 | 15/24 | 0.0 | 0.0 | 7.1229 | 6.0584 |
| 7 | Light mix | 1.0306 | 0.9577 | 16/24 | 0.0 | 0.0 | 11.1047 | 10.5117 |
| 7 | Heavy mix | 1.0261 | 0.9714 | 15/24 | 0.0 | 0.0 | 61.8376 | 55.0070 |

These nine conditions help separate the effect of batch size from the cost of other allocations. They do not model every workload in the strict suite and have no pass threshold. Replay with `python3 -B bench/results/v0.9-linux-churn/runtime/interleaved.py`. After building both workers below, add `--run "$out/before-packet" "$out/after-packet" --report "$out/interleaved.json"` to collect fresh samples.

## Reproduce

From the repository root, follow the [native setup](../../../README.md#native-linux-x86-64). Use the same toolchains as the archived reports. Copy the path of this directory into `reports` before changing checkouts. Build each worker from the corresponding clean checkout. Use `dadc86d` for the previous full worker, `3d3ed28` for the previous packet worker, and `2459f8c` for both new workers. Use separate, fresh directories and keep both outputs on the same host.

```sh
export VELA_DRIVER=self-hosted
reports="$PWD/bench/results/v0.9-linux-churn/runtime"
resident="$PWD/bench/results/v0.9-linux-packets/paired/resident.py"
out=$(mktemp -d)
# Set the three checkout roots to the revisions above.
(cd "$before_checkout" && python3 -B "$reports/compare.py" --build "$out/before")
(cd "$before_packet_checkout" && python3 -B "$resident" build "$out/before-packet")
(cd "$after_checkout" && python3 -B "$reports/compare.py" --build "$out/after" &&
 python3 -B "$resident" build "$out/after-packet")
python3 -B "$reports/compare.py" --run "$out/before" "$out/after" "$out/first.json"
cpu=$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')
taskset -c "$cpu" python3 -B "$reports/compare.py" --run "$out/before" "$out/after" "$out/second.json"
python3 -B "$resident" compare "$out/before-packet" "$out/after-packet" > "$out/packets.json"
```

Replay page counts with `python3 -B "$reports/pages.py"`. To repeat with the archived builds, put the Rust worker from `.build/bvr-rust/release/bvr-rust` next to the new `vx` with the name `rs` and pass `--run "$out/after" --report "$out/pages.json"`. For another build, pass `--full` with its corresponding full report.

To audit the two archived runs without timing, use `python3 -B "$reports/compare.py"` and `python3 -B "$reports/compare.py" --replay "$reports/pinned.json"`. The script compares the assembly, compiler, checksums and build settings with each corresponding full report.
