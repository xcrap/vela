# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `54623d7`](https://github.com/xcrap/vela/commit/54623d76fdeed93e498dea475ac5efd96e0b9886), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Vela led 3 of the 21 rows, Blood led 18 and Rust led 0. Counting each set of language samples once gives 2 for Vela, 17 for Blood and 0 for Rust.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 90.5022 | 228.9238 | 60.8460 | ripgrep 102.8078, GNU grep 213.2478 |
| [Source code](search/wall.json) | ms | 164.4166 | 234.9332 | 68.2805 | ripgrep 125.9694 |
| [Whole folder](search/wall.json) | ms | 148.1356 | 101.6154 | 97.8556 | ripgrep 130.9012 |
| [JSON filter · jq](search/wall.json) | ms | 48.2627 | 50.2167 | 57.5815 | jq 823.3426 |
| [JSON filter · jaq](search/wall.json) | ms | 48.2627 | 50.2167 | 57.5815 | jaq 853.1595 |
| [Column sum · gawk](search/wall.json) | ms | 57.0219 | 65.2055 | 53.4072 | gawk 169.4687 |
| [Column sum · mawk](search/wall.json) | ms | 57.0219 | 65.2055 | 53.4072 | mawk 142.4312 |
| [GSoC 2018](streams/wall.json) | ms | 9.8048 | 9.9387 | 7.7389 | simdjson 9.5793 |
| [Canada](streams/wall.json) | ms | 3.4389 | 9.9710 | 4.1468 | simdjson 6.6976 |
| [CITM catalog](streams/wall.json) | ms | 2.0843 | 2.6700 | 1.4545 | simdjson 1.8919 |
| [Zlib Level 1](media/results.json) | ms | 2197.6805 | 2351.9492 | 2059.4928 | libdeflate 2192.3775 |
| [Zlib Level 6](media/results.json) | ms | 4890.2848 | 4782.1157 | 3518.2547 | libdeflate 5261.7248 |
| [Zlib Level 9](media/results.json) | ms | 14247.1715 | 12231.5903 | 7013.3031 | libdeflate 12662.2733 |
| [Zlib Decompress](media/results.json) | ms | 793.8206 | 827.1847 | 726.6131 | libdeflate 738.9592 |
| [Map coordinates](media/results.json) | ms | 16.2178 | 10.7827 | 7.6379 | fast_float 10.2543 |
| [Long decimals](media/results.json) | ms | 180.2293 | 397.6799 | 72.0532 | fast_float 102.4664 |
| [JPEG](media/results.json) | ms | 62.6216 | 58.2883 | 54.4275 | libjpeg-turbo 51.6892 |
| [Lossless WebP](media/results.json) | ms | 36.7736 | 30.1096 | 21.7451 | libwebp 29.6017 |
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
d=bench/results/v0.9-linux-probes/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
