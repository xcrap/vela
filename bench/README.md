# Benchmarking Vela

The [Vela 0.6 development results](results/v0.6-parser/README.md) compare optimized Vela, Blood and Rust on Apple Silicon macOS. C and PHP provide additional context. Keep [Linux](../docs/linux.md) results separate from the Mac archives.

The [UI benchmarks](ui/README.md) compare retained layout and single-line text across Vela UI, BloodUI, GPUI and Rune. The report also includes the independent framework suites.

The [GPU comparison](gpu/PROTOCOL.md) has its own runner, rules and [results](results/v0.9-mac-gpu-2/README.md). None of them count towards the strict CPU gate.

The [agent benchmark](agents/README.md) measures something else: how many model turns and tokens a coding agent needs in each language until a program is correct.

Linux x86-64 comparisons use the standalone Vela compiler by default. Use `VELA_DRIVER=reference` for the Vela reference stages. The historical Rust-hosted compiler and the Apple Silicon comparison harness use `VELA_DRIVER=legacy`. Keep reports from different compiler paths separate. A failed standalone build stops the comparison.

## Native Apple Silicon

Use the [Darwin benchmark runners](darwin/README.md) for standalone builds. The [first standalone Mac snapshot](results/v0.9-mac-standalone/README.md) covers two runs each of 13 kernels, three upstream CPU rows, Particles and four apps, plus an isolated scalar and NEON UTF-8 comparison. Two apps needed a SQLite adapter unavailable on that revision.

The JSON comparison against Blood, Rust and simdjson has three parts: [reading whole streams](results/v0.9-mac-json-streams/README.md), from 2 bytes to 119 MB, with [second runs of a newer Vela](results/v0.9-mac-json-short/README.md), [writing JSON](results/v0.9-mac-json-transforms/README.md) and [filtering records](results/v0.9-mac-json-filter/README.md). The [third runs](results/v0.9-mac-json-third/README.md) repeat most of all three with a newer Vela and compare its verdicts with the published ones. The [fourth runs](results/v0.9-mac-json-fourth/README.md) do the same with the latest Vela for the public files, the number files, short documents and the record filter. The [stream guide](homepage/streams/README.md) explains how to repeat them.

The [file, search and compression comparison](results/v0.9-mac-io/README.md) covers 191 cases against Rust, Blood, C libraries and command-line tools. The [guide](io/README.md) explains the programs and how to repeat it.

