# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `fbdaf50`](https://github.com/xcrap/vela/commit/fbdaf507725197ac72c8be414e10886dc4c739b6), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 141.8225 | 199.5725 | 49.6758 | ripgrep 87.9012, GNU grep 166.6699 |
| [Source code](search/wall.json) | ms | 127.4714 | 205.9378 | 60.7759 | ripgrep 85.6157 |
| [Whole folder](search/wall.json) | ms | 118.7933 | 88.7458 | 73.7946 | ripgrep 111.1165 |
| [JSON filter · jq](search/wall.json) | ms | 80.9195 | 38.4082 | 48.7955 | jq 661.7300 |
| [JSON filter · jaq](search/wall.json) | ms | 80.9195 | 38.4082 | 48.7955 | jaq 737.6880 |
| [Column sum · gawk](search/wall.json) | ms | 46.2389 | 35.4676 | 44.5621 | gawk 136.3020 |
| [Column sum · mawk](search/wall.json) | ms | 46.2389 | 35.4676 | 44.5621 | mawk 109.9099 |
| [GSoC 2018](streams/wall.json) | ms | 7.0303 | 9.1457 | 7.0242 | simdjson 8.2653 |
| [Canada](streams/wall.json) | ms | 12.2975 | 9.2698 | 3.4558 | simdjson 5.2686 |
| [CITM catalog](streams/wall.json) | ms | 3.0178 | 2.5840 | 1.2138 | simdjson 1.6823 |
| [Zlib Level 1](media/results.json) | ms | 2076.6589 | 2385.8183 | 1533.0043 | libdeflate 1929.6278 |
| [Zlib Level 6](media/results.json) | ms | 4773.3469 | 4904.5312 | 3362.2622 | libdeflate 4541.1616 |
| [Zlib Level 9](media/results.json) | ms | 12609.3845 | 12275.6093 | 6887.3592 | libdeflate 11948.5252 |
| [Zlib Decompress](media/results.json) | ms | 1184.5059 | 752.1619 | 497.1992 | libdeflate 621.6934 |
| [Map coordinates](media/results.json) | ms | 18.8785 | 12.4042 | 8.7390 | fast_float 13.7233 |
| [Long decimals](media/results.json) | ms | 140.4414 | 249.7962 | 50.9286 | fast_float 125.9875 |
| [JPEG](media/results.json) | ms | 65.3206 | 46.0620 | 50.5933 | libjpeg-turbo 42.5794 |
| [Lossless WebP](media/results.json) | ms | 46.8947 | 25.2205 | 21.6385 | libwebp 26.9261 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

Among the three language entries, Blood led 16 rows and Rust led five. Vela led none. GSoC was particularly close. At 7.0303 ms for Vela and 7.0242 ms for Blood, the difference was less than 0.1%. Canada showed a larger gap at 12.30 ms for Vela and 3.46 ms for Blood.

## What each comparison includes

- Search and CLI measurements include startup, file access and output. Each task ran 20 times per worker. Every output matched the expected result, allowing for traversal order where applicable.
- Each JSON reader reported all 13 counters for each stream. We rotated the four readers over 12 trials and divided each elapsed median by the number of passes in that process.
- The Vela and Rust compression and image programs use native adapters. Blood uses its own implementation. Compressed outputs can differ in size. See the [media checks](media/results.json) for the answers, byte counts and validation.
- The WebAssembly size includes the Rust provider linked into Vela’s module. All six fixtures passed without host imports.

## Replay

Run the following commands at the repository root. See the [suite guide](../../../homepage/README.md) for the inputs, dependencies and fresh runs.

```sh
d=bench/results/v0.9-linux-rivals/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
