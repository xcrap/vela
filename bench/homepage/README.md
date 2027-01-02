# Comparing Vela on the Blood homepage workloads

The [interactive results](https://xcrap.github.io/vela/benchmarks/) cover all 21 rows on [Blood’s benchmark page](https://github.com/anomalyco/blood/blob/c0fea6666a464cf9c1092e75efa5cd1d2ed9a2d3/site/app/ex_bench_gpu.blood#L130-L159). We run Vela, Blood, Rust and the specialist tools on the same host. Tool versions, search inputs and measurement boundaries can differ from Blood’s published numbers. Use the results within each row. The [nine native suites](../results/v0.9-linux-decimals/README.md) include a separate strict CPU comparison.

The [full JSON stream table](https://xcrap.github.io/vela/benchmarks/#streams) includes the three chart inputs, four generated numeric files and fourteen additional documents. Each reader reports the same 13 totals. Compare milliseconds per pass or select a rival to see ratios. The [stream guide](streams/README.md) includes the reproduction commands.

The [JSON writing table](https://xcrap.github.io/vela/benchmarks/#writing) compares the full output of all ten [transform tasks](json/README.md). Select Blood or Rust to express every CPU cost as a multiple of that reader’s median.

The [latest public samples](../results/v0.9-linux-decimals/public/README.md) use `65b66a0` for the public, stream and writing comparisons. The [native comparison table](https://xcrap.github.io/vela/benchmarks/#builds) shows elapsed medians against Blood and Rust on 41 workloads. By default the gap uses the faster rival’s median. **Behind Blood** and **Behind Rust** recalculate the gap and rank the rows by time lost to the selected rival, using unrounded medians. Totals count all 41 rows. Ties count toward neither side. The **Trailed twice** filter shows where Vela took longer than each rival in both runs. The **Led twice** filter includes only workloads where Vela had a strictly lower median than both rivals in the full run and again in the [one-CPU repeat](https://xcrap.github.io/vela/benchmarks/#repeat).

See the [ten JSON writing comparisons](../results/v0.9-linux-decimals/public/README.md#json-output) for CPU time per input byte and [the runner](json/README.md) for reproduction steps. These cases are separate from the stream readers.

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

Run `python3 -B tools/home_comparisons.py --check` to validate the seven charts and the 41-row table. The [repeat](../results/v0.9-linux-decimals/repeat.json) checks 25 workloads with all three binaries on one logical CPU. The earlier [runtime measurements](../results/v0.9-linux-churn/runtime/README.md) remain available for diagnostics.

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

The [Vela program](cli.vel) reads the array with [`json.streamRows`](../../packages/vela-json/README.md#read-an-array-of-records-in-batches) in batches of up to 4,096 rows. Its memory beyond the document grows with the matches. The scanner validates every value, including ignored fields, and reads both unsigned counters in each row. When keys and separators repeat, it checks their bytes in groups of up to eight. Changed layouts and short tails use the ordinary parser. The filter keeps the matching IDs until the whole document is valid and then prints them in batches of up to 128 lines.

The [log search](regex.vel) reads 256 KiB at a time. It searches complete lines in the read buffer and copies a split line into a separate buffer that can hold the entire file. It checks the final line even when there is no trailing newline. It finds matches of the right-hand expression first. When the next character after its literal prefix has one or two possible bytes, it searches the extended prefixes independently and processes hits in line order. It checks the full alternative masks and requires a non-overlapping left match on the same line.

The column scan combines `scan.lineLengths` and `scan.find`. Source search uses `scan.find` to locate literal matches. It counts line breaks in 64 KiB windows of skipped bytes and buffers up to 128 lines of output. It needs no per-file line index. The count task reads binary files and skips to the end of each matching line. The [Rust program](cli.rs) uses a task-specific JSON scanner, a column scan, first-byte search, recursive traversal and buffered output. It builds with `rustc --edition=2021 -C panic=abort -C opt-level=3 -C target-cpu=native`. These programs cover the specified fixture formats. Blood's tools also parse a general query, program or pattern.

Python computes all five expected outputs from the input files. Filter and column outputs must match exactly. Searches can traverse files in different orders, so the checker sorts lines and removes a leading `./`. It also removes zero-count folder entries. A line containing the needle twice counts once. Reports include executable and fixture hashes, counts and toolchain details.

## Descriptive wall times

Run serially on an idle host with all three implementations. The command below uses the real pinned compiler tree.

```sh
python3 -B bench/homepage/run.py --scale full \
    --blood-bin .build/homepage-blood/bin --source-dir .build/homepage-blood/compiler \
    --rivals --rounds 20 --wall .build/homepage-wall.json
```

The runner checks every task before starting a clock. It verifies exit status and output again after every sample. With three workers the default 12 rounds cover all six orders twice. The [published run](../results/v0.9-linux-decimals/public/README.md) includes one or two specialist programs per task. The 20 rounds balance each program’s position and its immediate neighbors across all four or five workers.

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
