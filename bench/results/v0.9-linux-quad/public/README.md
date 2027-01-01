# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `8fec808`](https://github.com/xcrap/vela/commit/8fec80800aa304ab542771a0bd478ca7d4e99d21), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Blood led 17 of the 21 comparisons among the three languages. Rust led the other four. Vela finished ahead of Rust on the GSoC and Canada JSON streams, but Blood led on all three files. The [JSON event benchmark](../README.md#repeat-on-one-logical-cpu) measures a separate task.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 144.3980 | 188.4488 | 50.5805 | ripgrep 91.9984, GNU grep 171.3230 |
| [Source code](search/wall.json) | ms | 124.3350 | 168.9024 | 62.5658 | ripgrep 91.4761 |
| [Whole folder](search/wall.json) | ms | 76.5202 | 47.8969 | 40.8559 | ripgrep 66.4927 |
| [JSON filter · jq](search/wall.json) | ms | 78.8022 | 50.1522 | 50.5882 | jq 762.9148 |
| [JSON filter · jaq](search/wall.json) | ms | 78.8022 | 50.1522 | 50.5882 | jaq 746.1350 |
| [Column sum · gawk](search/wall.json) | ms | 53.8492 | 53.1923 | 53.2475 | gawk 164.6771 |
| [Column sum · mawk](search/wall.json) | ms | 53.8492 | 53.1923 | 53.2475 | mawk 133.0556 |
| [GSoC 2018](streams/wall.json) | ms | 6.9130 | 8.2735 | 5.9895 | simdjson 7.0191 |
| [Canada](streams/wall.json) | ms | 9.5536 | 9.7455 | 2.7396 | simdjson 4.2095 |
| [CITM catalog](streams/wall.json) | ms | 3.2851 | 2.9191 | 1.3011 | simdjson 1.8282 |
| [Zlib Level 1](media/results.json) | ms | 2399.5738 | 2078.3326 | 1400.3689 | libdeflate 1836.8101 |
| [Zlib Level 6](media/results.json) | ms | 4253.1759 | 4364.1094 | 3086.0142 | libdeflate 4177.9466 |
| [Zlib Level 9](media/results.json) | ms | 12393.4605 | 12268.9224 | 7401.7683 | libdeflate 13233.8443 |
| [Zlib Decompress](media/results.json) | ms | 1189.4481 | 739.5506 | 618.9304 | libdeflate 656.0081 |
| [Map coordinates](media/results.json) | ms | 13.3817 | 11.2618 | 7.8178 | fast_float 11.4779 |
| [Long decimals](media/results.json) | ms | 216.7978 | 293.2692 | 74.3440 | fast_float 113.2836 |
| [JPEG](media/results.json) | ms | 72.4215 | 55.9402 | 53.3197 | libjpeg-turbo 50.5934 |
| [Lossless WebP](media/results.json) | ms | 54.6785 | 34.1976 | 23.6539 | libwebp 33.3380 |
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
d=bench/results/v0.9-linux-quad/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
