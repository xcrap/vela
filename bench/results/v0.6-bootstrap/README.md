# Vela 0.6.0-dev · Twenty compiler modules

The [stage 1 compiler](../../../docs/bootstrap.md) used **15.2% and 11.2% less CPU** to emit the full benchmark program than the previous 17-module build. The current seed still used slightly less CPU. The output was byte-identical. Vela also led both rivals in every strict kernel and notebook comparison on both passes. The applications did not meet the all-wins threshold.

## At a glance

Counts show wins / inconclusive comparisons / losses against optimized Blood and Rust. Each pair is judged separately. The three BVR CPU tests also appear in the 41-row elapsed suite, so the scores should stay separate.

| Suite | First | Repeat | Won twice |
| --- | ---: | ---: | ---: |
| 13 kernels | 26/0/0 | 26/0/0 | 26 / 26 |
| 3 BVR CPU workloads | 6/0/0 | 6/0/0 | 6 / 6 |
| 10 apps | 14/6/0 | 15/5/0 | 12 / 20 |
| 1 and 4 workers | 4/0/0 | 4/0/0 | 4 / 4 |

Each strict win requires at least a 3% reduction in median CPU time and a paired sign test significant after correction for the suite’s multiple comparisons. An inconclusive result can have a lower median. See the [Blood comparison](blood.md) and [Rust comparison](rust.md) for all rows, elapsed times, file sizes and build observations.

## Compiler cost

Forty balanced pairs per project and phase used prebuilt compilers and compared the exact output from each invocation. The reference was 0a30291 rebuilt with the current SQLite runtime so the Web example embeds identical assembly. Times are median child CPU milliseconds. Negative means the new stage used less CPU. The last column compares stage 1 with the updated seed in a separate run.

| Input | Old 1 | New 1 | Change | Old 2 | New 2 | Change | vs seed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Islands · check | 4.5840 | 4.4770 | -2.33% | 2.3925 | 2.3040 | -3.70% | -0.33% |
| Islands · asm | 5.0605 | 4.7425 | -6.28% | 2.5930 | 2.5135 | -3.07% | -7.02% |
| Notebook · check | 4.9345 | 4.7955 | -2.82% | 3.4940 | 3.4860 | -0.23% | +1.72% |
| Notebook · asm | 7.1895 | 6.7365 | -6.30% | 4.3510 | 4.1100 | -5.54% | +3.06% |
| Full suite · check | 9.6020 | 8.0365 | -16.30% | 6.5200 | 5.9245 | -9.13% | +6.24% |
| Full suite · asm | 13.1025 | 11.1110 | -15.20% | 8.9775 | 7.9730 | -11.19% | +1.87% |

The compiler reuses resolved imports within each load, tracks local bindings by declaration depth, skips irrelevant map rewrites and reduces frontend allocations. Vela handles label positions, affine loop planning, stack layout, function boundaries and literal data. Rust still owns the trees, general ownership checks and much of the backend. The [first run](previous.json), [repeat](previous-repeat.json) and [seed comparison](compiler.json) cover checking and assembly emission. They exclude the shell launcher, Rust bootstrap, native assembly and linking.

## Full Blood suite

| Pass | Led both out of 41 | Rows without an outright lead |
| --- | ---: | ---: |
| [1](full.json) | 39 | bytes_eq, service_dispatch |
| [2](full-repeat.json) | 40 | zstd_decompress |
| [3](full-3.json) | 39 | bytes_eq, service_dispatch |
| [4](full-4.json) | 39 | nbody, service_dispatch |

All checksums matched in all four passes. Vela led both rivals in every pass for **37 of 41** rows. Each result uses the median across all six program orders with five samples per worker. These elapsed-time rankings are descriptive. The [pinned suite](../../upstream/full/README.md) includes native providers for [BLAKE3](../../upstream/full/blake3.md) and [Zstandard](../../upstream/full/zstd.md).

BLAKE3 and arena allocation led both competitors four times. Zstandard trailed Blood by 0.05% on pass 2. Service dispatch missed the lead on three passes by 0.04% to 0.50%. The largest gap on any pass was byte comparison at 9.10% behind Rust on pass 1.

In a [separate dispatch trial](dispatch-trial.json), advancing the product of the loop index and bias independently allowed a multiply-add. The candidate beat the original in only 9 of 24 orders. The existing scorer stays in place. All two million steps still depend on the preceding result.

## Application and Web comparisons

Each cell shows median CPU microseconds for Vela / Blood / Rust. Verdicts are in Blood / Rust order. Fresh processes include startup. Web uses summed worker CPU per request for a persistent notebook server. The HTTP clients share native request and validation code, so these rows measure the whole program including the counting loop.

