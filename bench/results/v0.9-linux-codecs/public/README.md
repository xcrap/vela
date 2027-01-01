# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `b594d5a`](https://github.com/xcrap/vela/commit/b594d5a0d2ac138c1155d317d5429d6c992998e3), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Vela led 1 of the 21 rows, Blood led 17 and Rust led 3. Counting each set of language samples once gives 1 for Vela, 16 for Blood and 2 for Rust.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 88.0249 | 260.6125 | 57.2094 | ripgrep 98.9991, GNU grep 216.1417 |
| [Source code](search/wall.json) | ms | 130.4252 | 195.5122 | 61.1985 | ripgrep 111.2355 |
| [Whole folder](search/wall.json) | ms | 126.9849 | 99.5708 | 84.3032 | ripgrep 120.8215 |
| [JSON filter · jq](search/wall.json) | ms | 42.6044 | 42.4571 | 59.4166 | jq 803.8712 |
| [JSON filter · jaq](search/wall.json) | ms | 42.6044 | 42.4571 | 59.4166 | jaq 691.7498 |
| [Column sum · gawk](search/wall.json) | ms | 53.3459 | 48.7298 | 46.7136 | gawk 160.9019 |
| [Column sum · mawk](search/wall.json) | ms | 53.3459 | 48.7298 | 46.7136 | mawk 132.7474 |
| [GSoC 2018](streams/wall.json) | ms | 7.3462 | 8.5685 | 6.1000 | simdjson 7.4172 |
| [Canada](streams/wall.json) | ms | 2.8638 | 7.8655 | 3.3485 | simdjson 4.5267 |
| [CITM catalog](streams/wall.json) | ms | 1.2999 | 2.2925 | 1.1026 | simdjson 1.3763 |
| [Zlib Level 1](media/results.json) | ms | 2179.4781 | 2251.1456 | 1686.9705 | libdeflate 2349.2011 |
| [Zlib Level 6](media/results.json) | ms | 4667.6641 | 4482.6747 | 3406.8266 | libdeflate 4661.2402 |
| [Zlib Level 9](media/results.json) | ms | 14106.4547 | 12911.5528 | 7768.9976 | libdeflate 12557.0235 |
| [Zlib Decompress](media/results.json) | ms | 869.9927 | 832.1363 | 551.5562 | libdeflate 637.3320 |
| [Map coordinates](media/results.json) | ms | 10.6179 | 9.4991 | 5.4502 | fast_float 8.4461 |
| [Long decimals](media/results.json) | ms | 113.6502 | 263.4364 | 71.0278 | fast_float 126.3135 |
| [JPEG](media/results.json) | ms | 49.1864 | 48.8967 | 53.9720 | libjpeg-turbo 53.4414 |
| [Lossless WebP](media/results.json) | ms | 31.8076 | 27.3129 | 22.8645 | libwebp 31.2898 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

## What each comparison includes

- Search and CLI measurements include startup, file access and output. Each task ran 20 times per worker. Every output matched the expected result, allowing for traversal order where applicable.
- Each JSON reader reported all 13 counters for each stream. Vela hashes decoded UTF-8 bytes, batches complete rows of numbers and processes eligible flat objects with a bounded scanner. We rotated the four readers over 12 trials and divided each elapsed median by the number of passes in that process.
- The Vela and Rust compression and image programs use the same native adapters. All three languages load the originals and the same compressed data for decompression. Vela reads the originals into reusable output space before codec initialization. Blood uses its own implementation. Compressed outputs can differ in size. See the [media checks](media/results.json) for the answers, byte counts and validation.
- The WebAssembly size includes the Rust provider linked into Vela’s module. All six fixtures passed without host imports.

## Replay

Run the following commands at the repository root. See the [suite guide](../../../homepage/README.md) for the inputs, dependencies and fresh runs.

```sh
d=bench/results/v0.9-linux-codecs/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
