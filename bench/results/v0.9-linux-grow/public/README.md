# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `3175882`](https://github.com/xcrap/vela/commit/3175882af8eca9046db232429906b6af958dafa2), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Blood led 17 of the 21 comparisons. Rust led the other four. Blood led on all three JSON files. Vela finished ahead of Rust on GSoC and CITM. The separate [JSON event benchmark](../README.md#repeat-on-one-logical-cpu) writes events into a supplied buffer.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 152.0317 | 239.5780 | 61.8935 | ripgrep 109.9680, GNU grep 217.8344 |
| [Source code](search/wall.json) | ms | 167.4489 | 224.5102 | 71.5368 | ripgrep 118.1229 |
| [Whole folder](search/wall.json) | ms | 110.2654 | 58.8432 | 62.8531 | ripgrep 75.6990 |
| [JSON filter · jq](search/wall.json) | ms | 79.2161 | 43.0055 | 50.9040 | jq 797.1521 |
| [JSON filter · jaq](search/wall.json) | ms | 79.2161 | 43.0055 | 50.9040 | jaq 757.2753 |
| [Column sum · gawk](search/wall.json) | ms | 74.9100 | 69.6508 | 59.7922 | gawk 179.3018 |
| [Column sum · mawk](search/wall.json) | ms | 74.9100 | 69.6508 | 59.7922 | mawk 174.4536 |
| [GSoC 2018](streams/wall.json) | ms | 8.2756 | 9.6965 | 5.9552 | simdjson 7.9663 |
| [Canada](streams/wall.json) | ms | 9.7881 | 8.7783 | 3.0789 | simdjson 4.3533 |
| [CITM catalog](streams/wall.json) | ms | 2.8822 | 3.0882 | 1.4331 | simdjson 1.7510 |
| [Zlib Level 1](media/results.json) | ms | 5135.3371 | 4114.7404 | 3345.2576 | libdeflate 3528.7830 |
| [Zlib Level 6](media/results.json) | ms | 5605.5065 | 5194.8247 | 3448.8771 | libdeflate 5466.3600 |
| [Zlib Level 9](media/results.json) | ms | 13393.8172 | 13073.6750 | 7869.8296 | libdeflate 13379.9166 |
| [Zlib Decompress](media/results.json) | ms | 1261.2329 | 798.3374 | 648.5586 | libdeflate 953.0933 |
| [Map coordinates](media/results.json) | ms | 16.9508 | 12.4578 | 9.2036 | fast_float 10.9284 |
| [Long decimals](media/results.json) | ms | 225.1046 | 236.2881 | 112.7514 | fast_float 117.9534 |
| [JPEG](media/results.json) | ms | 79.2993 | 56.2453 | 57.6003 | libjpeg-turbo 52.0180 |
| [Lossless WebP](media/results.json) | ms | 78.3568 | 48.7878 | 38.8020 | libwebp 56.8827 |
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
d=bench/results/v0.9-linux-grow/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
