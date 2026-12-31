# Runtime comparisons on x86-64 Linux

We compared the self-hosted compiler at [`28bc9be`](https://github.com/xcrap/vela/commit/28bc9bed65e727b7545818859f5833a7e687269f) with [`92961a5`](https://github.com/xcrap/vela/commit/92961a5cf7fa82770bcc06679d0399e846fb580d). The earlier compiler is the one in [the previous report](../../v0.9-linux-bits/README.md). Both builds used the same program, inputs and timing code. The published [three-language comparison](../full.json) has separate samples.

## Fifteen paired workloads

[Run one](paired.json) used the normal CPU affinity. For [run two](pinned.json), we pinned both executables to the same logical CPU. The two executables take turns running first. The harness checks the result before timing and on each invocation. Each process reports the median of five passes excluding startup and fixture generation. The times below are medians across 12 processes per build in each run, in milliseconds. Negative percentages mean less time. The counts give pairs where the new build took less time.

| Workload | Before | After | Change | Lower after | Before, pinned | After, pinned | Change | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bitset_and` | 4.553 | 0.084 | -98.1% | 12/12 | 0.759 | 0.052 | -93.1% | 12/12 |
| `service_dispatch` | 13.252 | 13.017 | -1.8% | 6/12 | 10.239 | 11.699 | +14.3% | 5/12 |
| `closure_hof_chain` | 1.877 | 1.810 | -3.6% | 6/12 | 1.988 | 2.211 | +11.2% | 3/12 |
| `fails_propagate` | 23.460 | 26.617 | +13.5% | 4/12 | 25.226 | 24.732 | -2.0% | 6/12 |
| `u64_to_str` | 76.476 | 84.481 | +10.5% | 3/12 | 73.685 | 71.069 | -3.5% | 6/12 |
| `str_to_u64` | 3.655 | 3.808 | +4.2% | 6/12 | 5.723 | 4.938 | -13.7% | 8/12 |
| `wire_varint_codec` | 124.675 | 112.710 | -9.6% | 5/12 | 103.699 | 103.157 | -0.5% | 6/12 |
| `alloc_churn_mixed` | 130.244 | 77.496 | -40.5% | 12/12 | 124.501 | 93.380 | -25.0% | 11/12 |
| `arena_alloc_20k` | 0.731 | 0.930 | +27.2% | 3/12 | 0.593 | 0.611 | +2.9% | 7/12 |
| `nested_map_vec_mut` | 52.950 | 44.788 | -15.4% | 9/12 | 43.694 | 42.733 | -2.2% | 6/12 |
| `json_parse` | 13.921 | 11.449 | -17.8% | 9/12 | 12.872 | 10.731 | -16.6% | 11/12 |
| `nbody` | 255.418 | 245.303 | -4.0% | 7/12 | 252.075 | 249.824 | -0.9% | 6/12 |
| `str_push` | 7.443 | 7.975 | +7.2% | 4/12 | 7.581 | 6.526 | -13.9% | 9/12 |
| `str_join` | 39.522 | 33.688 | -14.8% | 10/12 | 36.330 | 32.929 | -9.4% | 8/12 |
| `str_split_lines` | 1.657 | 1.313 | -20.8% | 6/12 | 1.038 | 1.073 | +3.4% | 6/12 |

## Three languages on one CPU

To check the effect of scheduling, we [repeated three workloads](repeat.json) with all three languages pinned to the same logical CPU. Each binary matches the SHA-256 digest recorded in [the full run](../full.json). We ran all six language orders twice. The entries are elapsed medians in milliseconds from 12 processes per language, with five passes per process. We kept the original samples in the main report and dashboard.

| Workload | Vela | Rust | Blood |
| --- | ---: | ---: | ---: |
| `bitset_and` | 0.0648 | 0.1489 | 0.1219 |
| `arena_alloc_20k` | 1.1298 | 0.8877 | 0.7378 |
| `alloc_churn_mixed` | 84.4304 | 38.7872 | 42.8529 |

Both CPU affinity and the time of the run changed. The repeat alone cannot tell us why absolute times moved. Replay with `python3 -B bench/results/v0.9-linux-reuse/runtime/repeat.py`. To repeat the measurement, supply `--run` with the directory holding all three matching binaries (`vx`, `rs`, `bvr`), `--full` with the reference report and `--report` with a fresh file path.

## Minor page faults

The parent process counted minor page faults for each invocation of the two Vela workers. Counts include startup, input preparation and all five timed passes. Each entry is the median across 12 processes. A minor fault can occur on first access to a page. A lower count does not, by itself, establish lower CPU time or lower peak memory.

| Workload | Before | After | Before, pinned | After, pinned |
| --- | ---: | ---: | ---: | ---: |
| `bitset_and` | 3,398.0 | 2,128.0 | 3,398.0 | 2,128.5 |
| `service_dispatch` | 895.0 | 894.5 | 895.0 | 895.0 |
| `closure_hof_chain` | 1,871.0 | 1,875.0 | 1,871.5 | 1,874.0 |
| `fails_propagate` | 895.0 | 894.0 | 896.0 | 894.0 |
| `u64_to_str` | 8,957.5 | 8,710.5 | 8,957.0 | 8,711.0 |
| `str_to_u64` | 3,506.0 | 2,688.0 | 3,506.0 | 2,688.0 |
| `wire_varint_codec` | 9,386.0 | 9,386.0 | 9,386.0 | 9,385.0 |
| `alloc_churn_mixed` | 10,141.0 | 2,623.0 | 10,141.0 | 2,623.5 |
| `arena_alloc_20k` | 1,685.0 | 1,382.0 | 1,685.5 | 1,381.0 |
| `nested_map_vec_mut` | 12,094.0 | 4,452.0 | 12,094.0 | 4,452.0 |
| `json_parse` | 10,258.0 | 3,931.0 | 10,259.0 | 3,930.0 |
| `nbody` | 896.0 | 894.5 | 896.0 | 895.0 |
| `str_push` | 905.0 | 904.0 | 906.0 | 904.0 |
| `str_join` | 10,141.5 | 3,172.0 | 10,142.0 | 3,172.0 |
| `str_split_lines` | 3,109.0 | 3,107.0 | 3,110.0 | 3,107.5 |

## Memory use during bitset intersection

The [bitset comparison](../full.json) builds two input arrays once per process. Each timed pass computes the intersection of 10 million bits and counts the set bits. The result occupies 156,250 words or 1,250,000 bytes. Both [Vela](../../../upstream/full/vela/numerics.vel) and [Rust](../../../upstream/full/rust/src/collections.rs) specify a temporary inside the operation. In this build Vela combines both loops into a single reduction, removing the intermediate buffer. The original code still runs if runtime checks fail.

The [separate experiment](pages.json) runs the same executables in two modes. One runs one pass without a clock and the other runs five passes. The harness verifies the binary hashes and result, and counts minor page faults for each whole process. We alternated worker order and pass order across eight pairs per language on one logical CPU. Blood’s worker does not provide the single-pass mode, so it only appears in the elapsed comparisons.

| Worker | One pass | Five passes | Extra faults per additional pass |
| --- | ---: | ---: | ---: |
| Vela | 2126.0 | 2128.0 | 0.500 |
| Rust | 1453.5 | 1761.0 | 76.875 |

The last column is the difference of the two medians divided by four. A minor fault can occur on first access to a virtual page without reading from disk. The system page size was 4,096 bytes. These counts include process setup and input preparation. They cannot establish how much time a fault took or identify an individual allocation.

## Packets

The [packet experiment](packets.json) rotates two long-lived Vela workers. Each session starts with one excluded warm-up for each build. We used four sessions of 24 pairs. Each measured sample averages three calls on identical inputs. The worker checks every call against the C reference. Median thread CPU time per call changed from **1.1270 to 1.1310 ms** (+0.4%). The new build used less CPU time in **49 of 96 pairs**.

The packet kernel builds a byte stream, validates headers and sums readings. The [strict kernel suite](../kernels.json) interleaves packets with other workloads. It calibrated 7 calls per Vela sample for the earlier build and 1 for the current one. The median rose from 5.143 to 14.049 ms per call. The [strict verdict](../README.md#strict-cpu-results) is a loss against both rivals.

In the isolated comparison, all 96 pairs reproduced the answers for the same 24 inputs as the strict suite. Median minor page faults per three-call batch were 0 before and 0 after. Batch size and the history of earlier allocations differ between experiments. Neither comparison isolates the cause of the timing difference.

## Reproduce

From the repository root, follow the [native setup](../../../README.md#native-linux-x86-64). Use the same toolchains as the archived reports. Copy the path of this directory into `reports` before changing checkouts. Build each worker from the corresponding clean checkout. Use separate, fresh directories and keep both outputs on the same host.

```sh
export VELA_DRIVER=self-hosted
reports="$PWD/bench/results/v0.9-linux-reuse/runtime"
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