In GitHub Actions, select [Apple Silicon comparisons](https://github.com/xcrap/vela/actions/workflows/apple-comparisons.yml) and choose **Run workflow**. The [workflow](../.github/workflows/apple-comparisons.yml) runs on macOS. The `apple-reports` artifact contains standalone results for the kernels, upstream CPU workloads, apps, Particles and UTF-8. The Web reports use the legacy compiler with one and four workers. Keep those reports separate from the standalone runs and from Linux measurements.

## Native Linux x86-64

The [comparison board](https://xcrap.github.io/vela/benchmarks/) covers [all 21 rows across seven categories](homepage/README.md#scope) on Blood’s homepage. It includes the three simdjson streams, real source search, specialist command-line tools, codecs, decimals and three WebAssembly profiles. These are elapsed times and module sizes. Each comparison identifies its input and any shared native library.

To reproduce the published charts from the raw reports, run `python3 -B tools/home_comparisons.py --check` for the seven categories and `python3 -B tools/home_benchmarks.py --check` for the three homepage suites. Omit `--check` to regenerate the files.

The [latest standalone report](results/v0.9-linux-decimals/README.md) covers all nine native suites. Vela beat both Rust and Blood on 12 of 27 strict CPU workloads and had lower elapsed medians than both on 23 of 41 workloads. The strict gate failed. The [one-CPU repeat](results/v0.9-linux-decimals/README.md#repeat-on-one-logical-cpu) uses the same three binaries in all six orders twice.

Count a strict win only against both optimized rivals on the same workload. Report inconclusive results and losses alongside wins. Use elapsed medians to describe observed times. Comparisons between Vela revisions can diagnose regressions and never count as wins.

The [histogram update](results/v0.9-linux-lifetimes/counter/README.md) recorded 10 strict wins and 9 elapsed leads. The [array and packet experiments](results/v0.9-linux-lifetimes/README.md) compared the preceding builds.

The [locality report](results/v0.9-linux-locality/README.md) recorded 10 strict wins on 27 CPU workloads and 9 leads on 41 elapsed workloads. The [paired results](results/v0.9-linux-locality/README.md#matched-vela-builds) cover 23 workloads.

The [buffer reuse report](results/v0.9-linux-reuse/README.md) recorded 11 strict wins on 27 CPU workloads and 10 leads on 41 elapsed workloads. The [paired results](results/v0.9-linux-reuse/README.md#matched-vela-builds) cover 23 workloads.

The [vectorization report](results/v0.9-linux-bits/README.md) recorded 9 strict wins on 27 CPU workloads and 6 leads on 41 elapsed workloads. The [paired results](results/v0.9-linux-bits/README.md#matched-vela-builds) cover 23 workloads.

The [inlining report](results/v0.9-linux-inline/README.md) recorded 9 strict wins on 27 CPU workloads and 6 leads on 41 elapsed workloads. The [paired results](results/v0.9-linux-inline/README.md#matched-vela-builds) cover 22 workloads.

The [string and allocation report](results/v0.9-linux-strings/README.md) recorded 11 strict wins on 27 CPU workloads and 7 leads on 41 elapsed workloads. The [paired results](results/v0.9-linux-strings/README.md#matched-vela-builds) cover 16 workloads.

The [collection and decimal report](results/v0.9-linux-collect/README.md) recorded 8 strict wins on 27 CPU workloads and 6 leads on 41 elapsed workloads. The [paired results](results/v0.9-linux-collect/README.md#matched-vela-builds) cover 13 workloads.

The [vector and arena report](results/v0.9-linux-vectors/README.md) recorded 9 strict wins on 27 CPU workloads and 5 leads on 41 elapsed workloads. The [paired results](results/v0.9-linux-vectors/README.md#matched-vela-builds) cover 13 workloads.

The [earlier vector report](results/v0.9-linux-mixed/README.md) recorded 8 strict wins on 27 CPU workloads and 7 leads on 41 elapsed workloads. The [paired results](results/v0.9-linux-mixed/README.md#matched-vela-builds) cover 13 workloads.

The [earlier SIMD report](results/v0.9-linux-simd/README.md) recorded 10 wins against both rivals on the 27 CPU workloads and 4 leads on the 41 elapsed workloads. Its [paired measurements](results/v0.9-linux-simd/README.md#matched-vela-builds) cover 12 workloads.

The [earlier decimal report](results/v0.9-linux-decimal/README.md) recorded 9 wins against both rivals on the 27 CPU workloads and 4 leads on the 41 elapsed workloads.

The [earlier comparison](results/v0.9-linux-homepage/README.md) recorded 8 wins against both rivals on the 27 CPU workloads and 6 leads on the 41 elapsed workloads. The [paired runs](results/v0.9-linux-decimal/README.md#matched-vela-builds) put the two earlier executables on identical inputs to measure the changes in decimal parsing and JSON.

The [earlier standalone report](results/v0.9-linux-ten-rounds/README.md) covers ten rounds of work on checked loops, floating-point code and allocation. Vela beat both Rust and Blood on 10 of 27 strict CPU workloads. The strict performance gate failed. In a separate comparison, Vela recorded lower elapsed medians than both on 5 of 41 workloads. See the [preceding five rounds](results/v0.9-linux-compiler-scans/README.md) for the earlier paired measurements and strict kernel results.

The [arithmetic and vector report](results/v0.9-linux-native-arithmetic/README.md) covers checked array access, floating-point arithmetic and vector allocation. Vela beat both Rust and Blood on 8 of 27 strict CPU workloads. The strict performance gate failed. In a separate comparison, Vela recorded lower elapsed medians than both on 6 of 41 workloads. The [paired trials](results/v0.9-linux-native-arithmetic/paired/README.md) compare Vela builds on the same host.

The [scopes report](results/v0.9-linux-scopes/README.md) compares the self-hosted compiler before and after five rounds of optimization. Vela beat both rivals on 10 of 27 strict CPU workloads. On the separate 41-workload elapsed comparison, it had lower medians than both on 5. The strict gate failed. See the [paired tests](results/v0.9-linux-scopes/paired/README.md) for individual experiments.

The [previous five rounds](results/v0.9-linux-five-rounds/README.md) compares the self-hosted compiler before and after five rounds of optimization. Vela beat both rivals on 9 of 27 strict CPU workloads. On the separate 41-workload elapsed comparison, it had lower medians than both on 3. The strict gate failed. See the [paired tests](results/v0.9-linux-five-rounds/paired/README.md) for individual experiments.

The [allocator report](results/v0.9-linux-allocator/README.md) covers scalar pair returns, file reads, memory reuse and JSON parsing. Its [paired comparisons](results/v0.9-linux-allocator/paired/README.md) include page fault measurements for Packets.

The [Packets report](results/v0.9-linux-packets/README.md) covers direct stack transfers and byte sums on Linux x86-64. In a separate [four-build comparison](results/v0.9-linux-packets/paired/README.md), both changes together reduced median Packets CPU time by 4.5% compared with 127e551. The earlier unpinned result was inconclusive. Vela beat both rivals on 9 of 27 strict CPU workloads. On the separate 41-workload elapsed comparison, it had lower medians than both on 3. The strict gate failed. The report includes all samples and a comparison with the previous run.

The [native loop report](results/v0.9-linux-native-loops/README.md) covers floating-point loops, small arrays and conditional increments. A separate 120-pair comparison found a 37.3% CPU reduction for Smooth and 13.8% for Packets compared with ae10793. The Ledger result was inconclusive. Vela beat both rivals on 9 of 27 strict CPU workloads. On the separate 41-workload elapsed comparison, it had lower medians than both on 3. The strict gate failed. The report includes all samples and a comparison with the previous run.

The [checked indexing report](results/v0.9-linux-indexed/README.md) covers checked byte updates, indexed loops and byte-stream generation. Vela beat both rivals on 8 of 27 strict CPU workloads. On the separate 41-workload elapsed comparison, it had lower medians than both on 2. The strict gate failed. The report includes all samples and a comparison with the previous run.

The [periodic sum report](results/v0.9-linux-periods/README.md) covers periodic sums, signed arithmetic, short searches and dictionary lookups. It includes the fix for variable multipliers. Vela beat both rivals on 7 of 27 strict CPU workloads. On the separate 41-workload elapsed comparison, it had lower medians than both on 4. The strict gate failed. The report includes all samples and a comparison with the previous run.

The [scalar loop report](results/v0.9-linux-scalar/README.md) covers scalar loops, floating-point operations, memory allocation, dictionaries and JSON event parsing. Vela beat both rivals on 4 of 27 strict CPU workloads. On the separate 41-workload elapsed comparison, it had lower medians than both on 6. The strict gate failed. The report includes all samples and a comparison with the previous run.

The [dependency injection report](results/v0.9-linux-services/README.md) covers the 0.9 build with compile-time dependency injection, updated loop code, allocation, JSON and string comparisons. Vela beat both rivals on 4 of 27 strict CPU workloads. On the separate 41-workload elapsed comparison, it had lower medians than both on 3. The strict gate failed. The report includes all samples and a comparison with the previous run.

The [runtime report](results/v0.9-linux-runtime/README.md) covers allocation, loop optimization, runtime operations and exported libraries. Vela beat both rivals on 5 of 27 strict CPU workloads and had lower elapsed medians on 3 of 41 descriptive workloads, including Particles and UTF-8. The strict gate failed. The report includes the first measurements and both reruns after the library build fix.

The [row loop report](results/v0.9-linux-rows/README.md) compares register loops, UTF-8 validation, JSON row projection and allocation with the previous build. Vela beat both rivals on 4 of 27 strict CPU rows. It had lower elapsed medians than both on 3 of 41 descriptive rows. The strict gate failed.

The [bulk operations report](results/v0.9-linux-bulk/README.md) covers guarded sums, redundant stores, text, vectors and x86-64 code generation. Vela beat both rivals on 4 of 27 strict CPU rows and had lower elapsed medians than both on 3 of 41 descriptive rows. The strict gate failed. The report includes all nine sets of samples, the changes in work performed and a comparison with the previous run.

The [two-register report](results/v0.9-linux-pairs/README.md) compares two-register returns, integer maps and decimal formatting with the [earlier register allocation run](results/v0.9-linux-registers/README.md). Vela beat both rivals on 2 of 27 strict CPU workloads and had lower elapsed medians on 3 of 41 descriptive workloads. Both reports include all raw samples.

The [0.9 development results](results/v0.9-linux-self-hosted/README.md) measure the standalone compiler on Linux x86-64. The programs passed the output checks. Vela did not meet the strict performance gate against Blood and Rust. The report includes all 27 CPU comparisons and 41 descriptive elapsed medians.

The [0.8.0-rc.6 results](results/v0.8-linux-rc6/README.md) cover two native runs of all 13 kernels, six apps, three upstream CPU rows and 41 pinned workloads with the 45-module compiler. Each report includes raw samples and replay commands. Earlier reports cover [RC5](results/v0.8-linux-rc5/README.md), [RC4](results/v0.8-linux-rc4/README.md), [RC3](results/v0.8-linux-rc3/README.md), [RC2](results/v0.8-linux-rc2/README.md), [RC1](results/v0.8-linux-rc1/README.md), [39 modules](results/v0.8-linux-optimizer/README.md) and [38 modules](results/v0.8-linux-x86_64/README.md).

In GitHub Actions, select [Native Vela comparisons](https://github.com/xcrap/vela/actions/workflows/native-comparisons.yml) and choose **Run workflow**. The [workflow](../.github/workflows/native-comparisons.yml) runs the nine Linux x86-64 suites serially and uploads the JSON reports and replay summaries as `native-reports`. A compiler or output check failure stops the run. A strict performance miss appears in the job summary and the remaining suites continue. A successful job alone does not establish a performance win. Compare builds on the same host.

Use a GNU/Linux x86-64 host with the native Vela build dependencies, a C++20 compiler, pkg-config, OpenSSL and Zstandard development files, SQLite development files, Rust with Cargo, [Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24), Clang 16 or newer and LLD. Put the compilers and linker on `PATH`. Initialize the pinned submodules. Populate the locked Cargo cache once from the checkout root.

```sh
export VELA_DRIVER=self-hosted
for project in bench/upstream/full/rust apps/vela-manifest apps/vela-tokens apps/vela-expenses; do
    cargo fetch --locked --manifest-path "$project/Cargo.toml"
done
./vela bench --check
python3 -B apps/bench.py --three-way --check
python3 -B bench/upstream/run.py --native-only --check
python3 -B bench/upstream/full/run.py --check
```

The Linux harness packages the standalone linker’s native image as a C-callable object. The Vela compiler, optimizer, loader, manifest reader and linker are fingerprinted in each standalone report. Rust and Cargo build the Rust competitors and supply locked metadata for the shared native providers. The upstream vector driver installs and restores the Vela length prefix outside the timed interval. All languages read the same elements.

The 13 kernels use the independent C oracle. The six command-line apps run the same edge cases and full fixtures in Vela, Blood and Rust. Tokens uses synthetic exports only. The runner sets the SQLite link platform in **temporary** copies of the Balance and Expenses Blood package files. It checks the imported expense rows after each successful run. The [full suite](upstream/full/README.md) verifies all 41 original checksums.

Run each measurement serially with an idle host. Use a fresh path for each report. A strict CPU miss still writes its report and exits 2. A correctness or build failure stops the comparison.

```sh
export VELA_DRIVER=self-hosted
mkdir -p .build
./vela verify --json .build/linux-13.json
python3 -B apps/bench.py --three-way --strict --process-clock --json .build/linux-apps.json
python3 -B bench/upstream/full/run.py --json .build/linux-41.json
python3 -B bench/upstream/run.py --native-only --strict --json .build/linux-upstream.json
```

To compare network clients and the larger token export separately, use fresh paths and run the following commands in sequence. Check each exit status before interpreting the results.

```sh
export VELA_DRIVER=self-hosted
for suite in tcp fanout http structured; do
    python3 -B bench/loopback.py "$suite" --strict --json ".build/$suite.json"
done
python3 -B apps/bench.py --three-way --large-tokens --strict --json .build/tokens-large.json
```

TCP and four-stream fanout run the pinned application fixtures. HTTP GET and PATCH share the self-hosted Vela client transport. The comparison varies only the response counter. The separate Web server suite still targets macOS.

On Linux `--process-clock` measures every child with its POSIX process CPU clock. The parent waits for exit with `waitid(WNOWAIT)`, reads the final nanoseconds, then reaps the child with `wait4`. The report retains the original `wait4_cpu_ns` alongside the primary clock. This avoids zero accounting values for short processes on some hosts. A nonpositive primary clock still stops the entire run. Choose one clock for the whole run and compare repeated runs only with the same clock.

The 13 kernels use 24 rounds of thread CPU time. The apps use 30 rounds of child CPU time, including startup, cycling through all six orders five times. The three-language app run retains the five-language correction of 0.05 divided by 24. Both CPU comparisons retain the 3% margin. The 41-row elapsed results are descriptive. A single run cannot establish a repeat win.

Use `python3 -B bench/replay_native.py .build/linux-13.json` to check a report. The same command accepts the application, loopback, large token, four-worker upstream CPU and 41-row reports. Pass a second file from the same suite and build to check repeated leads or wins over both rivals. The [three upstream CPU rows](upstream/README.md) run all four compiled implementations without PHP when you pass `--native-only`.

## Apple Silicon verification

On a native Apple Silicon Mac with all benchmark dependencies available, [`./tools/verify-mac.sh`](../tools/verify-mac.sh) bootstraps the compiler, runs the complete [five-language suite](suite.py) with repeated full, application and notebook comparisons, and audits the results under `.build/`. This includes the macOS HTTP, TCP and fanout comparisons. A strict miss exits with status 2 after the audit.

Run `caffeinate -i ./tools/verify-mac.sh` to keep the Mac awake. The runner checks the main dependencies and exercises the cross-target crash test before bootstrap. Each run saves its output in a fresh `.build/verify-mac.*/` directory with `verify.log`, `summary.txt` and a `reports/` directory for the raw measurements. A stopped run or a failed audit does not count as a performance verdict.

Mac verification checks the HTTP client identity test first in `./vela verify` and runs it again with the full HTTP suite. If the default Python uses LibreSSL or lacks TLS 1.3, the HTTP tests look for an installed OpenSSL-backed Python in Homebrew or the standard Python framework. They prefer the Homebrew OpenSSL 3 command when the system command is LibreSSL. The test log includes the selected peer versions even on failure. No tools are installed.

For a Codex Cloud checkout at `/workspace/vela` with SSH enabled and the `agent` account, you can use the [Mac launcher](../tools/mac-cloud.sh) directly. First update with `./tools/update-main.sh`. With a signed-in Codex CLI on the Mac, run `./tools/mac-cloud.sh ENVIRONMENT_ID ED25519_PUBLIC_KEY_BASE64` once. Use the case-sensitive Cloud environment ID and only the base64 field of that computer’s verified public SSH host key. Keep private keys out of this command.

The launcher saves this pair locally in the ignored `.build/mac-cloud.target` and starts verification. On later runs, `./tools/mac-cloud.sh` updates a clean checkout and runs verification. Use `./tools/mac-cloud.sh --resend` to retry the latest saved summary without updating or measuring. The launcher checks the pinned host key using a temporary SSH config and leaves your SSH settings alone.

To send one reviewed ZIP of up to 64 MiB from a paired Mac, run `./tools/mac-cloud.sh --send-zip ~/Desktop/RESULTS.zip`. Only the specified archive is transferred. The command prints its size, waits up to 60 seconds and reports the verified path in the private Cloud checkout under `.build/mac-inbox/`. The receiver verifies SHA-256 before saving the file and leaves it compressed. This option skips repository updates and verification runs.

If the Mac CLI reports `unexpected argument '--environment-id'`, let the current run finish. The launcher checks the installed CLI and the Codex app bundle for the required option. For older clients, open the Cloud environment details in the Codex desktop app, choose **Set up SSH** and create the profile `vela-cloud` using the command supplied by the app. The launcher can use that profile with the same pinned host key. After the run, update with `./tools/update-main.sh` and use `./tools/mac-cloud.sh --resend` to deliver the saved result.

Alternatively, to deliver results to a private Cloud checkout at `/workspace/vela`, first set up a trusted Codex SSH profile on the Mac. Replace `vela-cloud` with that profile name. The profile must work without interactive prompts.

```sh
caffeinate -i ./tools/verify-mac.sh --cloud vela-cloud
```

With `--cloud`, SSH writes a start notice and replaces it at the end with the revision, exit status and a short audit or failure excerpt in `.build/mac-inbox/<run-name>.txt`. The complete log and raw reports stay on the Mac. The runner never reads the clipboard. If delivery fails, verification continues locally. Use `./tools/verify-mac.sh --cloud vela-cloud --resend` to send the most recent saved summary without rebuilding or measuring again. A dedicated OpenSSH config can be selected with `--ssh-config FILE`.

### Request a run from Cloud

After pairing, start `./tools/mac-cloud.sh --watch` on an awake Mac. This explicitly shares the latest saved verification summary on startup and checks for a request once per minute. Leave that terminal open. Ctrl-C stops the watcher. It keeps the Mac awake during a job and allows normal sleep while idle. There is no background installation.

From the matching Cloud checkout, run `python3 -B bench/mac_queue.py` to request the published `xcrap/vela` main commit. The latest pending request replaces any earlier pending request. A new request can repeat a commit. The Mac accepts only a commit identifier and a request ID, fetches main directly from GitHub into a temporary directory, checks the revision and initializes the pinned packages. It runs the Vela verification suite from that checkout and saves reports in the original Mac checkout’s ignored `.build/` directory. It never switches the developer’s branch or accepts a command from the queue. A dropped connection retries summary delivery without restarting the benchmarks.

## Current compiler measurements

The [archived dashboard](../site/benchmarks/archive.html) presents the [20-module snapshot](results/v0.6-bootstrap/README.md) and a separate [21-module follow-up](results/v0.6-trees/README.md). The follow-up covers the compiler, the strict CPU kernels and two runs of all 41 Blood workloads. Application and Web comparisons come from the earlier snapshot.

The following commands replay archived measurements and verify the website data without running timers. To regenerate the data after changing the selected snapshots, run the last command without `--check`. Preview the [dashboard](http://127.0.0.1:4173/benchmarks/archive.html) with `python3 tools/preview_site.py`.

```sh
python3 -B bench/results/v0.6-bootstrap/replay.py
python3 -B bench/results/v0.6-trees/replay.py
python3 -B tools/benchmark_dashboard.py --check
```

## Earlier compiler measurements

The [17-module report](results/v0.6-native/README.md) includes the previous stage 1 compiler, the current seed, checksums, two strict CPU passes, three controls with stock BLAKE3 and two final full-suite passes with the [paired NEON provider](upstream/full/blake3.md). Replay the stored results without running timers.

```sh
python3 -B bench/check_stage.py --compiler-update bench/results/v0.6-native
```

For a new paired comparison, build both drivers first. The example compares stage 2 against a previous stage 1. Use `--stage 1` for two stage 1 drivers. Set `PREVIOUS` to a separate trusted checkout. Both prebuilt drivers must generate identical bytes from the current input. The focused run builds both Vela workers and rotates all 24 orders against Rust and Blood. It verifies the pinned upstream inputs in both checkouts. Run each command separately on an idle Apple Silicon machine.

```sh
VELA_DRIVER=reference ./vela bootstrap
(cd "$PREVIOUS" && VELA_DRIVER=reference ./vela bootstrap)
python3 -B bench/compiler_stages.py --stage 2 --previous-stage "$PREVIOUS/.build/vela-bootstrap" --json .build/previous.json
VELA_STAGE=1 python3 -B bench/upstream/full/focus.py --previous "$PREVIOUS" arena_alloc_20k zstd_decompress blake3_16mb --json .build/focus.json
```

## Compiler and notebook measurements

The [stage 1 and worker report](results/v0.6-compiler/README.md) includes two complete 41-workload passes, paired Vela builds, strict CPU comparisons and independent compiler timings. Replay the samples with the first command. The second runs a fresh build and times the two prebuilt compilers, including process startup and output. Run it separately from other timing suites.

```sh
python3 -B bench/check_stage.py bench/results/v0.6-compiler
python3 -B bench/compiler_stages.py --json .build/compiler-stages.json
```

## Reproduce the comparisons

Run from the repository root with the machine idle. Use a new output directory for each run. Keep timing suites sequential.

```sh
./vela bench --check
python3 bench/upstream/run.py --check
python3 bench/suite.py .build/snapshot --repeat-apps --repeat-web --repeat-full
```

The first two commands check answers without timing. The [suite runner](suite.py) runs the tests, measures the native kernels and three Blood workloads twice, and replays all 24 kernel rounds in C and PHP. The flags above repeat the applications, run the notebook twice each with one and four workers, and run all 41 Blood workloads twice. Every run writes its own JSON report.

Install Python 3.9 or later, Xcode Command Line Tools, Rust with Cargo, Blood with its linker and 64-bit PHP CLI with GMP and OPcache tracing JIT. For the complete run, see the dependency lists for [CLI apps](../apps/README.md), [HTTP](https://github.com/xcrap/vela-httpbench/blob/main/README.md), the [notebook server](https://github.com/xcrap/vela-web/blob/main/native/README.md) and [full Blood suite](upstream/full/README.md). Populate the locked Cargo caches before running offline.

For two more complete passes, run the following commands in order. The auditor and [dashboard](https://github.com/xcrap/vela-dashboard/blob/main/README.md) keep the original pair and report the intersection across all four. Extra passes must use the same source, assembly and toolchains.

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

If both checkouts support HTML expense reports, add `--expense-html` for 40 additional pairs. The runner imports 2,503 receipts once and checks the database before and after the measurements. Every invocation must produce the same bytes as the previous build. This measures rendering separately from importing. It leaves the original ten workloads and their order unchanged.

For a longer diagnostic on selected apps, add `--recheck manifest fanout` and choose a separate file such as `.build/stability.json`. This runs 160 new pairs per named app, using seed 938. The [stability check](results/v0.6-performance/README.md#rechecking-apparent-slowdowns) verifies that these two apps used the same binaries as the 40-pair comparison. Always keep the ten-app results alongside the diagnostic.

The [paired notebook runner](web_versions.py) uses the same server and client counts, database fixture, warm-up, batch size and response checks as the [three-language comparison](https://github.com/xcrap/vela-web/blob/main/bench/README.md). Run `python3 bench/web_versions.py /path/to/previous-checkout --json .build/web-versions.json` on macOS with both checkouts available. It measures 40 pairs each with one and four workers. To repeat with 160 extra pairs per configuration and a different seed, add `--recheck` and change the output name to `web-recheck.json`. Keep both reports together so the audit can verify matching assembly and linked worker binaries. These diagnostics are separate from the strict three-language verdicts.

The [paired results](results/v0.6-parser/README.md#paired-vela-builds) report CPU medians, faster pairs and whether the binaries were identical. To check for a change, use the same 3% margin and two-sided sign test with a threshold of 0.05 divided by ten apps. This comparison is separate from the repeated competition with Blood and Rust.

The [parser and runtime update](results/v0.6-parser/README.md) includes 160 pairs for each of Expenses and single-stream TCP, plus a separate Manifest and fanout recheck, with the same executable hashes as the first 40 pairs. To reproduce it, pass `--recheck expenses tcp --json .build/snapshot/bulk-pairs.json` instead of `--expense-html` and its output path.

### Recheck close workloads

After all four complete passes, run `python3 bench/elapsed_recheck.py .build/snapshot`. This [supplemental run](elapsed_recheck.py) includes every row where Vela missed a lead in at least one pass. Each language runs 30 times, with five calls per process and five repeats of every launch order. The runner compares build metadata with the original reports and checks all answers. `bench/audit.py` reproduces the selection and medians. These observations leave the four-pass result unchanged.

### Isolate elapsed-time changes in a Vela port

The [port runner](port_versions.py) builds each checkout with its own compiler and adapters. Supply the two complete suite reports and the workload names in measurement order. It checks each build against its source and assembly hashes before timing. The latest update checked all four workloads where the previous build missed a lead in at least one of four passes, plus dictionary insertion and the wire codec.

```sh
python3 bench/port_versions.py /path/to/previous-checkout \
  bench/results/v0.6-throughput/full.json .build/snapshot/full.json \
  map_str_insert service_dispatch nbody blake3_16mb zstd_decompress wire_varint_codec \
  --json .build/snapshot/paired-ports.json
```

Each row uses 30 pairs with seed 606 and each build first 15 times. Each process checks the pinned checksum and reports the median of five calls. These diagnostics are separate from the complete three-language elapsed-time table and strict CPU tests.

### Larger token exports

The optional [30,000-row export](https://github.com/xcrap/vela-tokens/blob/main/BENCH.md) uses the same five programs, synthetic fields and pricing checks as the standard 1,009-row case. Run these commands separately from the other comparisons. Keep all three files together for replay. The standard ten-app score stays unchanged.

```sh
python3 apps/bench.py --large-tokens --strict --json .build/snapshot/large-tokens.json
python3 apps/bench.py --large-tokens --strict --json .build/snapshot/large-tokens-repeat.json
python3 bench/versions.py /path/to/previous-checkout --large-tokens --json .build/snapshot/large-versions.json
python3 bench/audit.py .build/snapshot
```

The two 30-round runs keep the six-app correction. The version runner uses seed 634 and 40 pairs with one warm-up per build.

### Extra checks for Expenses and TCP

[bulk.py](bulk.py) builds the same five clients and keeps the standard 30 balanced rounds. It makes two copies of the comparison using SQLite files initialized with 4 KiB or 16 KiB pages. Every timed call starts from the same empty database for that size. The input has 4,507 shuffled UTF-8 receipts and 100 updates. Python checks the resulting summary, the page size and every stored field. The other cases use seeded TCP streams of 131,089 and 12,582,985 bytes and verify both byte count and sum. The client implementations and receive queue settings still differ. The two suites below are separate from the ten-app scores and use a significance threshold of 0.05 divided by 16.

```sh
python3 bench/bulk.py --json .build/snapshot/bulk.json
python3 bench/bulk.py --json .build/snapshot/bulk-repeat.json
```

## Native library costs

The [codec probe](codec_costs.py) separates time spent preparing inputs, running a native adapter and processing its output. It covers the two library-assisted workloads BLAKE3 and Zstandard in the [four passes](results/v0.6-parser/README.md#four-complete-passes). On the same Apple Silicon setup, use a full report from this build and run the probe separately from timing suites.

```sh
python3 bench/test_codec_costs.py
python3 bench/codec_costs.py --reference bench/results/v0.6-parser/full.json --json .build/codec-costs.json
```

The runner checks the source hashes, build settings and generated Vela assembly against the reference. If your toolchain differs, first generate a fresh report with `python3 bench/upstream/full/run.py --json .build/local-full.json` and use that file as the reference. [C wrappers](codec_probe.c) record wall time and process minor page faults around the existing native calls. They run in a temporary build with unchanged inputs and checksums. The first call of each process is kept separate from later calls. Instrumentation has a cost, particularly for very short phases. These observations are diagnostic and carry no performance verdict.

The [BLAKE3 control](blake3-control/README.md) compares Vela with a standalone C driver using the same provider objects. The [Zstandard build](upstream/full/zstd.md) uses a private ARM64 decoder when the exact sources are available. Run `python3 -B bench/upstream/full/test_zstd.py -v` for the decoder checks. The provider appears in the full report under `environment.zstd`.

## Compare one rival

For a snapshot with four full runs and all the repeated CPU suites, [head_to_head.py](head_to_head.py) rechecks the raw timings and shows one rival at a time. Use the existing CPU verdicts for decisions. The extra 3% column for elapsed time shows how many leads survive a minimum gap in every run. It has no statistical test.

```sh
python3 bench/head_to_head.py bench/results/v0.6-parser
python3 bench/head_to_head.py bench/results/v0.6-parser --rival rust
python3 bench/test_head_to_head.py
```

## What each suite measures

| Suite | Inputs and checks | Primary metric |
| --- | --- | --- |
| [13 kernels](run.py) | 63 length and seed pairs per kernel, 819 cases per language, plus every timed answer checked against [independent C code](driver.c) | Thread CPU per call, 24 balanced rounds |
| [Three Blood workloads](upstream/README.md) | Vector sum, unsigned decimal formatting and indexed writes, including full-size checksums | Thread CPU per call, 24 rounds |
| [Six command-line apps](../apps/README.md) | Text statistics, ledger, JSON manifest, SQLite balance, synthetic token export and expense import | Child process CPU including startup and exit, 30 rounds |
| [HTTP GET and PATCH](https://github.com/xcrap/vela-httpbench/blob/main/README.md), [binary TCP](https://github.com/xcrap/vela-netbench/blob/main/README.md) and [four concurrent downloads](https://github.com/xcrap/vela-fanout/blob/main/README.md) | Local fixtures, checked output and error cases | Client process CPU across all threads, 30 rounds |
| [Persistent notebook](https://github.com/xcrap/vela-web/blob/main/bench/README.md) | A SQLite notes route on a shared transport, 64 checked requests per round | Total server CPU per request, 24 rounds |
| [All 41 Blood workloads](upstream/full/README.md) | Original Blood workloads and checked Vela and Rust ports, all six invocation orders | Median elapsed time across six process medians, five samples each |

The HTTP GET clients share a native transport for Vela, Blood, Rust and C. The notebook uses Vela’s MVC router and dedicated endpoint handlers for Blood and Rust. Neither comparison ranks entire HTTP stacks or Web frameworks. The [structured PATCH comparison](https://github.com/xcrap/vela-httpbench/blob/main/README.md#structured-patch-comparison) measures JSON header and body handling as a separate workload.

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
- For a signed division by a positive power of two followed by addition, the ARM64 backend tests the sign and the discarded bits. It uses the carry flag to correct the shifted quotient and the sum toward the required result. Other divisors and unsuitable register allocations use the original operations.
- For an affine state update followed by checked memory operations, the compiler can calculate two consecutive indexed values from one starting state. Both lanes still perform every load, store and check in order. Other changes to the state disable this transformation. The scalar loop handles a remaining iteration.
- Scaling a normal floating-point value by a positive power of two is exact when the product stays normal. The ARM64 backend checks the exponent before fusing that multiply with a single consuming addition. Inputs outside the proven range retain both original operations and their rounding.
- The module workload repeats every 32,768 amounts. Vela can evaluate a complete period once, multiply its sum by the number of periods and handle the tail. This workload measures a periodic sum.
- The indexed-write workload overwrites every earlier slot. Vela can execute only the last 4,096 of four million writes. This measures dead store elimination. A benchmark with four million individually observable writes would perform different work.
- The [C and PHP replay](extra.py) uses the recorded inputs and reference answers. C measures thread CPU and PHP measures process CPU. Compare their values within the replay, separately from the native gate.

## Replay a complete comparison

```sh
python3 bench/audit.py bench/results/v0.6-parser
python3 bench/test_audit.py
```

The [auditor](audit.py) recalculates strict CPU verdicts from the paired samples, including the margin and corrected sign test. It checks the full workload list against the pinned checksum file and recomputes each elapsed-time median from the six language orders. If present, it checks the worker pool and paired Vela reports against their randomized orders and raw times. A changed verdict means the two CPU runs disagreed. An audit can pass when Vela loses. Success means these recorded calculations agree with the samples. The audit does not authenticate the machine or independently execute the workloads.
