# Public benchmark rerun

The [seven interactive charts](https://xcrap.github.io/vela/benchmarks/) compare [Vela `8d93a88`](https://github.com/xcrap/vela/commit/8d93a889eb40185ae48b6c4acc7e2d472a7f9dfa), Blood 0.0.24, Rust 1.101.0 and specialist tools on the same Linux x86-64 host. The [nine native suites](../README.md) include a separate strict CPU comparison.

Values are medians in milliseconds, except for the three gzip sizes in bytes. Lower is better. Each row links to the recorded samples or sizes. The JSON filter and column sum appear twice to show the two specialist tools, using the same samples for Vela, Blood and Rust.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 157.3852 | 180.2953 | 54.7187 | ripgrep 101.3698, GNU grep 190.5962 |
| [Source code](search/wall.json) | ms | 126.6389 | 170.6831 | 59.9810 | ripgrep 83.5121 |
| [Whole folder](search/wall.json) | ms | 122.1923 | 75.4155 | 70.3560 | ripgrep 100.5760 |
| [JSON filter · jq](search/wall.json) | ms | 79.1889 | 38.7280 | 39.6109 | jq 598.8876 |
| [JSON filter · jaq](search/wall.json) | ms | 79.1889 | 38.7280 | 39.6109 | jaq 570.8610 |
| [Column sum · gawk](search/wall.json) | ms | 47.3367 | 43.5291 | 41.3427 | gawk 137.0131 |
| [Column sum · mawk](search/wall.json) | ms | 47.3367 | 43.5291 | 41.3427 | mawk 126.4051 |
| [GSoC 2018](streams/wall.json) | ms | 6.0852 | 7.8524 | 5.4750 | simdjson 6.8685 |
| [Canada](streams/wall.json) | ms | 10.9057 | 7.9953 | 2.9187 | simdjson 5.3808 |
| [CITM catalog](streams/wall.json) | ms | 3.1153 | 2.8667 | 1.5667 | simdjson 1.6925 |
| [Zlib Level 1](media/results.json) | ms | 2789.1156 | 2045.7503 | 1778.7157 | libdeflate 1879.7456 |
| [Zlib Level 6](media/results.json) | ms | 4446.4968 | 4391.5623 | 3551.5401 | libdeflate 4451.0840 |
| [Zlib Level 9](media/results.json) | ms | 11855.4983 | 11389.2437 | 6859.1560 | libdeflate 11411.9577 |
| [Zlib Decompress](media/results.json) | ms | 1248.5702 | 568.3373 | 537.3080 | libdeflate 649.2406 |
| [Map coordinates](media/results.json) | ms | 14.1041 | 11.4120 | 6.9158 | fast_float 10.8621 |
| [Long decimals](media/results.json) | ms | 171.2028 | 325.9244 | 70.1436 | fast_float 104.3736 |
| [JPEG](media/results.json) | ms | 63.3008 | 53.8018 | 60.0377 | libjpeg-turbo 52.6483 |
| [Lossless WebP](media/results.json) | ms | 52.1447 | 36.2296 | 21.7500 | libwebp 36.4090 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

Search includes file reads and output. Streaming JSON times are per complete traversal. Image and compression workers for Vela and Rust use the libraries named in the chart. The Wasm module links Vela’s scalar code with a Rust provider. The [benchmark guide](../../../../homepage/README.md) gives inputs, build commands and the limits of each comparison.

The before-and-after bars on the public charts compare `da2a67f` with `8d93a88`. See the [earlier measurements](../../speed/public/README.md), [paired filter and decimal samples](paired.json), [paired streams](streams/paired.json) and [search rotation](search/wall.json). The [separate native comparison](../README.md#two-vela-builds) starts from `da2a67f`.

## Decimal and JSON changes

We alternated the same two Vela versions on the same inputs. These trials use a separate set of samples from the comparisons above. Each row shows median elapsed time. The last column counts pairs in which the new build took less time.

| Input | Before (ms) | After (ms) | Change | Quicker pairs |
| --- | ---: | ---: | ---: | ---: |
| [GSoC 2018](streams/paired.json) | 6.9217 | 7.5882 | +9.6% | 6/12 |
| [Canada](streams/paired.json) | 12.2860 | 12.4711 | +1.5% | 5/12 |
| [CITM catalog](streams/paired.json) | 3.6178 | 3.3629 | -7.0% | 8/12 |
| [Map coordinates](paired.json) | 23.3653 | 19.9983 | -14.4% | 4/8 |
| [Long decimals](paired.json) | 134.8844 | 142.3590 | +5.5% | 3/8 |

CITM took less time in 8 of 12 pairs. Long decimals took more time in 5 of 8. The GSoC and map coordinate medians moved in opposite directions, but each split its pairs evenly. GSoC contains no numbers, so it only tests the structural and string paths of the reader.

## Replay

Run these checks at the workspace root.

```sh
d=bench/results/v0.9-linux-churn/arrays/public
python3 -B bench/results/v0.9-linux-churn/search/replay.py "$d/search/wall.json"
python3 -B bench/results/v0.9-linux-churn/streams/replay.py --reports "$d/streams"
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
python3 -B tools/home_comparisons.py --check
```
