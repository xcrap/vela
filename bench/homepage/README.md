# Blood homepage command-line tasks

This harness checks four file-processing tasks with independent Python answers. It runs Vela and Rust programs written for these tasks. Supply Blood's own command-line tools to check all three implementations. The default run is offline and records no timings.

Run from the [Vela workspace root](../../README.md) with Python 3, Vela's build dependencies and Rust.

```sh
python3 -B bench/homepage/test_run.py
python3 -B bench/homepage/test_search.py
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

The [full generator](full.py) follows Blood's [CLI corpus generator](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/apps/bdev/bench/cli/corpus.blood), covered by the [MIT license](../upstream/LICENSE), copyright 2026 Anomaly. It checks the generated JSON and TSV hashes before running the programs. The folder has 100 files per directory and a match in every 37th file.

The source fixture is synthetic by default. To use the actual Blood 0.0.24 compiler, add `--source-dir .build/homepage-blood/compiler`. The runner copies this UTF-8 tree into the work directory before checking any command. The source directory must be free of symbolic links. Record which source tree was used when sharing results. The historical homepage chart used an earlier compiler tree. Both search tasks here use a single worker, including the folder count.

The [Vela program](cli.vel) wraps the input array in an object for `json.numericRows`, then filters the two numeric columns. The column scan combines `scan.lineLengths` and `scan.find`. Source search uses `scan.find` to locate literal matches. It counts line breaks only in gaps between matching lines and decodes each matching line once from a checked byte view. It needs no per-file line index. The count task reads binary files and skips to the end of each matching line. The [Rust program](cli.rs) uses a task-specific JSON scanner, a column scan, first-byte search, recursive traversal and buffered output. It builds with `rustc --edition=2021 -C panic=abort -C opt-level=3 -C target-cpu=native`. These programs cover the specified fixture formats. Blood's tools also parse a general query, program or pattern.

Python computes all four expected outputs from the input files. Filter and column outputs must match exactly. Searches can traverse files in different orders, so the checker sorts lines and removes a leading `./`. It also removes zero-count folder entries. A line containing the needle twice counts once. Reports include executable and fixture hashes, counts and toolchain details.

## Descriptive wall times

Run serially on an idle host with all three implementations. The command below uses the real pinned compiler tree.

```sh
python3 -B bench/homepage/run.py --scale full \
    --blood-bin .build/homepage-blood/bin --source-dir .build/homepage-blood/compiler \
    --repeat 12 --wall .build/homepage-wall.json
```

The runner checks every requested task before starting a clock. It cycles through all six command orders, checking exit status and output again after every sample. `--repeat` and `--rounds` name the same option. The default 12 rounds run each permutation twice. Each implementation runs four times in each position. Use a multiple of six for a complete cycle.

The report includes the commands, execution order, raw seconds and median for every implementation. Samples include process startup, file access and capturing stdout. Fixture generation, compilation and comparing answers happen outside each sample. These elapsed-time results describe whole applications and stay separate from the [strict CPU comparisons](../README.md).

## Full CLI results on Linux

This [descriptive run](../results/v0.9-linux-ten-rounds/homepage/wall.json) is separate from the [nine Linux suites](../results/v0.9-linux-ten-rounds/README.md). We ran [Vela 0.9.0-dev at `a8df511`](https://github.com/xcrap/vela/commit/a8df511c9208735f63136f4981cf252a2d6514f1), Blood 0.0.24 and Rust 1.101.0 on a shared Linux x86-64 VM with an AMD EPYC 9V74 processor. The source search used the 2,315 files in the [Blood compiler at `41b020de0`](https://github.com/anomalyco/blood/tree/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/compiler).

Each cell gives the median wall time in milliseconds over 12 serial trials per implementation. All 144 timed commands matched the independent Python answers.

| Full input | Vela (ms) | Blood (ms) | Rust (ms) |
| --- | ---: | ---: | ---: |
| Filter 100,000 JSON events | 163.74 | 42.36 | 42.64 |
| Sum 500,000 TSV rows | 42.72 | 43.95 | 43.37 |
| Search the compiler sources | 673.93 | 69.08 | 225.58 |
| Count matches across 10,000 files | 144.32 | 89.72 | 111.17 |

Vela had the lowest median for the TSV sum. Its lead was small compared with the variation between trials. Blood had the lowest median for the other three tasks. These whole-command measurements include startup and file access, so they cannot isolate parser speed.

## Scope

The [Blood homepage](https://github.com/anomalyco/blood/blob/c0fea6666a464cf9c1092e75efa5cd1d2ed9a2d3/site/app/ex_bench_gpu.blood) shows 21 rows across seven categories. This runner covers four tasks from two of them. Its comparison programs and files differ from some of the ones on the homepage. Timings from this runner cannot reproduce the homepage ratios.

| Category | Coverage here | Missing comparison |
| --- | --- | --- |
| Grep | Source search and folder counts with one worker | Regular expressions over a 50 MB log and matched runs against ripgrep |
| Tools | JSON filtering and a TSV column sum | Runs against jq, jaq, gawk and mawk |
| JSON | The [separate parser benchmark](../upstream/full/vela/documents.vel) builds an event tape for 20,000 generated objects | Streaming `gsoc-2018.json`, `canada.json` and `citm_catalog.json` against simdjson On Demand with parser reuse |
| Zlib | The upstream suite measures Zstandard decompression separately | Compression at levels 1, 6 and 9 and decompression against libdeflate |
| Floats | The upstream suite times parsing and formatting together | Coordinate and long-decimal parsing against fast_float |
| Images | No image tasks | 4K JPEG and lossless WebP decoding with matching pixel output |
| Size | No module size comparison | Gzipped WebAssembly with six workloads against Rust, including the wasm-opt variant |

The runner reports seven individual blocked tasks in its JSON. The table also covers homepage rows outside that list. See [Blood’s benchmark definitions](https://github.com/anomalyco/blood-benchmarks#scoreboard) and [WebAssembly size comparison](https://github.com/anomalyco/blood/blob/c0fea6666a464cf9c1092e75efa5cd1d2ed9a2d3/bench/wasm/README.md#size) for the corresponding measurements.
