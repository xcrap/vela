# Comparing Vela on the Blood homepage workloads

The [interactive results](https://xcrap.github.io/vela/benchmarks/) cover all 21 rows on [Blood’s benchmark page](https://github.com/anomalyco/blood/blob/c0fea6666a464cf9c1092e75efa5cd1d2ed9a2d3/site/app/ex_bench_gpu.blood#L130-L159). We run Vela, Blood, Rust and the specialist tools on the same host. Tool versions, search inputs and measurement boundaries can differ from Blood’s published numbers. Use the results within each row. The [nine native suites](../results/v0.9-linux-churn/arrays/README.md) include a separate strict CPU comparison.

The [latest public samples](../results/v0.9-linux-churn/arrays/public/README.md) use `8d93a88`. See [Latest](https://xcrap.github.io/vela/benchmarks/#speed) for the 12-pair tests against `da2a67f`. The other build tabs preserve the earlier comparisons.

## Scope

| Category | Comparisons | What the workers do | Inputs, checks and reproduction |
| --- | ---: | --- | --- |
| Grep | 3 | Match a pattern in a 50 MB log, search the compiler and count matches across a folder. Include ripgrep and, for the log, GNU grep. | [Commands](../results/v0.9-linux-churn/search/README.md) |
| Tools | 4 | Run one JSON array filter against jq and jaq, and sum one TSV column against gawk and mawk. Both specialist pairings for each task share the same language samples. | [Commands](../results/v0.9-linux-churn/search/README.md) |
| JSON | 3 | Traverse the complete GSoC 2018, Canada and CITM catalog streams. Compare decoded keys, strings and number bits with an independent reader. Include simdjson On Demand with reuse. | [Streams](../results/v0.9-linux-churn/streams/README.md) |
| Zlib | 4 | Encode Silesia at levels 1, 6 and 9 and decode shared streams. Compare output sizes and verify round trips. | [Media](../results/v0.9-linux-churn/media/README.md) |
| Floats | 2 | Convert 111,126 coordinates and 500,000 long decimals, including a fast_float run. | [Numbers](../results/v0.9-linux-churn/media/README.md) |
| Images | 2 | Decode a 4K JPEG and a lossless WebP, verifying every output byte. | [Media](../results/v0.9-linux-churn/media/README.md) |
| Size | 3 | Build a six-workload WebAssembly module for speed, for size and with wasm-opt. Record raw and compressed bytes after checking all outputs. | [Wasm](../results/v0.9-linux-churn/size/README.md) |

Vela and Rust use native adapters for libdeflate, libjpeg-turbo and libwebp. Those rows measure complete programs using these libraries. The Wasm module combines Vela scalar code with a Rust provider. The sizes include both. All other timing rows use separate implementations. Host load, startup and file handling can influence elapsed times. Run only one timing harness at a time.

See [matched Vela builds](../results/v0.9-linux-churn/README.md#matched-vela-builds) for the before-and-after measurements. The [build dashboard](https://xcrap.github.io/vela/benchmarks/#builds) compares the eight parsing and search tasks plus fifteen native workloads covering bitset intersection, integer conversion, small function calls, allocation, N-body, JSON, text and variable-length integers. It checks input, build and answer data against both archives when regenerated. Choose **Check the repeat** to compare the first and second runs on one chart. Each run has eight pairs on the decimal inputs and JSON filter, and twelve on the JSON streams and runtime workloads. Each strip preserves sample order. The [packet comparison](https://xcrap.github.io/vela/benchmarks/#packet-reuse) varies the number of calls and the work between batches. The [array comparison](https://xcrap.github.io/vela/benchmarks/#array-reuse) tracks elapsed time, process CPU time and minor faults across 96 pairs on one CPU. Its measurements are separate from the strict kernel results. In the runtime section, compare [whole-process CPU time](https://xcrap.github.io/vela/benchmarks/#process-cpu) and [minor page faults](https://xcrap.github.io/vela/benchmarks/#page-faults). Both include startup, input preparation, all five passes and shutdown. Hover over a mark for the elapsed times of both builds.

## Check the five command-line tasks

The default run checks a small corpus offline with Vela and Rust. Supply Blood’s tools for three-way checks and add `--rivals` when the specialist commands are on your path. The log worker needs the pinned HTTP package for local file reads.

Run from the [Vela workspace root](../../README.md) with Python 3, Vela's build dependencies and Rust.

```sh
python3 -B bench/homepage/test_run.py
python3 -B bench/homepage/test_paired.py
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/test_filter.py
python3 -B bench/homepage/test_search.py
python3 -B bench/homepage/test_regex.py
python3 -B bench/homepage/run.py
python3 -B bench/homepage/run.py filter column
```

The small fixtures cover reordered JSON keys, escaped strings, nested names, values on the filter boundary, empty files, unterminated final lines and repeated matches on one line. The third TSV column includes zero and 4,294,967,295. For the larger inputs use `--scale full`.

## Build the pinned tools

Use Blood 0.0.24 with its linker on your path. The setup script accepts the [pinned source archive](https://github.com/anomalyco/blood/tree/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a), checks its SHA-256 and requires a fresh destination directory. Download the archive once. The harness never fetches code.

```sh
mkdir -p .build
pin=41b020de0f8213cccfbd1d538d937ca0eb4b9c1a
curl --fail --location "https://codeload.github.com/anomalyco/blood/tar.gz/$pin" -o .build/blood.tar.gz
sh bench/homepage/build_blood.sh .build/blood.tar.gz .build/homepage-blood
export BLOOD_HOMEPAGE_BIN="$PWD/.build/homepage-blood/bin"
python3 -B bench/homepage/run.py --scale full --json .build/homepage-check.json
```

The [build script](build_blood.sh) creates an isolated workspace for the unmodified `bjq`, `bawk2`, `bgrep`, `regex` and `walk` packages. It creates a local Git boundary so the Blood store can sit beside the sources. It uses `BLOOD_CPU=native blood build NAME.main --release --opt 3`. The binaries, compiler tree and private compiler cache stay in the destination directory.

Pass `--blood-bin DIR` to override the environment variable. If neither is supplied, correctness checks mark Blood as blocked. A missing executable in a supplied directory, a failed build or a different answer makes the run fail. The default work directory is `.build/homepage-run`. The runner replaces its marked fixture directory on the next run. Use `--out DIR` for a separate workspace and fresh paths for reports.

## What runs

| Task | Vela and Rust arguments | Blood tool and options | Small input | Full input |
| --- | --- | --- | --- | --- |
| Filter | `filter data/array.json 500` | `bjq -r '.[] \| select(.status >= 500) \| .id'` | 3,000 objects | 100,000 events |
| Column | `sum data/rows.tsv` | `bawk2 -F '\t' '{s+=$3} END{printf "%.0f\n", s}'` | 5,000 rows | 500,000 rows |
| Source | `words data/source 'pub fn'` | `bgrep -j1 -n 'pub fn'` | 42 files | 2,315 generated files or a supplied directory |
| Folder | `count data/tree NEEDLE_A` | `bgrep -j1 -c NEEDLE_A` | 62 files | 10,000 files |
| Regex | `regex.vel FILE PATTERN` or `cli.rs regex FILE PATTERN` | `bgrep -j1 PATTERN` | Generated log | 500,000 records |

The [full generator](full.py) follows Blood's [CLI corpus generator](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/apps/bdev/bench/cli/corpus.blood), covered by the [MIT license](../upstream/LICENSE), copyright 2026 Anomaly. It checks the generated JSON and TSV hashes before running the programs. The folder has 100 files per directory and a match in every 37th file.

The source fixture is synthetic by default. To use the actual Blood 0.0.24 compiler, add `--source-dir .build/homepage-blood/compiler`. The runner copies this UTF-8 tree into the work directory before checking any command. The source directory must be free of symbolic links. Record which source tree was used when sharing results. The historical homepage chart used an earlier compiler tree. Both search tasks here use a single worker, including the folder count.

The [Vela program](cli.vel) passes the original array to the [portable JSON scanner](../../packages/vela-json/src/portable.vel). This avoids two copies of the input that were needed to wrap it in an object. The scanner validates every value, including ignored fields, and reads both unsigned counters in each row. When keys and separators repeat, it checks their bytes in groups of up to eight. Changed layouts and short tails use the ordinary parser. The filter prints matching IDs in batches of up to 128 lines after validating the whole document.

The column scan combines `scan.lineLengths` and `scan.find`. Source search uses `scan.find` to locate literal matches. It counts line breaks in 64 KiB windows of skipped bytes and buffers up to 128 lines of output. It needs no per-file line index. The count task reads binary files and skips to the end of each matching line. The [Rust program](cli.rs) uses a task-specific JSON scanner, a column scan, first-byte search, recursive traversal and buffered output. It builds with `rustc --edition=2021 -C panic=abort -C opt-level=3 -C target-cpu=native`. These programs cover the specified fixture formats. Blood's tools also parse a general query, program or pattern.

Python computes all five expected outputs from the input files. Filter and column outputs must match exactly. Searches can traverse files in different orders, so the checker sorts lines and removes a leading `./`. It also removes zero-count folder entries. A line containing the needle twice counts once. Reports include executable and fixture hashes, counts and toolchain details.

## Descriptive wall times

Run serially on an idle host with all three implementations. The command below uses the real pinned compiler tree.

```sh
python3 -B bench/homepage/run.py --scale full \
    --blood-bin .build/homepage-blood/bin --source-dir .build/homepage-blood/compiler \
    --repeat 12 --wall .build/homepage-wall.json
```

The runner checks every requested task before starting a clock. It cycles through all six command orders, checking exit status and output again after every sample. `--repeat` and `--rounds` name the same option. The default 12 rounds run each permutation twice. Each implementation runs four times in each position. Use a multiple of six for a complete cycle with three workers. With four or more workers the runner rotates a balanced order and includes reversed orders for odd counts. The [published run](../results/v0.9-linux-churn/search/README.md) uses five workers and 20 trials.

The report includes the commands, execution order, raw seconds and median for every implementation. Samples include process startup, file access and capturing stdout. Fixture generation, compilation and comparing answers happen outside each sample. These elapsed-time results describe whole applications and stay separate from the [strict CPU comparisons](../README.md).

## Previous four-task CLI results on Linux

This [descriptive run](../results/v0.9-linux-ten-rounds/homepage/wall.json) is separate from the [nine Linux suites](../results/v0.9-linux-ten-rounds/README.md). We ran [Vela 0.9.0-dev at `a8df511`](https://github.com/xcrap/vela/commit/a8df511c9208735f63136f4981cf252a2d6514f1), Blood 0.0.24 and Rust 1.101.0 on a shared Linux x86-64 VM with an AMD EPYC 9V74 processor. The source search used the 2,315 files in the [Blood compiler at `41b020de0`](https://github.com/anomalyco/blood/tree/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/compiler).

Each cell gives the median wall time in milliseconds over 12 serial trials per implementation. All 144 timed commands matched the independent Python answers.

| Full input | Vela (ms) | Blood (ms) | Rust (ms) |
| --- | ---: | ---: | ---: |
| Filter 100,000 JSON events | 163.74 | 42.36 | 42.64 |
| Sum 500,000 TSV rows | 42.72 | 43.95 | 43.37 |
| Search the compiler sources | 673.93 | 69.08 | 225.58 |
| Count matches across 10,000 files | 144.32 | 89.72 | 111.17 |

Vela had the lowest median for the TSV sum. Its lead was small compared with the variation between trials. Blood had the lowest median for the other three tasks. These whole-command measurements include startup and file access, so they cannot isolate parser speed.
