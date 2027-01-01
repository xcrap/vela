# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `18a354b`](https://github.com/xcrap/vela/commit/18a354bab69676902aed3dac316d45f16d23dbec), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Vela led 4 of the 21 rows, Blood led 14 and Rust led 3. Counting each set of language samples once gives 3 for Vela, 14 for Blood and 2 for Rust.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 67.6786 | 209.4386 | 59.3687 | ripgrep 114.2770, GNU grep 214.0835 |
| [Source code](search/wall.json) | ms | 149.9496 | 216.3567 | 80.8794 | ripgrep 108.3485 |
| [Whole folder](search/wall.json) | ms | 121.2722 | 82.7024 | 76.0369 | ripgrep 107.1923 |
| [JSON filter · jq](search/wall.json) | ms | 39.0216 | 42.7378 | 44.5799 | jq 734.1429 |
| [JSON filter · jaq](search/wall.json) | ms | 39.0216 | 42.7378 | 44.5799 | jaq 711.8049 |
| [Column sum · gawk](search/wall.json) | ms | 44.4132 | 43.1904 | 46.8529 | gawk 138.6943 |
| [Column sum · mawk](search/wall.json) | ms | 44.4132 | 43.1904 | 46.8529 | mawk 115.9241 |
| [GSoC 2018](streams/wall.json) | ms | 5.8349 | 8.0041 | 5.6756 | simdjson 7.5551 |
| [Canada](streams/wall.json) | ms | 2.6805 | 8.5322 | 3.2113 | simdjson 4.9620 |
| [CITM catalog](streams/wall.json) | ms | 1.7414 | 2.4316 | 1.3031 | simdjson 1.7595 |
| [Zlib Level 1](media/results.json) | ms | 1885.4013 | 2685.6641 | 1811.3425 | libdeflate 2115.4143 |
| [Zlib Level 6](media/results.json) | ms | 4704.1812 | 5002.0837 | 3234.1203 | libdeflate 4767.2765 |
| [Zlib Level 9](media/results.json) | ms | 11949.2794 | 11893.6566 | 6951.3019 | libdeflate 11896.7952 |
| [Zlib Decompress](media/results.json) | ms | 538.2960 | 793.7588 | 590.4850 | libdeflate 648.5813 |
| [Map coordinates](media/results.json) | ms | 12.8048 | 10.7317 | 7.9808 | fast_float 15.0795 |
| [Long decimals](media/results.json) | ms | 141.0118 | 253.9012 | 69.5846 | fast_float 93.5950 |
| [JPEG](media/results.json) | ms | 55.6195 | 45.9330 | 49.8336 | libjpeg-turbo 48.0725 |
| [Lossless WebP](media/results.json) | ms | 40.5647 | 32.3705 | 20.9862 | libwebp 32.4993 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

## What each comparison includes

- Search and CLI measurements include startup, file access and output. Each task ran 20 times per worker. Every output matched the expected result, allowing for traversal order where applicable.
- Each JSON reader reported all 13 counters for each stream. Vela hashes decoded UTF-8 bytes, batches complete rows of numbers and processes eligible flat objects with a bounded scanner. We rotated the four readers over 12 trials and divided each elapsed median by the number of passes in that process.
- The Vela and Rust compression and image programs use the same native adapters. All three languages load the originals and the same compressed data for decompression. Vela reads the originals into reusable output space before codec initialization and passes checked byte ranges directly to the codec. Blood uses its own implementation. Compressed outputs can differ in size. See the [media checks](media/results.json) for the answers, byte counts and validation.
- The WebAssembly size includes the Rust provider linked into Vela’s module. All six fixtures passed without host imports.

## JSON output

Each cell gives the median CPU nanoseconds per input byte over 20 turns on Linux. Lower is better. When a library has several implementations, we show its lowest median among those that validate the full input. Every output matched an independent answer byte for byte.

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 14.2957 | 0.1345 | 1.3425 | 0.1025 |
| Quote escapes | 14.6480 | 7.3180 | 5.7687 | 4.4237 |
| Quote Unicode | 17.1404 | 0.5597 | 1.0716 | 0.0190 |
| Quote short | 17.4458 | 2.5570 | 3.5491 | 1.4883 |
| Quote mixed | 15.3774 | 1.2768 | 1.3649 | 0.8042 |
| Quote long | 14.1881 | 0.1435 | 1.3158 | 0.0142 |
| Filter records | 5.4930 | 2.3884 | 3.1016 | 2.0056 |
| Minify records | 19.5059 | 2.2228 | 3.0526 | 1.1653 |
| Minify CITM | 15.5750 | 0.8626 | 1.6148 | 0.4478 |

Each turn subtracts one round from a longer run of the same program and divides by the additional rounds. We retained all 980 differences, including 115 at or below zero. Noise in startup, file reads and printing can overwhelm short operations, so small values are imprecise. The filter copies field spellings in Vela. The other programs may decode and re-encode fields. Vela took more CPU time than both Rust and Blood on all nine tasks. These comparisons are separate from the strict CPU score and the 21 public rows. The [raw samples](streams/transform-cpu.json) include every variant. Follow the [build instructions](../../../homepage/json/README.md) to reproduce them.

## Replay

Run the following commands at the repository root. See the [suite guide](../../../homepage/README.md) for the inputs, dependencies and fresh runs.

```sh
d=bench/results/v0.9-linux-intern/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
