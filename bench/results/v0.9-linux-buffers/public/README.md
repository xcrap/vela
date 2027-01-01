# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `ca4ad67`](https://github.com/xcrap/vela/commit/ca4ad67ffe62902928588b28addc4ca430ae9a15), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 134.0002 | 190.2147 | 44.7405 | ripgrep 94.9554, GNU grep 198.6041 |
| [Source code](search/wall.json) | ms | 131.7138 | 173.3224 | 65.3240 | ripgrep 87.0597 |
| [Whole folder](search/wall.json) | ms | 125.2124 | 77.6418 | 70.1861 | ripgrep 101.8444 |
| [JSON filter · jq](search/wall.json) | ms | 74.8779 | 42.4409 | 42.8851 | jq 728.6286 |
| [JSON filter · jaq](search/wall.json) | ms | 74.8779 | 42.4409 | 42.8851 | jaq 707.2727 |
| [Column sum · gawk](search/wall.json) | ms | 47.6127 | 47.9300 | 45.0474 | gawk 160.3245 |
| [Column sum · mawk](search/wall.json) | ms | 47.6127 | 47.9300 | 45.0474 | mawk 128.2332 |
| [GSoC 2018](streams/wall.json) | ms | 7.1137 | 8.6588 | 6.9914 | simdjson 7.1065 |
| [Canada](streams/wall.json) | ms | 10.6944 | 8.8629 | 3.2944 | simdjson 4.5078 |
| [CITM catalog](streams/wall.json) | ms | 2.8598 | 2.8822 | 1.3977 | simdjson 1.6556 |
| [Zlib Level 1](media/results.json) | ms | 3009.3873 | 2510.2454 | 1804.2802 | libdeflate 2922.5125 |
| [Zlib Level 6](media/results.json) | ms | 4505.6583 | 4594.3266 | 2914.7018 | libdeflate 4704.2406 |
| [Zlib Level 9](media/results.json) | ms | 10820.0101 | 10418.1548 | 6579.2939 | libdeflate 11252.5058 |
| [Zlib Decompress](media/results.json) | ms | 1155.7925 | 624.5610 | 467.1177 | libdeflate 615.6487 |
| [Map coordinates](media/results.json) | ms | 14.3003 | 9.1853 | 5.6177 | fast_float 9.2701 |
| [Long decimals](media/results.json) | ms | 140.6069 | 250.2880 | 75.9814 | fast_float 93.4080 |
| [JPEG](media/results.json) | ms | 61.2070 | 43.0201 | 49.9985 | libjpeg-turbo 42.6676 |
| [Lossless WebP](media/results.json) | ms | 47.6649 | 29.3333 | 26.7128 | libwebp 39.4625 |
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
d=bench/results/v0.9-linux-buffers/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
