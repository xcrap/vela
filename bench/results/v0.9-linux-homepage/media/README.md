# Media and decimal inputs on Linux

The [eight workloads](../../../homepage/media/README.md) compare four programs per row. **Vela and Rust use shared native libraries for the six codec rows.** Blood implements those codecs in its own language. The reference column runs upstream C or C++ drivers. The decimal rows use each language’s own parser, with Vela calling its compiler’s exact binary64 converter.

## Median elapsed milliseconds

Each value covers one process including startup, file reads, allocation, computation and checksum output. A pass handles a whole dataset or decodes one image. [Individual observations](results.json) include wall and child CPU nanoseconds. The wall medians here are separate from the strict CPU suites.

| Input | Passes | Rounds | Vela | Blood | Rust | Reference | Reference library |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Canada coordinates | 1 | 8 | 1000.34 | 10.06 | 14.42 | 14.34 | fast_float |
| Mixed long decimals | 1 | 4 | 6265.41 | 55.54 | 287.55 | 114.87 | fast_float |
| JPEG photo, 4:2:0 | 10 | 8 | 747.74 | 622.61 | 580.63 | 598.81 | libjpeg-turbo |
| Lossless WebP, VP8L | 10 | 8 | 487.44 | 235.74 | 321.29 | 407.83 | libwebp |
| Zlib level 1 | 1 | 4 | 3141.14 | 1174.90 | 2704.70 | 2519.55 | libdeflate |
| Zlib level 6 | 1 | 4 | 5776.15 | 3561.76 | 5931.47 | 4937.87 | libdeflate |
| Zlib level 9 | 1 | 4 | 13955.21 | 7157.42 | 13545.47 | 14036.97 | libdeflate |
| Inflate level 6 streams | 3 | 4 | 4091.35 | 1914.39 | 2484.69 | 2038.61 | libdeflate |

Blood had the lowest elapsed median on seven rows and produced smaller compressed streams at every level. The Rust driver using libjpeg-turbo had the lowest median for JPEG. Vela had the highest median on six rows. Its compiler’s decimal converter was especially slow on both input files. Differences between callers of the same library include driver, allocation and checksum costs.

## Compression and output checks

Each compression pass reads twelve Silesia members totaling 211,938,580 bytes. The table gives total encoded bytes. Vela, Rust and the C driver produced byte-identical streams for each level.

| Level | Blood | libdeflate |
| --- | ---: | ---: |
| 1 | 73,420,052 | 73,503,064 |
| 6 | 66,789,619 | 67,510,056 |
| 9 | 65,153,365 | 66,715,157 |

- Preflight decoded every compressed stream independently with Python’s zlib and checked all original bytes. Timed runs checked the compressed sizes. All inflate commands used the twelve libdeflate level 6 streams and checked the first pass’s output digest.
- The upstream generator provided a 3840 × 2160 photo and user interface. All four programs produced identical RGBA8 bytes for each image. Each command hashed the first decoded frame, including the lossy 4:2:0 JPEG at quality 85.
- All programs and Python agreed on the count, XOR and wrapping sum of binary64 bits for 111,126 coordinates and 500,000 mixed-precision values. Aggregate digests can miss individual differences.

## Reproduce

The [driver revision](https://github.com/xcrap/vela/commit/27a130b59fb4c3faebf08c0ad6077219f530d2a5) records the source used here. All four Vela tool hashes in the media manifest match the [kernel report](../kernels.json). This shared AMD EPYC 9V74 host ran each four-command round serially on one logical CPU. Each four-round cycle balanced position and predecessor. The sample sizes and host variation limit conclusions about small differences. The [build instructions](../../../homepage/media/README.md#run) and [input hashes](../../../homepage/media/sources.json) describe a fresh run.

To verify the recorded answers, orders, trial counts and medians without rebuilding, run these commands from the repository root.

```sh
d=bench/results/v0.9-linux-homepage/media
python3 -B bench/homepage/media/run.py replay --json "$d/results.json" | diff -u "$d/replay.csv" -
```
