# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `df8390d`](https://github.com/xcrap/vela/commit/df8390d6297daaa7c825e9ed393fef033e70e080), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Vela led 2 of the 21 rows, Blood led 15 and Rust led 4. Counting each set of language samples once gives 2 for Vela, 15 for Blood and 2 for Rust.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 102.6720 | 291.7511 | 77.2852 | ripgrep 140.6552, GNU grep 259.8045 |
| [Source code](search/wall.json) | ms | 144.2921 | 234.4816 | 62.1735 | ripgrep 95.5227 |
| [Whole folder](search/wall.json) | ms | 142.0720 | 104.6080 | 103.0847 | ripgrep 143.8013 |
| [JSON filter · jq](search/wall.json) | ms | 42.0896 | 39.1433 | 51.1199 | jq 800.0881 |
| [JSON filter · jaq](search/wall.json) | ms | 42.0896 | 39.1433 | 51.1199 | jaq 823.0052 |
| [Column sum · gawk](search/wall.json) | ms | 63.6765 | 55.0123 | 59.1983 | gawk 165.4042 |
| [Column sum · mawk](search/wall.json) | ms | 63.6765 | 55.0123 | 59.1983 | mawk 152.6974 |
| [GSoC 2018](streams/wall.json) | ms | 8.3019 | 8.7101 | 7.0472 | simdjson 8.4711 |
| [Canada](streams/wall.json) | ms | 3.0157 | 8.9993 | 3.7535 | simdjson 6.0708 |
| [CITM catalog](streams/wall.json) | ms | 1.7482 | 2.3639 | 1.0467 | simdjson 1.6677 |
| [Zlib Level 1](media/results.json) | ms | 3350.8437 | 2440.4327 | 1611.4938 | libdeflate 2834.8261 |
| [Zlib Level 6](media/results.json) | ms | 4806.7775 | 5420.0177 | 3412.8120 | libdeflate 5320.8118 |
| [Zlib Level 9](media/results.json) | ms | 12991.4234 | 12266.6467 | 7122.5631 | libdeflate 12303.5469 |
| [Zlib Decompress](media/results.json) | ms | 757.0087 | 749.0280 | 741.9434 | libdeflate 705.3445 |
| [Map coordinates](media/results.json) | ms | 14.2631 | 12.5810 | 8.0917 | fast_float 11.6672 |
| [Long decimals](media/results.json) | ms | 205.5953 | 369.9389 | 75.4084 | fast_float 148.2401 |
| [JPEG](media/results.json) | ms | 53.5183 | 60.1132 | 54.0549 | libjpeg-turbo 47.7850 |
| [Lossless WebP](media/results.json) | ms | 29.6969 | 33.6432 | 22.5414 | libwebp 32.8587 |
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
d=bench/results/v0.9-linux-collections/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
