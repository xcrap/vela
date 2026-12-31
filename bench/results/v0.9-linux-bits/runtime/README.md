# Runtime comparisons on x86-64 Linux

We compared the self-hosted compiler at [`cddfc5b`](https://github.com/xcrap/vela/commit/cddfc5b93ce9a04da04bb831ca624c41af1c3b89) with [`28bc9be`](https://github.com/xcrap/vela/commit/28bc9bed65e727b7545818859f5833a7e687269f). The earlier compiler is the one in [the previous report](../../v0.9-linux-inline/README.md). Both builds used the same program, inputs and timing code. The published [three-language comparison](../full.json) has separate samples.

## Fifteen paired workloads

[Run one](paired.json) used the normal CPU affinity. For [run two](pinned.json), we pinned both executables to the same logical CPU. The two executables take turns running first. The harness checks the result before timing and on each invocation. Each process reports the median of five passes excluding startup and fixture generation. The times below are medians across 12 processes per build in each run, in milliseconds. Negative percentages mean less time. The counts give pairs where the new build took less time.

| Workload | Before | After | Change | Lower after | Before, pinned | After, pinned | Change | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bitset_and` | 3.065 | 0.814 | -73.5% | 10/12 | 2.322 | 0.711 | -69.4% | 10/12 |
| `service_dispatch` | 10.814 | 10.848 | +0.3% | 5/12 | 10.193 | 10.139 | -0.5% | 10/12 |
| `closure_hof_chain` | 3.430 | 2.299 | -33.0% | 7/12 | 2.012 | 2.352 | +16.9% | 6/12 |
| `fails_propagate` | 26.658 | 27.319 | +2.5% | 7/12 | 21.700 | 22.698 | +4.6% | 6/12 |
| `u64_to_str` | 83.862 | 83.136 | -0.9% | 6/12 | 82.305 | 82.419 | +0.1% | 7/12 |
| `str_to_u64` | 3.914 | 4.019 | +2.7% | 5/12 | 3.485 | 4.139 | +18.8% | 3/12 |
| `wire_varint_codec` | 108.544 | 110.741 | +2.0% | 7/12 | 110.264 | 117.901 | +6.9% | 3/12 |
| `alloc_churn_mixed` | 117.005 | 107.294 | -8.3% | 10/12 | 127.767 | 112.427 | -12.0% | 10/12 |
| `arena_alloc_20k` | 1.539 | 0.909 | -40.9% | 9/12 | 1.328 | 0.905 | -31.9% | 10/12 |
| `nested_map_vec_mut` | 55.910 | 55.435 | -0.9% | 7/12 | 48.141 | 47.921 | -0.5% | 8/12 |
| `json_parse` | 14.256 | 14.975 | +5.0% | 6/12 | 12.120 | 12.576 | +3.8% | 5/12 |
| `nbody` | 261.692 | 266.910 | +2.0% | 6/12 | 245.710 | 251.543 | +2.4% | 6/12 |
| `str_push` | 6.622 | 7.717 | +16.5% | 4/12 | 7.428 | 7.404 | -0.3% | 6/12 |
| `str_join` | 41.890 | 46.014 | +9.8% | 4/12 | 33.955 | 33.217 | -2.2% | 8/12 |
| `str_split_lines` | 1.178 | 1.328 | +12.7% | 5/12 | 1.184 | 1.136 | -4.1% | 6/12 |

## Three languages on one CPU

We saw a large difference between earlier bitset measurements and the full comparison. We [repeated three workloads](repeat.json) with all three languages pinned to the same logical CPU. Each binary matches the SHA-256 digest recorded in [the full run](../full.json). We ran all six language orders twice. The entries are elapsed medians in milliseconds from 12 processes per language, with five passes per process. We kept the original samples in the main report and dashboard.

| Workload | Vela | Rust | Blood |
| --- | ---: | ---: | ---: |
| `bitset_and` | 1.1470 | 0.0982 | 0.0964 |
| `arena_alloc_20k` | 0.6079 | 0.5001 | 0.4105 |
| `alloc_churn_mixed` | 121.8308 | 38.2929 | 47.6559 |

Both CPU affinity and the time of the run changed. The repeat alone cannot tell us why absolute times moved. Replay with `python3 -B bench/results/v0.9-linux-bits/runtime/repeat.py`. To repeat the measurement, supply `--run` with the directory holding all three matching binaries (`vx`, `rs`, `bvr`), `--full` with the reference report and `--report` with a fresh file path.

## Memory use during bitset intersection

The [bitset comparison](../full.json) builds two input arrays once per process. Each timed pass computes the intersection of 10 million bits and counts the set bits. The result occupies 156,250 words or 1,250,000 bytes. Both [Vela](../../../upstream/full/vela/numerics.vel) and [Rust](../../../upstream/full/rust/src/collections.rs) create the result inside the operation.

The [separate experiment](pages.json) runs the same executables in two modes. One runs one pass without a clock and the other runs five passes. The harness verifies the binary hashes and result, and counts minor page faults for each whole process. We alternated worker order and pass order across eight pairs per language on one logical CPU. Blood’s worker does not provide the single-pass mode, so it only appears in the elapsed comparisons.

| Worker | One pass | Five passes | Extra faults per additional pass |
| --- | ---: | ---: | ---: |
| Vela | 2431.0 | 3396.0 | 241.250 |
| Rust | 1453.0 | 1761.0 | 77.000 |

The last column is the difference of the two medians divided by four. A minor fault can occur on first access to a virtual page without reading from disk. The system page size was 4,096 bytes. These counts include process setup and input preparation. They cannot establish how much time a fault took or identify an individual allocation.

## Packets

The [packet experiment](packets.json) rotates two long-lived Vela workers. Each session starts with one excluded warm-up for each build. We used four sessions of 24 pairs. Each measured sample averages three calls on identical inputs. The worker checks every call against the C reference. Median thread CPU time per call changed from **0.9672 to 0.8877 ms** (-8.2%). The new build used less CPU time in **50 of 96 pairs**.

The packet kernel builds a byte stream, validates headers and sums readings. This experiment compares Vela versions. The [strict results](../README.md#strict-cpu-results) compare Vela with Blood and Rust using their own inputs and timing procedure.

## Reproduce

From the repository root, follow the [native setup](../../../README.md#native-linux-x86-64). Use the same toolchains as the archived reports. Copy the path of this directory into `reports` before changing checkouts. Build each worker from the corresponding clean checkout. Use separate, fresh directories and keep both outputs on the same host.

```sh
export VELA_DRIVER=self-hosted
reports="$PWD/bench/results/v0.9-linux-bits/runtime"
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
