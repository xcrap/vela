# Runtime comparisons on x86-64 Linux

We compared the self-hosted compiler at [`92961a5`](https://github.com/xcrap/vela/commit/92961a5cf7fa82770bcc06679d0399e846fb580d) with [`1d1dc25`](https://github.com/xcrap/vela/commit/1d1dc25063f1105b85c48547ee368b071791bd97). The earlier compiler is the one in [the previous report](../../v0.9-linux-reuse/README.md). Both builds used the same program, inputs and timing code. The published [three-language comparison](../full.json) has separate samples.

## Fifteen paired workloads

[Run one](paired.json) used the normal CPU affinity. For [run two](pinned.json), we pinned both executables to the same logical CPU. The two executables take turns running first. The harness checks the result before timing and on each invocation. Each process reports the median of five passes excluding startup and fixture generation. The times below are medians across 12 processes per build in each run, in milliseconds. Negative percentages mean less time. The counts give pairs where the new build took less time.

| Workload | Before | After | Change | Lower after | Before, pinned | After, pinned | Change | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bitset_and` | 0.054 | 0.051 | -5.4% | 6/12 | 0.056 | 0.047 | -15.5% | 8/12 |
| `service_dispatch` | 9.763 | 10.257 | +5.1% | 2/12 | 10.435 | 9.369 | -10.2% | 8/12 |
| `closure_hof_chain` | 2.388 | 2.151 | -9.9% | 7/12 | 2.412 | 1.904 | -21.1% | 10/12 |
| `fails_propagate` | 22.708 | 21.615 | -4.8% | 6/12 | 22.313 | 24.777 | +11.0% | 3/12 |
| `u64_to_str` | 92.606 | 82.824 | -10.6% | 7/12 | 72.604 | 67.562 | -6.9% | 7/12 |
| `str_to_u64` | 4.779 | 4.280 | -10.5% | 10/12 | 4.198 | 3.898 | -7.2% | 7/12 |
| `wire_varint_codec` | 113.713 | 112.318 | -1.2% | 5/12 | 97.049 | 94.849 | -2.3% | 7/12 |
| `alloc_churn_mixed` | 76.906 | 83.210 | +8.2% | 4/12 | 71.195 | 75.445 | +6.0% | 4/12 |
| `arena_alloc_20k` | 1.114 | 1.287 | +15.6% | 4/12 | 0.730 | 0.935 | +28.1% | 3/12 |
| `nested_map_vec_mut` | 44.693 | 43.497 | -2.7% | 5/12 | 38.187 | 44.577 | +16.7% | 4/12 |
| `json_parse` | 9.658 | 9.237 | -4.4% | 5/12 | 11.052 | 9.948 | -10.0% | 9/12 |
| `nbody` | 256.559 | 249.257 | -2.8% | 7/12 | 266.837 | 239.103 | -10.4% | 9/12 |
| `str_push` | 8.147 | 8.774 | +7.7% | 5/12 | 7.330 | 6.638 | -9.4% | 9/12 |
| `str_join` | 38.784 | 37.153 | -4.2% | 6/12 | 45.161 | 43.643 | -3.4% | 7/12 |
| `str_split_lines` | 1.804 | 1.361 | -24.5% | 9/12 | 2.174 | 1.932 | -11.1% | 6/12 |

## Arena allocation over 96 pairs

The first two runs showed longer elapsed times for arena allocation. We followed up with [96 pairs on logical CPU 0](arena.json), alternating which Vela build ran first. The same workers still wrote 20,000 four-word records and folded 80,000 words into a checksum on every pass. The array uses the ordinary allocator. The separate cache for byte mappings used by packets cannot reuse this array.

| Metric | Before | After | Change |
| --- | ---: | ---: | ---: |
| Elapsed ms per pass | 0.6269 | 0.6418 | +2.4% |
| CPU ms per process | 10.0930 | 10.3980 | +3.0% |
| Minor faults per process | 1382 | 1381 | -0.1% |

The worker reports its median elapsed time over five passes. The table shows the median across all 96 processes for each version. The new build took less elapsed time in 44 of 96 pairs. Process CPU and fault counts cover startup, all five passes and shutdown. On x86-64 the compiler now reuses two values it just stored in the frame during the final fold. These comparisons include all compiler changes, so they cannot isolate the effect of those two loads.

Replay with `python3 -B bench/results/v0.9-linux-locality/runtime/compare.py --arena-only --replay bench/results/v0.9-linux-locality/runtime/arena.json`. To repeat the run, use `taskset -c CPU` with one available logical CPU, replacing `--replay` and its file with `--run BEFORE AFTER OUTPUT`. Use the two worker directories below and a fresh output file.

## Three languages on one CPU

To check the effect of scheduling, we [repeated four workloads](repeat.json) with all three languages pinned to the same logical CPU. Each binary matches the SHA-256 digest recorded in [the full run](../full.json). We ran all six language orders twice. The entries are elapsed medians in milliseconds from 12 processes per language, with five passes per process. We kept the original samples in the main report and dashboard.

| Workload | Vela | Rust | Blood |
| --- | ---: | ---: | ---: |
| `bitset_and` | 0.0585 | 0.2095 | 0.1494 |
| `arena_alloc_20k` | 0.6722 | 0.6006 | 0.5412 |
| `alloc_churn_mixed` | 82.1279 | 34.6612 | 48.0219 |
| `nbody` | 244.8911 | 163.7691 | 128.0253 |

Both CPU affinity and the time of the run changed. The repeat alone cannot tell us why absolute times moved. Replay with `python3 -B bench/results/v0.9-linux-locality/runtime/repeat.py`. To repeat the measurement, supply `--run` with the directory holding all three matching binaries (`vx`, `rs`, `bvr`), `--full` with the reference report and `--report` with a fresh file path.

## Minor page faults

The parent process counted minor page faults for each invocation of the two Vela workers. Counts include startup, input preparation and all five timed passes. Each entry is the median across 12 processes. A minor fault can occur on first access to a page. A lower count does not, by itself, establish lower CPU time or lower peak memory.

| Workload | Before | After | Before, pinned | After, pinned |
| --- | ---: | ---: | ---: | ---: |
| `bitset_and` | 2,130.0 | 2,128.0 | 2,130.0 | 2,128.5 |
| `service_dispatch` | 895.0 | 894.0 | 895.5 | 894.0 |
| `closure_hof_chain` | 1,875.5 | 1,873.5 | 1,875.5 | 1,874.0 |
| `fails_propagate` | 895.0 | 894.5 | 895.0 | 894.0 |
| `u64_to_str` | 8,712.0 | 8,710.0 | 8,712.5 | 8,710.0 |
| `str_to_u64` | 2,691.0 | 2,688.5 | 2,691.0 | 2,688.0 |
| `wire_varint_codec` | 9,387.0 | 9,385.0 | 9,388.0 | 9,386.0 |
| `alloc_churn_mixed` | 2,625.0 | 2,624.0 | 2,625.0 | 2,623.0 |
| `arena_alloc_20k` | 1,382.0 | 1,381.0 | 1,382.0 | 1,381.0 |
| `nested_map_vec_mut` | 4,455.0 | 4,451.0 | 4,455.0 | 4,451.0 |
| `json_parse` | 3,933.0 | 3,930.5 | 3,933.0 | 3,930.0 |
| `nbody` | 896.0 | 894.0 | 896.0 | 895.0 |
| `str_push` | 905.5 | 904.0 | 905.0 | 904.5 |
| `str_join` | 3,175.0 | 3,172.0 | 3,174.0 | 3,172.0 |
| `str_split_lines` | 3,109.5 | 3,107.5 | 3,110.0 | 3,108.0 |

## Memory use during bitset intersection

The [bitset comparison](../full.json) builds two input arrays once per process. Each timed pass computes the intersection of 10 million bits and counts the set bits. The intermediate array would occupy 156,250 words or 1,250,000 bytes. Both [Vela](../../../upstream/full/vela/numerics.vel) and [Rust](../../../upstream/full/rust/src/collections.rs) specify a temporary inside the operation. In both builds Vela combines the loops into a single reduction, removing the intermediate buffer. The original code still runs if runtime checks fail.

The [separate experiment](pages.json) runs the same executables in two modes. One runs one pass without a clock and the other runs five passes. The harness verifies the binary hashes and result, and counts minor page faults for each whole process. We alternated worker order and pass order across eight pairs per language on one logical CPU. Blood’s worker does not provide the single-pass mode, so it only appears in the elapsed comparisons.

| Worker | One pass | Five passes | Extra faults per additional pass |
| --- | ---: | ---: | ---: |
| Vela | 2126.0 | 2127.5 | 0.375 |
| Rust | 1453.0 | 1761.0 | 77.000 |

The last column is the difference of the two medians divided by four. A minor fault can occur on first access to a virtual page without reading from disk. The system page size was 4,096 bytes. These counts include process setup and input preparation. They cannot establish how much time a fault took or identify an individual allocation.

## Packets

The [packet experiment](packets.json) rotates two long-lived Vela workers. Each session starts with one excluded warm-up for each build. We used four sessions of 24 pairs. Each measured sample averages three calls on identical inputs. The worker checks every call against the C reference. Median thread CPU time per call changed from **1.1601 to 1.2159 ms** (+4.8%). The new build used less CPU time in **42 of 96 pairs**.

The packet kernel builds a byte stream, validates headers and sums readings. The [strict kernel suite](../kernels.json) interleaves packets with other workloads. Calibration selected one call per Vela sample for the earlier build and two for the current one. The median changed from 14.049 to 8.803 ms per call. See [the strict verdicts](../README.md#strict-cpu-results) for comparisons with Rust and Blood.

In isolation, all 96 pairs reproduced the answers for the same 24 inputs as the strict suite. Median minor page faults per three-call batch were 0 before and 0 after.

## Packet batches

We compared the same two compiled Vela objects with [a separate driver](interleaved.py). The [raw results](interleaved.json) vary the number of packet calls and the work between batches. In mixed runs each worker creates strings and counts dictionary keys once before each batch. Each of the six conditions starts a fresh worker for each version, discards one warm-up batch, then alternates which worker runs first for 24 pairs. The driver checks every answer against the C reference.

The first two time columns show median thread CPU milliseconds per packet call. The middle columns show minor page faults over the packet batch, excluding any preceding work. The last two columns include the entire batch and any preceding string and dictionary calls. Reference calculations run outside both timers. A lower page fault count alone does not establish a time saving.

| Calls | Work before batch | Before | After | Quicker pairs | Faults before | Faults after | Total before (ms) | Total after (ms) |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | None | 0.7592 | 0.7361 | 14/24 | 0.0 | 0.0 | 0.7619 | 0.7398 |
| 1 | Strings and counts | 3.4395 | 0.9806 | 21/24 | 257.0 | 0.0 | 8.4962 | 4.5267 |
| 2 | None | 1.2948 | 1.3954 | 15/24 | 0.0 | 0.0 | 2.5942 | 2.7946 |
| 2 | Strings and counts | 7.9936 | 1.3884 | 23/24 | 514.0 | 0.0 | 19.6057 | 8.3828 |
| 7 | None | 1.1612 | 1.0590 | 14/24 | 0.0 | 0.0 | 8.1310 | 7.4148 |
| 7 | Strings and counts | 4.2124 | 0.9382 | 21/24 | 1799.0 | 0.0 | 33.2920 | 10.0506 |

These six conditions help separate the effect of batch size from the cost of other allocations. They do not model every workload in the strict suite and have no pass threshold. Replay with `python3 -B bench/results/v0.9-linux-locality/runtime/interleaved.py`. After building both workers below, add `--run "$out/before-packet" "$out/after-packet" --report "$out/interleaved.json"` to collect fresh samples.

## Reproduce

From the repository root, follow the [native setup](../../../README.md#native-linux-x86-64). Use the same toolchains as the archived reports. Copy the path of this directory into `reports` before changing checkouts. Build each worker from the corresponding clean checkout. Use separate, fresh directories and keep both outputs on the same host.

```sh
export VELA_DRIVER=self-hosted
reports="$PWD/bench/results/v0.9-linux-locality/runtime"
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
