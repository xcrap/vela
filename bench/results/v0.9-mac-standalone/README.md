# Apple Silicon standalone benchmark snapshot

These measurements came from an Apple M4 Pro running macOS 27.2.1, Rust 1.98.1 and Blood 0.0.24. The checkout was [1ca50e7](https://github.com/xcrap/vela/commit/1ca50e7417d542ec4b30dbaef493e723eb7c8f9d) with the original Mac benchmark adapter and UTF-8 changes applied. They predate the two-register compiler and the [integrated assembly adapter](https://github.com/xcrap/vela/commit/5f061df69a8b79eef8f0e6e3a5b71c866d79752c). Use the [standalone Mac runners](../../darwin/README.md) to measure a newer checkout.

The ten comparison reports have identical hashes for Vela's compiler, loader and optimizer. Their raw samples reproduced the recorded CPU verdicts. The Mac ran one suite at a time on AC power with other processes active. Background load varied, so small differences across runs warrant another measurement.

## Findings

Vela beat both rivals on `fib` and `lcg` in both runs. The optimizer combines 64 recurrence steps at once. Decimal formatting beat Rust and lost to Blood. The strict performance gate failed. The extra Particles comparison has no release gate.

The Mac checked all 819 kernel edge cases, 48 upstream inputs and 318 Particles calls. Four applications produced matching outputs. Balance and Expenses could not build under standalone Vela because the Mac path lacked the SQLite adapter. Neither skipped app counts as a win. The Mac handoff did not include the full 41 workloads or the network suites.

Each time column gives median CPU milliseconds for run 1 / run 2. The verdicts are Vela's. Every pair of runs gave the same verdict for each rival. The kernel and upstream drivers use thread CPU time. The apps include child startup and use process CPU time.

## Kernels

[Run 1](kernels-1.json) · [Run 2](kernels-2.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.162 / 0.160 | 2.008 / 1.993 | 2.013 / 1.998 | win | win |
| lcg | 0.063 / 0.062 | 4.038 / 3.977 | 4.028 / 3.986 | win | win |
| remainder | 4.301 / 4.255 | 4.031 / 3.956 | 4.014 / 3.964 | loss | loss |
| hailstone | 2.497 / 2.461 | 2.028 / 2.017 | 2.029 / 2.016 | loss | loss |
| strings | 12.534 / 15.621 | 3.081 / 3.043 | 1.116 / 1.127 | loss | loss |
| structs | 9.460 / 10.974 | 3.773 / 3.747 | 3.768 / 3.742 | loss | loss |
| heap | 2.669 / 2.625 | 2.059 / 2.046 | 2.059 / 2.034 | loss | loss |
| modules | 7.778 / 7.751 | 0.751 / 0.748 | 0.758 / 0.755 | loss | loss |
| signed | 6.432 / 6.379 | 1.299 / 1.285 | 1.558 / 1.548 | loss | loss |
| smooth | 10.181 / 10.069 | 2.012 / 1.980 | 2.017 / 1.982 | loss | loss |
| window | 2.831 / 2.805 | 2.079 / 2.042 | 2.078 / 2.048 | loss | loss |
| counts | 11.832 / 16.683 | 1.927 / 1.891 | 1.165 / 1.159 | loss | loss |
| packets | 12.748 / 13.303 | 1.136 / 1.128 | 1.139 / 1.133 | loss | loss |

## Upstream CPU

[Run 1](upstream-1.json) · [Run 2](upstream-2.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 2.357 / 2.337 | 0.355 / 0.336 | 0.353 / 0.335 | loss | loss |
| u64_to_str | 73.082 / 72.089 | 108.602 / 105.220 | 19.573 / 19.428 | win | loss |
| vec_index_write | 2.428 / 2.394 | 1.009 / 1.001 | 1.013 / 0.999 | loss | loss |

## Particles

[Run 1](particles-1.json) · [Run 2](particles-2.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| particles | 123.434 / 123.193 | 52.711 / 52.394 | 96.867 / 96.423 | loss | loss |

## Apps with scalar validation

[Run 1](apps-scalar-1.json) · [Run 2](apps-scalar-2.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| textstat | 20.419 / 19.758 | 5.997 / 5.588 | 3.724 / 3.408 | loss | loss |
| ledger | 8.203 / 7.410 | 3.507 / 3.120 | 3.574 / 3.119 | loss | loss |
| manifest | 5.385 / 4.979 | 2.647 / 2.272 | 2.425 / 2.131 | loss | loss |
| tokens | 2.529 / 2.493 | 1.558 / 1.508 | 1.454 / 1.442 | loss | loss |

## Apps with NEON validation

[Run 1](apps-neon-1.json) · [Run 2](apps-neon-2.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| textstat | 19.389 / 19.851 | 5.837 / 6.205 | 3.645 / 3.939 | loss | loss |
| ledger | 6.538 / 7.069 | 3.107 / 3.579 | 3.136 / 3.564 | loss | loss |
| manifest | 4.599 / 4.589 | 2.349 / 2.283 | 2.192 / 2.082 | loss | loss |
| tokens | 2.439 / 2.637 | 1.496 / 1.698 | 1.419 / 1.604 | loss | loss |

## UTF-8

The [separate probe](utf8.json) records summaries of nine rounds per case, without individual samples. It compares scalar and NEON paths on the Mac at the same revision. Below are valid 16 MiB inputs to `scan.utf8`. This interface accepts NUL. The probe's Rust comparison includes an additional NUL check, so the table compares only the two Vela paths. Short ranges below 19 bytes retain the scalar path.

| Input | Scalar ms | NEON ms | Scalar / NEON |
| --- | ---: | ---: | ---: |
| ascii | 20.879 | 0.158 | 131.8× |
| portuguese | 31.873 | 0.908 | 35.1× |
| cjk | 45.796 | 0.905 | 50.6× |
| emoji | 47.831 | 0.909 | 52.6× |
| mostly_ascii | 21.113 | 0.400 | 52.8× |

## Replay the strict kernel and upstream reports

Run these commands from the repository root.

```sh
dir=bench/results/v0.9-mac-standalone
python3 -B bench/replay_native.py "$dir"/kernels-*.json
python3 -B bench/replay_native.py "$dir"/upstream-*.json
```

The application runner's `verify_report` checks the CPU statistics and the explicit skip list. The Particles runner's `summarize` checks the order, per-sample checksum, CPU and wall times, instruction counts and verdicts.
