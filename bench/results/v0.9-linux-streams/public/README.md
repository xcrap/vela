# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `95573bf`](https://github.com/xcrap/vela/commit/95573bfa009b6b113bf227e6995c684850db648f), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Vela led the JSON filter, which appears twice because we compared it with both jq and jaq. Blood led the other 19 rows. Counting each set of language timings once gives Vela one lead and Blood 18. Rust had no outright leads.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 145.2445 | 308.6056 | 77.4287 | ripgrep 122.7903, GNU grep 257.8732 |
| [Source code](search/wall.json) | ms | 127.6618 | 193.2097 | 79.9360 | ripgrep 106.8771 |
| [Whole folder](search/wall.json) | ms | 85.5217 | 50.6448 | 46.1068 | ripgrep 62.8990 |
| [JSON filter · jq](search/wall.json) | ms | 51.3768 | 55.4804 | 65.9143 | jq 987.6933 |
| [JSON filter · jaq](search/wall.json) | ms | 51.3768 | 55.4804 | 65.9143 | jaq 817.4009 |
| [Column sum · gawk](search/wall.json) | ms | 75.0091 | 63.1728 | 50.1223 | gawk 158.8588 |
| [Column sum · mawk](search/wall.json) | ms | 75.0091 | 63.1728 | 50.1223 | mawk 152.1398 |
| [GSoC 2018](streams/wall.json) | ms | 7.0890 | 9.3394 | 6.1779 | simdjson 7.1519 |
| [Canada](streams/wall.json) | ms | 3.6896 | 8.8101 | 3.2667 | simdjson 5.2636 |
| [CITM catalog](streams/wall.json) | ms | 3.5950 | 3.6120 | 1.9362 | simdjson 2.3743 |
| [Zlib Level 1](media/results.json) | ms | 2820.5500 | 2374.3870 | 1524.5005 | libdeflate 2608.1963 |
| [Zlib Level 6](media/results.json) | ms | 5519.3843 | 4552.7518 | 3533.3665 | libdeflate 5115.7798 |
| [Zlib Level 9](media/results.json) | ms | 13605.7107 | 12672.0217 | 7464.0576 | libdeflate 13827.6288 |
| [Zlib Decompress](media/results.json) | ms | 1414.3680 | 894.4786 | 669.2930 | libdeflate 662.0169 |
| [Map coordinates](media/results.json) | ms | 17.4181 | 13.1600 | 9.5750 | fast_float 12.9676 |
| [Long decimals](media/results.json) | ms | 167.0610 | 315.4488 | 91.1901 | fast_float 141.5002 |
| [JPEG](media/results.json) | ms | 64.5024 | 52.0458 | 51.9147 | libjpeg-turbo 62.3354 |
| [Lossless WebP](media/results.json) | ms | 66.8141 | 28.5713 | 24.2790 | libwebp 42.7468 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

## What each comparison includes

- Search and CLI measurements include startup, file access and output. Each task ran 20 times per worker. Every output matched the expected result, allowing for traversal order where applicable.
- Each JSON reader reported all 13 counters for each stream. Vela hashes decoded UTF-8 bytes and batches complete rows of numbers, with the full parser available for every other case. We rotated the four readers over 12 trials and divided each elapsed median by the number of passes in that process.
- The Vela and Rust compression and image programs use native adapters. Blood uses its own implementation. Compressed outputs can differ in size. See the [media checks](media/results.json) for the answers, byte counts and validation.
- The WebAssembly size includes the Rust provider linked into Vela’s module. All six fixtures passed without host imports.

## Replay

Run the following commands at the repository root. See the [suite guide](../../../homepage/README.md) for the inputs, dependencies and fresh runs.

```sh
d=bench/results/v0.9-linux-streams/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