| Program | First µs | First verdict | Repeat µs | Repeat verdict |
| --- | ---: | ---: | ---: | ---: |
| textstat | 3,936.00 / 5,957.50 / 8,998.00 | win / win | 2,982.50 / 4,717.00 / 7,015.50 | win / win |
| ledger | 4,856.00 / 5,927.00 / 5,670.50 | win / win | 4,107.50 / 4,990.50 / 5,011.00 | win / inconclusive |
| manifest | 4,453.50 / 5,302.50 / 4,817.50 | win / inconclusive | 2,914.50 / 3,718.50 / 3,870.00 | win / win |
| balance | 15,024.00 / 15,327.50 / 15,651.50 | inconclusive / win | 10,511.50 / 11,511.00 / 11,216.50 | inconclusive / win |
| tokens | 2,186.00 / 2,448.00 / 2,597.50 | win / win | 2,106.50 / 2,358.00 / 2,436.00 | win / win |
| expenses | 12,794.00 / 13,444.50 / 13,612.50 | inconclusive / inconclusive | 9,326.50 / 9,581.50 / 9,742.00 | inconclusive / win |
| http | 8,475.50 / 8,437.00 / 8,937.00 | inconclusive / win | 6,167.50 / 7,013.50 / 6,854.00 | win / win |
| http-patch | 6,597.50 / 6,932.50 / 6,901.50 | win / inconclusive | 6,596.00 / 7,217.50 / 7,004.00 | inconclusive / inconclusive |
| tcp | 2,519.50 / 3,270.50 / 2,855.50 | win / win | 2,428.00 / 3,017.50 / 2,754.00 | win / win |
| fanout | 4,761.50 / 7,041.00 / 6,022.50 | win / win | 3,535.00 / 5,834.50 / 5,560.00 | win / win |
| web_notes | 172.55 / 205.15 / 205.01 | win / win | 73.08 / 91.16 / 91.94 | win / win |
| web_notes_4 | 152.75 / 194.13 / 187.48 | win / win | 104.16 / 125.79 / 125.30 | win / win |

## Against the previous Vela build

The [paired app run](versions.json) also measured HTML rendering. A [larger export](large.json) has 30,000 synthetic token rows. The [server runs](web-versions.json) measure CPU per request. The first runs use 40 balanced pairs. The [server recheck](web-recheck.json) uses the same binaries and 160 new pairs in a different order. Times are median CPU milliseconds. Changes in either direction can reflect run-to-run variation.

| Program | Previous | Current | CPU change | Faster pairs |
| --- | ---: | ---: | ---: | ---: |
| textstat | 2.4965 | 2.4625 | -1.36% | 19 / 40 |
| ledger | 2.9160 | 2.9650 | +1.68% | 15 / 40 |
| manifest | 1.9375 | 1.9470 | +0.49% | 24 / 40 |
| balance | 8.7815 | 8.7905 | +0.10% | 22 / 40 |
| tokens | 1.5925 | 1.5315 | -3.83% | 22 / 40 |
| expenses | 8.0555 | 8.0295 | -0.32% | 27 / 40 |
| http | 5.6260 | 5.6310 | +0.09% | 24 / 40 |
| http-patch | 5.9990 | 5.9775 | -0.36% | 20 / 40 |
| tcp | 1.9860 | 2.0435 | +2.90% | 13 / 40 |
| fanout | 3.1500 | 3.2045 | +1.73% | 21 / 40 |
| expense-html | 3.4565 | 3.4225 | -0.98% | 19 / 40 |
| tokens-large | 4.7810 | 4.5665 | -4.49% | 30 / 40 |
| Web · 1 | 0.0674 | 0.0683 | +1.30% | 17 / 40 |
| Web · 4 | 0.0976 | 0.0999 | +2.31% | 13 / 40 |
| Web recheck · 1 | 0.2741 | 0.2737 | -0.16% | 78 / 160 |
| Web recheck · 4 | 0.2121 | 0.2098 | -1.08% | 80 / 160 |

The four-worker server used 2.31% more CPU in the first comparison and 1.08% less on the independent recheck. Each build was faster in 80 of the 160 new pairs. There was no repeatable regression or improvement.

Seven cases produced byte-identical executables across versions, including single-stream TCP, fanout, ledger, manifest, textstat and both HTTP clients. Their nonzero timing differences show the level of background variation. The other binaries changed. The 40-pair application run found no decisive changes on the ten standard workloads.

The token exporter now reads each set of six fields with one advancing offset and keeps totals in registers. Whole prices and short fractions use exact integer arithmetic with the existing general decimal fallback. SQLite records offsets to quoted keys in the first JSON row and reuses them after output growth. Expenses constructs the SQL in one expression with unchanged statements and durability settings.

## Verification and reproduction

The [two compiler stages](programs.json) produced 194 matching checks, maps and assemblies and 20 matching rejections. Bootstrap covered 332 affine bodies, 6,362 frame and argument cases, 841 register allocations and 642 byte-directive batches. On Apple Silicon the isolated checkout ran 518 Python tests with two Linux-only skips. All 819 native reference cases passed.

The same source snapshot ran in a Debian ARM64 guest. Across two sessions, 231 Python tests passed and two Darwin-only tests skipped. Each of the portable, native one-worker and native four-worker Web examples passed 12 HTTP cases. The second session picked up the remaining suites after the first guest hit its time limit. There are no Linux timing results in this report.

The shared development checkout also matched 276 accepted programs and 32 rejections across the seed and stage 1. Its additional full verification was interrupted when concurrent package edits triggered repeated builds past the 30-second test timeout. All 15 language tests passed against an identical copy of its prebuilt stage 1 binary. The complete strict results above are from the isolated checkout.

An Apple M4 Pro running macOS 27.2.1 measured Vela 0.6.0-dev, Blood 0.0.24 and Rust 1.98.1. The source snapshot started at 0a30291 and excludes separate HTTP and Web work in progress. The timing suites ran serially. Other background work varied on this shared host, so compare paired measurements within each pass. The raw reports include toolchains, inputs, orders and samples.

Run the replay from the repository root. The [serial suite](../../suite.py) can collect new measurements in a fresh directory. Run two more full passes separately for the four-pass table. The previous compiler and application comparisons require a separate reference checkout.

```sh
python3 -B bench/results/v0.6-bootstrap/replay.py
python3 -B bench/head_to_head.py bench/results/v0.6-bootstrap --rival rust
python3 -B bench/head_to_head.py bench/results/v0.6-bootstrap --rival blood
```
