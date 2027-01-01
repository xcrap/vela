# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `3be1175`](https://github.com/xcrap/vela/commit/3be1175dba74b99349c636c004b261189c8b2b5e), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Vela led 2 of the 21 rows, Blood led 16 and Rust led 3. Counting each set of language samples once gives Vela 1 lead, Blood 16 and Rust 2.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 77.5501 | 237.0285 | 58.9452 | ripgrep 115.5209, GNU grep 196.0751 |
| [Source code](search/wall.json) | ms | 166.9817 | 218.9222 | 64.9782 | ripgrep 107.8421 |
| [Whole folder](search/wall.json) | ms | 94.0529 | 59.1387 | 45.5502 | ripgrep 85.2933 |
| [JSON filter · jq](search/wall.json) | ms | 49.6110 | 50.0176 | 52.9754 | jq 922.3302 |
| [JSON filter · jaq](search/wall.json) | ms | 49.6110 | 50.0176 | 52.9754 | jaq 799.1266 |
| [Column sum · gawk](search/wall.json) | ms | 55.4409 | 55.0511 | 55.4198 | gawk 169.8025 |
| [Column sum · mawk](search/wall.json) | ms | 55.4409 | 55.0511 | 55.4198 | mawk 140.4104 |
| [GSoC 2018](streams/wall.json) | ms | 7.7807 | 8.0131 | 6.3812 | simdjson 7.7281 |
| [Canada](streams/wall.json) | ms | 3.1635 | 9.8659 | 2.9983 | simdjson 5.4489 |
| [CITM catalog](streams/wall.json) | ms | 1.9172 | 3.0351 | 1.4196 | simdjson 1.7813 |
| [Zlib Level 1](media/results.json) | ms | 2251.0743 | 2419.4577 | 1849.4572 | libdeflate 1942.4263 |
| [Zlib Level 6](media/results.json) | ms | 5617.2651 | 5132.5767 | 3721.0660 | libdeflate 5080.0735 |
| [Zlib Level 9](media/results.json) | ms | 14459.9659 | 12743.4825 | 7615.3320 | libdeflate 14090.3069 |
| [Zlib Decompress](media/results.json) | ms | 765.6050 | 776.7349 | 603.6023 | libdeflate 720.3944 |
| [Map coordinates](media/results.json) | ms | 15.1825 | 12.6956 | 8.8144 | fast_float 12.1177 |
| [Long decimals](media/results.json) | ms | 157.0903 | 263.7951 | 94.9573 | fast_float 96.1306 |
| [JPEG](media/results.json) | ms | 64.9638 | 48.4391 | 55.2074 | libjpeg-turbo 49.7922 |
| [Lossless WebP](media/results.json) | ms | 35.2291 | 33.6438 | 21.8766 | libwebp 32.3272 |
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
d=bench/results/v0.9-linux-direct/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
