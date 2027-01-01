# Public workloads against Blood, Rust and specialist tools

This earlier run covers the seven groups on [the benchmark page](https://xcrap.github.io/vela/benchmarks/). It uses [Vela `d72a0a1`](https://github.com/xcrap/vela/commit/d72a0a180c9173348528a281cb8dba41265d8e55), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Blood led 16 rows and Rust led five. Vela led none.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 167.6800 | 203.6197 | 52.1971 | ripgrep 99.4845, GNU grep 192.9476 |
| [Source code](search/wall.json) | ms | 125.9688 | 187.6110 | 69.2365 | ripgrep 100.9674 |
| [Whole folder](search/wall.json) | ms | 85.0372 | 47.9305 | 41.7233 | ripgrep 59.2145 |
| [JSON filter · jq](search/wall.json) | ms | 80.2174 | 40.0570 | 48.9599 | jq 797.2142 |
| [JSON filter · jaq](search/wall.json) | ms | 80.2174 | 40.0570 | 48.9599 | jaq 691.4157 |
| [Column sum · gawk](search/wall.json) | ms | 56.9638 | 45.4529 | 48.7982 | gawk 161.8060 |
| [Column sum · mawk](search/wall.json) | ms | 56.9638 | 45.4529 | 48.7982 | mawk 132.3548 |
| [GSoC 2018](streams/wall.json) | ms | 8.4530 | 8.4571 | 6.7683 | simdjson 9.0821 |
| [Canada](streams/wall.json) | ms | 9.3247 | 8.8371 | 3.3480 | simdjson 4.5078 |
| [CITM catalog](streams/wall.json) | ms | 2.6004 | 2.6661 | 1.2384 | simdjson 1.5964 |
| [Zlib Level 1](media/results.json) | ms | 2749.4342 | 2459.5161 | 1599.1365 | libdeflate 2200.4964 |
| [Zlib Level 6](media/results.json) | ms | 4714.7650 | 4984.4041 | 3443.6893 | libdeflate 5061.1790 |
| [Zlib Level 9](media/results.json) | ms | 12826.7334 | 12683.0487 | 6468.2277 | libdeflate 12214.1341 |
| [Zlib Decompress](media/results.json) | ms | 1334.5924 | 872.4697 | 685.7840 | libdeflate 737.5510 |
| [Map coordinates](media/results.json) | ms | 26.3961 | 17.2987 | 14.2927 | fast_float 22.1959 |
| [Long decimals](media/results.json) | ms | 251.2408 | 359.3073 | 86.2841 | fast_float 156.3352 |
| [JPEG](media/results.json) | ms | 78.3668 | 46.4065 | 61.6056 | libjpeg-turbo 67.9808 |
| [Lossless WebP](media/results.json) | ms | 67.0104 | 33.0253 | 21.1106 | libwebp 28.2967 |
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
d=bench/results/v0.9-linux-extensions/public
python3 -B -c 'from pathlib import Path; import sys; from tools.home_comparisons import render; render(Path(sys.argv[1]))' "$d"
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
