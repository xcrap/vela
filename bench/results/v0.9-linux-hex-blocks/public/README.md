# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `ce88a2a`](https://github.com/xcrap/vela/commit/ce88a2aa9f916cef90c277ea60a71ef80f382ffe), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Blood led 16 rows and Rust led five. Vela led none.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 144.4339 | 193.6640 | 46.5045 | ripgrep 104.1042, GNU grep 216.0745 |
| [Source code](search/wall.json) | ms | 121.0130 | 194.3767 | 79.1011 | ripgrep 104.9147 |
| [Whole folder](search/wall.json) | ms | 75.0576 | 42.0988 | 37.1066 | ripgrep 53.3355 |
| [JSON filter · jq](search/wall.json) | ms | 87.4337 | 45.1065 | 53.4650 | jq 780.7850 |
| [JSON filter · jaq](search/wall.json) | ms | 87.4337 | 45.1065 | 53.4650 | jaq 812.5693 |
| [Column sum · gawk](search/wall.json) | ms | 52.5340 | 45.7693 | 46.6852 | gawk 166.0896 |
| [Column sum · mawk](search/wall.json) | ms | 52.5340 | 45.7693 | 46.6852 | mawk 134.2423 |
| [GSoC 2018](streams/wall.json) | ms | 7.7338 | 9.0707 | 6.9523 | simdjson 8.2352 |
| [Canada](streams/wall.json) | ms | 10.6100 | 10.2418 | 3.4691 | simdjson 4.9964 |
| [CITM catalog](streams/wall.json) | ms | 2.6630 | 2.7991 | 1.4376 | simdjson 1.7564 |
| [Zlib Level 1](media/results.json) | ms | 2376.5833 | 1750.7135 | 1557.7079 | libdeflate 2368.0392 |
| [Zlib Level 6](media/results.json) | ms | 5056.8622 | 4538.4308 | 3276.0378 | libdeflate 4507.1284 |
| [Zlib Level 9](media/results.json) | ms | 11411.2555 | 11314.9714 | 6651.4605 | libdeflate 11728.0416 |
| [Zlib Decompress](media/results.json) | ms | 1128.3810 | 762.9140 | 524.0605 | libdeflate 626.4048 |
| [Map coordinates](media/results.json) | ms | 13.4049 | 9.6005 | 6.4916 | fast_float 9.0935 |
| [Long decimals](media/results.json) | ms | 351.2468 | 247.9316 | 71.7884 | fast_float 131.6408 |
| [JPEG](media/results.json) | ms | 68.4401 | 45.9324 | 56.5090 | libjpeg-turbo 49.3370 |
| [Lossless WebP](media/results.json) | ms | 44.8544 | 25.2092 | 19.9703 | libwebp 27.6215 |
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
d=bench/results/v0.9-linux-hex-blocks/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
