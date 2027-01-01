# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `708da55`](https://github.com/xcrap/vela/commit/708da55960ba09110bad5941abdcc934171149a3), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Vela led 3 of the 21 rows, Blood led 18 and Rust led 0. Counting each set of language samples once gives 2 for Vela, 17 for Blood and 0 for Rust.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 63.8757 | 203.6541 | 49.1113 | ripgrep 101.4322, GNU grep 188.6588 |
| [Source code](search/wall.json) | ms | 124.0618 | 168.1490 | 55.2408 | ripgrep 97.3774 |
| [Whole folder](search/wall.json) | ms | 121.7024 | 88.0517 | 79.8416 | ripgrep 109.5109 |
| [JSON filter · jq](search/wall.json) | ms | 54.0573 | 57.5841 | 57.7775 | jq 685.5301 |
| [JSON filter · jaq](search/wall.json) | ms | 54.0573 | 57.5841 | 57.7775 | jaq 798.9865 |
| [Column sum · gawk](search/wall.json) | ms | 36.7055 | 36.8194 | 36.3658 | gawk 119.6431 |
| [Column sum · mawk](search/wall.json) | ms | 36.7055 | 36.8194 | 36.3658 | mawk 106.4416 |
| [GSoC 2018](streams/wall.json) | ms | 7.2527 | 8.5804 | 7.0008 | simdjson 7.9434 |
| [Canada](streams/wall.json) | ms | 4.8336 | 14.0086 | 3.9681 | simdjson 8.9702 |
| [CITM catalog](streams/wall.json) | ms | 3.5797 | 4.0614 | 2.0958 | simdjson 2.9104 |
| [Zlib Level 1](media/results.json) | ms | 1706.7409 | 2229.7938 | 1406.3759 | libdeflate 2115.5020 |
| [Zlib Level 6](media/results.json) | ms | 4372.5013 | 4799.2049 | 3417.5445 | libdeflate 5093.6524 |
| [Zlib Level 9](media/results.json) | ms | 12119.0712 | 12226.0638 | 6926.1847 | libdeflate 12564.6963 |
| [Zlib Decompress](media/results.json) | ms | 596.5776 | 804.7308 | 719.9323 | libdeflate 756.0770 |
| [Map coordinates](media/results.json) | ms | 13.7400 | 12.0716 | 7.7780 | fast_float 10.3231 |
| [Long decimals](media/results.json) | ms | 113.1115 | 280.1444 | 56.2458 | fast_float 103.6354 |
| [JPEG](media/results.json) | ms | 52.0569 | 59.5454 | 49.5412 | libjpeg-turbo 50.2591 |
| [Lossless WebP](media/results.json) | ms | 30.9887 | 31.9344 | 20.2279 | libwebp 33.7628 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

## What each comparison includes

- Search and CLI measurements include startup, file access and output. Each task ran 20 times per worker. Every output matched the expected result, allowing for traversal order where applicable.
- Each JSON reader reported all 13 counters for each stream. Vela hashes decoded UTF-8 bytes, batches complete rows of numbers and processes eligible flat objects with a bounded scanner. We rotated the four readers over 12 trials and divided each elapsed median by the number of passes in that process.
- The Vela and Rust compression and image programs use the same native adapters. All three languages load the originals and the same compressed data for decompression. Vela reads the originals into reusable output space before codec initialization and passes checked byte ranges directly to the codec. Blood uses its own implementation. Compressed outputs can differ in size. See the [media checks](media/results.json) for the answers, byte counts and validation.
- The WebAssembly size includes the Rust provider linked into Vela’s module. All six fixtures passed without host imports.

## JSON output

Vela used less CPU time per byte than Blood on 9 of nine tasks, Rust on 9 and both on 9. These are median CPU nanoseconds per input byte over 20 turns on Linux. Lower is better. Each column shows the fastest mode that checks the full input. Every program had to match an independent answer byte for byte.

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 0.1600 | 0.3593 | 1.0809 | 0.2226 |
| Quote escapes | 0.3162 | 10.5397 | 6.1690 | 5.4647 |
| Quote Unicode | 0.0491 | 0.3306 | 1.0825 | 0.2734 |
| Quote short strings | 1.5739 | 2.5629 | 3.2613 | 1.6504 |
| Quote mixed text | 0.6020 | 1.3939 | 1.7172 | 0.9730 |
| Quote one long string | 0.0459 | 0.0943 | 1.0915 | 0.0337 |
| Filter records | 1.4393 | 2.1222 | 3.4343 | 1.9272 |
| Minify records | 1.2060 | 2.3520 | 3.4811 | 1.1799 |
| Minify CITM | 0.5323 | 0.9447 | 1.7011 | 0.7662 |

