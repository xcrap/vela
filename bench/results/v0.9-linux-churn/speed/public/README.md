# Public benchmark rerun

The [seven interactive charts](https://xcrap.github.io/vela/benchmarks/) compare [Vela `da2a67f`](https://github.com/xcrap/vela/commit/da2a67fde261fc32cf46f2562a6448787a24db4f), Blood 0.0.24, Rust 1.101.0 and specialist tools on the same Linux x86-64 host. The [nine native suites](../README.md) include a separate strict CPU comparison.

Values are medians in milliseconds, except for the three gzip sizes in bytes. Lower is better. Each row links to the recorded samples or sizes. The JSON filter and column sum appear twice to show the two specialist tools, using the same samples for Vela, Blood and Rust.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 150.5849 | 215.5606 | 54.4678 | ripgrep 102.8670, GNU grep 198.4877 |
| [Source code](search/wall.json) | ms | 124.3666 | 170.1224 | 56.3496 | ripgrep 87.4571 |
| [Whole folder](search/wall.json) | ms | 137.5177 | 78.1013 | 76.6461 | ripgrep 130.1469 |
| [JSON filter · jq](search/wall.json) | ms | 82.4986 | 41.3825 | 44.9641 | jq 634.6430 |
| [JSON filter · jaq](search/wall.json) | ms | 82.4986 | 41.3825 | 44.9641 | jaq 683.6126 |
| [Column sum · gawk](search/wall.json) | ms | 63.0763 | 47.6101 | 46.8797 | gawk 154.5682 |
| [Column sum · mawk](search/wall.json) | ms | 63.0763 | 47.6101 | 46.8797 | mawk 138.7675 |
| [GSoC 2018](streams/wall.json) | ms | 7.2776 | 8.6348 | 6.6281 | simdjson 7.6823 |
| [Canada](streams/wall.json) | ms | 10.4933 | 8.1666 | 2.7851 | simdjson 4.4374 |
| [CITM catalog](streams/wall.json) | ms | 3.3328 | 2.5628 | 1.5362 | simdjson 1.7241 |
| [Zlib Level 1](media/results.json) | ms | 1763.2278 | 1817.5392 | 1097.6345 | libdeflate 1858.0988 |
| [Zlib Level 6](media/results.json) | ms | 4368.8989 | 4286.7821 | 2851.7210 | libdeflate 4339.2184 |
| [Zlib Level 9](media/results.json) | ms | 12539.7036 | 12854.8640 | 6629.5350 | libdeflate 14446.0758 |
| [Zlib Decompress](media/results.json) | ms | 1056.0451 | 722.2247 | 611.9606 | libdeflate 618.0550 |
| [Map coordinates](media/results.json) | ms | 14.9831 | 10.7232 | 7.6610 | fast_float 9.8288 |
| [Long decimals](media/results.json) | ms | 172.1886 | 311.9357 | 66.0072 | fast_float 117.4254 |
| [JPEG](media/results.json) | ms | 68.3487 | 49.1482 | 51.6642 | libjpeg-turbo 46.2351 |
| [Lossless WebP](media/results.json) | ms | 45.1192 | 32.8152 | 24.5941 | libwebp 30.1428 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

Search includes file reads and output. Streaming JSON times are per complete traversal. Image and compression workers for Vela and Rust use the libraries named in the chart. The Wasm module links Vela’s scalar code with a Rust provider. The [benchmark guide](../../../../homepage/README.md) gives inputs, build commands and the limits of each comparison.

The before-and-after bars on the public charts compare `2459f8c` with `da2a67f`. See the [earlier measurements](../../README.md), [paired filter and decimal samples](paired.json), [paired streams](streams/paired.json) and [search rotation](search/wall.json). The [separate native comparison](../README.md#two-vela-builds) starts from `cede0ae`.

Run these checks at the workspace root.

```sh
d=bench/results/v0.9-linux-churn/speed/public
python3 -B bench/results/v0.9-linux-churn/search/replay.py "$d/search/wall.json"
python3 -B bench/results/v0.9-linux-churn/streams/replay.py --reports "$d/streams"
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
python3 -B tools/home_comparisons.py --check
```
