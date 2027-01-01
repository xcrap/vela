# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `2733d4b`](https://github.com/xcrap/vela/commit/2733d4bf1639e6bc5d06b1d88812e979445310e5), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 144.1936 | 206.4143 | 47.0405 | ripgrep 103.4229, GNU grep 192.7057 |
| [Source code](search/wall.json) | ms | 143.1890 | 182.6432 | 64.4842 | ripgrep 91.5610 |
| [Whole folder](search/wall.json) | ms | 132.5125 | 90.8526 | 81.5268 | ripgrep 110.5051 |
| [JSON filter · jq](search/wall.json) | ms | 69.5383 | 36.9876 | 37.5890 | jq 645.7293 |
| [JSON filter · jaq](search/wall.json) | ms | 69.5383 | 36.9876 | 37.5890 | jaq 691.6232 |
| [Column sum · gawk](search/wall.json) | ms | 50.6582 | 40.5042 | 43.3559 | gawk 144.5833 |
| [Column sum · mawk](search/wall.json) | ms | 50.6582 | 40.5042 | 43.3559 | mawk 125.6557 |
| [GSoC 2018](streams/wall.json) | ms | 8.1149 | 9.0635 | 6.0170 | simdjson 6.8791 |
| [Canada](streams/wall.json) | ms | 9.9152 | 7.2952 | 2.5988 | simdjson 3.8424 |
| [CITM catalog](streams/wall.json) | ms | 2.8744 | 2.4608 | 1.3238 | simdjson 1.6213 |
| [Zlib Level 1](media/results.json) | ms | 2122.9860 | 1750.1348 | 1210.1506 | libdeflate 1881.1220 |
| [Zlib Level 6](media/results.json) | ms | 4577.3782 | 4371.5813 | 3217.4992 | libdeflate 4524.6048 |
| [Zlib Level 9](media/results.json) | ms | 11568.6348 | 10584.8196 | 6503.2068 | libdeflate 10946.3766 |
| [Zlib Decompress](media/results.json) | ms | 1155.1696 | 609.4593 | 449.8308 | libdeflate 608.8653 |
| [Map coordinates](media/results.json) | ms | 14.9113 | 9.6420 | 6.9364 | fast_float 8.5718 |
| [Long decimals](media/results.json) | ms | 181.7430 | 261.8864 | 51.2791 | fast_float 74.2375 |
| [JPEG](media/results.json) | ms | 59.3961 | 44.4519 | 46.6211 | libjpeg-turbo 49.9526 |
| [Lossless WebP](media/results.json) | ms | 44.3851 | 28.0353 | 21.1521 | libwebp 26.3804 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

## What each comparison includes

- Search and CLI measurements include startup, file access and output. Each task ran 20 times per worker. Every output matched the expected result, allowing for traversal order where applicable.
- Each JSON reader reported all 13 counters for each stream. We rotated the four readers over 12 trials and divided each elapsed median by the number of passes in that process.
- The Vela and Rust compression and image programs use native adapters. Blood uses its own implementation. Compressed outputs can differ in size. See the [media checks](media/results.json) for the answers, byte counts and validation.
- The WebAssembly size includes the Rust provider linked into Vela’s module. All six fixtures passed without host imports.

## Replay

Run the following commands at the repository root. See the [suite guide](../../../homepage/README.md) for the inputs, dependencies and fresh runs.

```sh
d=bench/results/v0.9-linux-scans/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
