# Standalone Vela on Apple Silicon

Use these runners to compare programs built by the standalone Vela compiler with Rust and Blood on native Apple Silicon. Keep results from the legacy Rust-hosted harness separate. The [application notes](apps.md) and [Particles analysis](particles.md) describe revision `1ca50e7`. The current adapter uses the hosted assembly runtime and the two-register return convention.

| Runner | Workload | Gate |
| --- | --- | --- |
| [kernels.py](kernels.py) | the 13 kernels of [run.py](../run.py) | strict, 26 comparisons |
| [upstream_rows.py](upstream_rows.py) | the three CPU rows of [upstream/run.py](../upstream/run.py) | strict, 6 comparisons |
| [apps.py](apps.py) | the six apps of [apps/bench.py](../../apps/bench.py) | strict, 12 comparisons |
| [particles.py](particles.py) | one row of the [41-row suite](../upstream/full/README.md) | none, an extra comparison |

The workloads, inputs, oracles, schedules, statistics and thresholds are imported from the existing runners. Only the Vela build is different. [apps.md](apps.md) and [particles.md](particles.md) explain where the instructions go and propose general optimizations.

## Before you start

The benchmark runners need a native Apple Silicon Mac with Xcode, Python 3.9 or later, Rust with Cargo, [Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24), LLD and the pinned submodules. Fill the locked Cargo cache once, as the [benchmark guide](../README.md) describes. Unset `VELA_DRIVER` or set it to `self-hosted`. The runners refuse other values, `VELA_STAGE`, `VELA_LINKER` and Rosetta.

## Check the answers

Nothing here is timed. The suites are independent and can run side by side.

```sh
export VELA_DRIVER=self-hosted
./vela bootstrap-core
./vela test
python3 -B tools/darwin/bench_object_test.py
python3 -B tools/darwin/utf8_test.py
python3 -B bench/darwin/kernels_test.py
python3 -B bench/darwin/upstream_test.py
python3 -B bench/darwin/particles_test.py
python3 -B bench/darwin/apps_test.py
python3 -B bench/darwin/kernels.py --check
python3 -B bench/darwin/upstream_rows.py --check
python3 -B bench/darwin/particles.py
python3 -B bench/darwin/apps.py --check
```

The adapter tests need `rustc` and `blood` on `PATH`. Without them, two tests are skipped. `kernels.py --probe` runs every kernel in its own process and lists each wrong answer or crash.

Balance and Expenses use the system SQLite library through the [standalone adapter](../../tools/darwin/sqlite.s). Run `python3 -B bench/darwin/apps_test.py Native.test_sqlite_fixtures` to check both Vela apps without building the other languages. See the [app guide](apps.md) for the full input list.

## Measure

Plug the Mac in, stop other work and run one command at a time. Use a fresh path for each report. Repeat a run before you trust it.

```sh
export VELA_DRIVER=self-hosted
mkdir -p .build
python3 -B bench/darwin/kernels.py --strict --json .build/mac-kernels.json
python3 -B bench/darwin/upstream_rows.py --strict --json .build/mac-upstream.json
python3 -B bench/darwin/apps.py --strict --json .build/mac-apps.json
python3 -B bench/darwin/particles.py --time --json .build/mac-particles.json
python3 -B tools/darwin/utf8_bench.py > .build/mac-utf8.json
```

`--strict` exits 2 when a comparison is lost or inconclusive and still writes the report. Exit 1 means that a build or an answer was wrong. A strict verdict uses median CPU time only. Elapsed times are descriptive.

Timed Particles runs require positive instruction counts by default. Some virtualized Macs report zero for every counter. On those CI hosts, run `python3 -B bench/darwin/particles.py --time --allow-missing-instructions`. When every count for all three languages is zero, the report marks retired instructions as unavailable. JSON keeps the raw zeros, sets `instructions_available` to `false` and sets the `instructions` summary to `null`. Mixed zero and positive counts, negative counts and nonpositive CPU or elapsed times still fail.

## How C calls standalone Vela

[bench_object.py](../../tools/darwin/bench_object.py) turns a Vela library into a Mach-O object:

```sh
python3 -B tools/darwin/bench_object.py bench/kernels.vel /tmp/vela.o vela_fib:uu
```

It takes the listing from `hosted.sh asm`, adds the runtime of an ordinary standalone program and writes one wrapper per export. `NAME:uu` takes `u64` words. `NAME:w` takes a borrowed `u64[]` as a pointer and a length. The caller owns the array and keeps its length in the word before the first element. The wrapper traps when the two lengths differ.

Each wrapper saves the registers that belong to its C caller, never touches `x18` and shows the collector only the frames of the current call. The arena lives as long as the process, as in the Linux bridge. Only the exports are visible to the linker, so several objects can share one executable. Call it from one thread and do not re-enter it.

Rust tools are shadowed during the Vela build, and an attempt to run one fails it. Each object has a JSON record with hashes of the source, listing, runtime, compiler tools and object. The reports include it.

## Vector UTF-8 validation

[utf8.s](../../tools/darwin/utf8.s) validates ranges of 19 bytes or more for `readFile`, `scan.asText`, `scan.utf8` and `arg` in programs built on macOS. It gives the same answers as the scalar loops, which still handle shorter ranges. In `scan.utf8`, up to three overlapping loads check a shorter range for ASCII, and other text goes through the same vector code. The [Vela runtime builder](../../tools/darwin/assembly.vel) adds it and stops the build if the shared runtime code it replaces has changed. The bootstrap tools do not use it. A source package without `utf8.s` keeps the scalar loops.

## Known gaps

- [replay_native.py](../replay_native.py) accepts standalone Apple Silicon kernel and three-row reports. Use `apps.verify_report` for Mac app reports, including older runs with skipped cases.
- The complete 41-row suite, HTTP and TCP comparisons need native imports, which the Darwin adapter does not have.
- Standalone `readFile` and `readBlob` stop at 1 GiB. Blood and Rust have no such limit.
