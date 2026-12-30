# Decimal parsing and codecs on Linux x86-64

These elapsed times compare [self-hosted Vela `0c3a7cf`](https://github.com/xcrap/vela/commit/0c3a7cf89b8ca84ef35ba3534d1d584842dfd364), Blood 0.0.24, Rust 1.101.0 and a specialist library. Each cell gives the median milliseconds for a whole process. Divide by the passes to obtain the per-pass values on the dashboard. The [raw report](results.json) includes every answer and both elapsed and CPU samples. [Replay the medians](replay.csv) with the command below.

| Input | Passes | Rounds | Vela | Blood | Rust | Library | Reference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| canada | 1 | 8 | 17.676 | 5.601 | 9.993 | 7.806 | fast_float |
| decimals | 1 | 4 | 370.570 | 54.892 | 264.839 | 95.344 | fast_float |
| jpeg | 10 | 8 | 708.518 | 534.417 | 554.292 | 572.651 | libjpeg-turbo |
| webp | 10 | 8 | 443.846 | 226.449 | 315.245 | 316.177 | libwebp |
| zlib-1 | 1 | 4 | 2944.066 | 1316.989 | 2555.705 | 2555.956 | libdeflate |
| zlib-6 | 1 | 4 | 5165.645 | 3490.150 | 4922.916 | 5126.451 | libdeflate |
| zlib-9 | 1 | 4 | 13494.613 | 7243.462 | 13331.895 | 13283.859 | libdeflate |
| inflate | 3 | 4 | 4131.973 | 2224.972 | 2525.336 | 2599.418 | libdeflate |

## What changed

The [decimal reader](../../../../packages/vela/bootstrap/core/decimal.vel) checks digits directly in the input byte buffer. It collects up to 19 digits and compares up to five more blocks of 16 digits with the exact rounding midpoint when needed. Longer or ambiguous inputs can still use the full text parser. An untimed audit printed the bits of every Vela result. Python agreed on each of the 611,126 values. Every timed program also checked the count, XOR and wrapping sum.

The [paired trials](../paired.json) include the previous Vela executable and the updated one. Both read the same files. We alternated the order and checked their full checksum output after every process.

## Codec checks

Vela and Rust use the same C libraries through native adapters. These six cases measure integration costs and library work together. Blood uses its own implementations. All four JPEG and WebP commands produced the same 3840 × 2160 RGBA8 bytes. The compression checks decoded all 144 outputs and compared them to the original 211,938,580 bytes per pass.

| Zlib level | Blood bytes | libdeflate bytes |
| --- | ---: | ---: |
| 1 | 73,420,052 | 73,503,064 |
| 6 | 66,789,619 | 67,510,056 |
| 9 | 65,153,365 | 66,715,157 |

## Reproduce

See the [build instructions](../../../homepage/media/README.md) and [input hashes](../../../homepage/media/sources.json). Use this report’s revision to replay the source checks. Order rotates in groups of four and all commands in one round share one logical CPU. Each image process decodes ten times. Each inflate process reads the same twelve compressed streams and runs three passes.

```sh
d=bench/results/v0.9-linux-simd/media
python3 -B bench/homepage/media/run.py replay --json "$d/results.json" | diff -u "$d/replay.csv" -
```
