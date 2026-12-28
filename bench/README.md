# Benchmarking Vela

The [Vela 0.6 development results](results/v0.6/README.md) compare optimized Vela, Blood and Rust. C and PHP provide additional context. All timed comparisons use Apple Silicon macOS. [Linux ARM64](../docs/linux.md) has separate execution tests.

## Reproduce the comparisons

Run from the repository root with the machine idle. Use a new output directory for each run. Keep timing suites sequential.

```sh
./vela bench --check
python3 bench/upstream/run.py --check
python3 bench/suite.py .build/snapshot --repeat-apps --repeat-web --repeat-full
```

The first two commands check answers without timing. The [suite runner](suite.py) runs the tests, measures the native kernels and three Blood workloads twice, and replays all 24 kernel rounds in C and PHP. The flags above repeat the applications, run the notebook twice each with one and four workers, and run all 41 Blood workloads twice. Every run writes its own JSON report.

Install Python 3.9 or later, Xcode Command Line Tools, Rust with Cargo, Blood with its linker and 64-bit PHP CLI with GMP and OPcache tracing JIT. For the complete run, see the dependency lists for [CLI apps](../apps/README.md), [HTTP](../apps/vela-httpbench/README.md), the [notebook server](../packages/vela-web/native/README.md) and [full Blood suite](upstream/full/README.md). Populate the locked Cargo caches before running offline.

For two more complete passes, run the following commands in order. The auditor and [dashboard](../apps/vela-dashboard/README.md) keep the original pair and report the intersection across all four. Extra passes must use the same source, assembly and toolchains.

```sh
python3 bench/upstream/full/run.py --json .build/snapshot/full-3.json
python3 bench/upstream/full/run.py --json .build/snapshot/full-4.json
python3 bench/audit.py .build/snapshot
```

The optional [worker comparison](jobs/README.md) measures 128 tasks using a fresh process for each job or a pool of four reusable processes. It runs separately and reports Vela elapsed time only.

## Compare two Vela builds

```sh
python3 bench/versions.py /path/to/previous-checkout --json .build/versions.json
```

The [version runner](versions.py) builds each checkout’s own ten programs and uses the current fixtures and answer checks for both builds. To use a matching prebuilt compiler for the previous checkout, add `--previous-driver /path/to/compiler`. For each app it runs one warm-up per version and 40 measured pairs. The order is shuffled with seed 106, with each version first an equal number of times. Each process starts fresh. Every expense import uses a new database and the runner checks its contents.

The [paired results](results/v0.6/README.md#paired-vela-builds) report CPU medians, faster pairs and whether the binaries were identical. To check for a change, use the same 3% margin and two-sided sign test with a threshold of 0.05 divided by ten apps. This comparison is separate from the repeated competition with Blood and Rust.

## What each suite measures

| Suite | Inputs and checks | Primary metric |
| --- | --- | --- |
| [13 kernels](run.py) | 63 length and seed pairs per kernel, 819 cases per language, plus every timed answer checked against [independent C code](driver.c) | Thread CPU per call, 24 balanced rounds |
| [Three Blood workloads](upstream/README.md) | Vector sum, unsigned decimal formatting and indexed writes, including full-size checksums | Thread CPU per call, 24 rounds |
| [Six command-line apps](../apps/README.md) | Text statistics, ledger, JSON manifest, SQLite balance, synthetic token export and expense import | Child process CPU including startup and exit, 30 rounds |
| [HTTP GET and PATCH](../apps/vela-httpbench/README.md), [binary TCP](../apps/vela-netbench/README.md) and [four concurrent downloads](../apps/vela-fanout/README.md) | Local fixtures, checked output and error cases | Client process CPU across all threads, 30 rounds |
| [Persistent notebook](../packages/vela-web/bench/README.md) | A SQLite notes route on a shared transport, 64 checked requests per round | Total server CPU per request, 24 rounds |
| [All 41 Blood workloads](upstream/full/README.md) | Original Blood workloads and checked Vela and Rust ports, all six invocation orders | Median elapsed time across six process medians, five samples each |

The HTTP GET clients share a native transport for Vela, Blood, Rust and C. The notebook uses Vela’s MVC router and dedicated endpoint handlers for Blood and Rust. Neither comparison ranks entire HTTP stacks or Web frameworks. The [structured PATCH comparison](../apps/vela-httpbench/README.md#structured-patch-comparison) measures JSON header and body handling as a separate workload.

## Read the results

A strict CPU win requires at least 3% lower median CPU time and a two-sided paired sign test in the same direction. Each runner corrects its significance threshold for multiple comparisons. A loss uses the reverse rule. The sign test excludes exact ties. Other results are inconclusive. A repeat win must meet the criterion in both runs.

The complete 41-workload table reports elapsed-time leads separately. Startup, compilation and input preparation are excluded from those timings. Some ports use native libraries. The [port notes](upstream/full/README.md#what-the-ports-measure) describe those dependencies and algorithm choices. C and PHP results do not affect the strict comparisons against Blood and Rust.

```sh
./vela verify --json .build/candidate.json
```

This command runs tests and applies the strict gate to the 26 kernel comparisons. A successful strict run exits 0. A performance miss writes a report and exits 2. A build or correctness failure stops the run. The serial suite continues after a performance miss and returns 2 if any strict gate missed its target.

## Work the compiler can remove

[Vela](kernels.vel), [Blood](blood/main.blood) and [Rust](kernels.rs) receive identical inputs through one native driver. The compiler can reduce the work while preserving observable output. Inspect Vela’s [optimizer](../packages/vela/src/opt.rs) and generated code with `./vela asm bench/kernels.vel`.

- The Fibonacci and linear recurrences can combine 64 wrapping updates into a block. Remaining steps run individually.
- The module workload repeats every 32,768 amounts. Vela can evaluate a complete period once, multiply its sum by the number of periods and handle the tail. This workload measures a periodic sum.
- The indexed-write workload overwrites every earlier slot. Vela can execute only the last 4,096 of four million writes. This measures dead store elimination. A benchmark with four million individually observable writes would perform different work.
- The [C and PHP replay](extra.py) uses the recorded inputs and reference answers. C measures thread CPU and PHP measures process CPU. Compare their values within the replay, separately from the native gate.

## Replay a complete comparison

```sh
python3 bench/audit.py bench/results/v0.6
python3 bench/test_audit.py
```

The [auditor](audit.py) recalculates strict CPU verdicts from the paired samples, including the margin and corrected sign test. It checks the full workload list against the pinned checksum file and recomputes each elapsed-time median from the six language orders. If present, it checks the worker pool and paired Vela reports against their randomized orders and raw times. A changed verdict means the two CPU runs disagreed. An audit can pass when Vela loses. Success means these recorded calculations agree with the samples. The audit does not authenticate the machine or independently execute the workloads.