Each turn subtracts one round from a longer run of the same program and divides by the additional rounds. Every worker on a given file processes the same number of extra rounds, targeting 128 MiB. We kept all 980 differences, including 47 at or below zero. Startup, file reads and printing can still obscure small gaps. The Vela filter copies field spellings. Other programs may decode and re-encode fields. These comparisons are separate from the strict CPU score and the 21 public rows. The [raw samples](streams/transform-cpu.json) include every variant. Follow the [build instructions](../../../homepage/json/README.md) and add `--mib 128` to reproduce this Linux run.

### Longer batches

We repeated every task where any worker had at least five nonpositive differences in 20 turns. The same binaries ran on the same files for 20 more turns, this time targeting 1,024 MiB per sample. Vela had a lower median than both Blood and Rust on 3 of 3 repeats. Of the 300 new differences, 2 were at or below zero. Both tables use CPU nanoseconds per input byte. View [all repeat samples](streams/longer.json).

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 0.1470 | 0.3547 | 1.3356 | 0.2554 |
| Quote Unicode | 0.1453 | 0.3808 | 1.2775 | 0.2740 |
| Quote one long string | 0.0633 | 0.0858 | 1.2200 | 0.0644 |

## More JSON streams

The [numeric files](streams/numbers-wall.json) and [extended documents](streams/extended-wall.json) use the same four binaries as the three public streams. Each supported reader had to match all 13 counters. These values are median elapsed milliseconds per pass over 12 trials. The 119 MB mixed document exceeds Vela's 16 MiB file limit, so that row counts as a loss. The smaller mixed file is a separate workload. The [stream guide](../../../homepage/streams/README.md) explains how to reproduce these Linux runs with `--numbers` and `--extended`.

| File | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| `doubles.json` | 12.3558 | 4.9163 | 8.3160 | 5.8312 |
| `exponents.json` | 42.9646 | 4.2065 | 9.6041 | 5.2613 |
| `science.json` | 25.5485 | 4.1642 | 8.4001 | 6.1972 |
| `integers.json` | 9.8029 | 4.8158 | 7.7845 | 7.6990 |
| `twitter.json` | 1.9693 | 0.9335 | 1.9024 | 1.0870 |
| `twitterescaped.json` | 9.0054 | 1.1438 | 2.2279 | 1.4176 |
| `github_events.json` | 0.1754 | 0.1178 | 0.1827 | 0.1240 |
| `update-center.json` | 1.6437 | 0.7914 | 1.6692 | 1.1568 |
| `apache_builds.json` | 0.3475 | 0.1676 | 0.3189 | 0.2033 |
| `random.json` | 2.1770 | 1.0105 | 1.7444 | 1.0347 |
| `instruments.json` | 0.6001 | 0.2690 | 0.5573 | 0.3132 |
| `numbers.json` | 0.4346 | 0.2351 | 0.4416 | 0.3079 |
| `mesh.json` | 3.2660 | 1.6669 | 2.1534 | 1.7776 |
| `mesh.pretty.json` | 5.1395 | 2.6772 | 4.7631 | 2.5347 |
| `marine_ik.json` | 12.4338 | 5.7168 | 8.3034 | 7.4171 |
| `semanticscholar-corpus.json` | 30.9118 | 22.7495 | 34.5672 | 26.6595 |
| `mixed-16m.json` | 67.0100 | 32.2226 | 57.7412 | 46.0406 |
| `mixed.json` | Unsupported | 326.2554 | 497.4120 | 690.6969 |


## Replay

Run these commands at the repository root with the measured commit available. Media replay verifies source hashes, including comments. Extract the measured drivers into a temporary directory so the check also works after a source edit on main. See the [suite guide](../../../homepage/README.md) for the inputs, dependencies and fresh runs.

```sh
d=bench/results/v0.9-linux-writing/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
src=$(mktemp -d)
git archive 708da55960ba09110bad5941abdcc934171149a3 bench/homepage/media packages/vela/bootstrap/core/decimal.vel | tar -xf - -C "$src"
python3 -B "$src/bench/homepage/media/run.py" replay --json "$d/media/results.json"
```
