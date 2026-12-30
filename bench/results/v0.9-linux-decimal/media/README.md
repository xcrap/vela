# Decimal parsing and codecs on Linux x86-64

These elapsed times compare [self-hosted Vela `4ccd5a5`](https://github.com/xcrap/vela/commit/4ccd5a5b58129d083d9a5cf8ec57a8e4241534d7), Blood 0.0.24, Rust 1.101.0 and a specialist library. Each cell gives the median milliseconds for a whole process. Divide by the passes to obtain the per-pass values on the dashboard. The [raw report](results.json) includes every answer and both elapsed and CPU samples. [Replay the medians](replay.csv) with the command below.

| Input | Passes | Rounds | Vela | Blood | Rust | Library | Reference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| canada | 1 | 8 | 32.698 | 6.353 | 10.824 | 8.712 | fast_float |
| decimals | 1 | 4 | 568.468 | 64.541 | 343.659 | 128.783 | fast_float |
| jpeg | 10 | 8 | 667.597 | 584.195 | 544.859 | 598.575 | libjpeg-turbo |
| webp | 10 | 8 | 476.697 | 225.521 | 336.983 | 285.549 | libwebp |
| zlib-1 | 1 | 4 | 2360.244 | 1578.073 | 2607.076 | 2363.170 | libdeflate |
| zlib-6 | 1 | 4 | 5468.337 | 3928.609 | 4842.718 | 5553.066 | libdeflate |
| zlib-9 | 1 | 4 | 13042.454 | 7511.379 | 13301.555 | 14010.054 | libdeflate |
| inflate | 3 | 4 | 3680.857 | 1839.740 | 2080.439 | 1813.697 | libdeflate |

## What changed

The [decimal reader](../../../../packages/vela/bootstrap/core/decimal.vel) converts short fixed-point inputs with integer checks on the rounding error. It estimates the significand from a prefix for longer inputs and compares ambiguous values with the exact midpoint. The original multiprecision path handles the remaining cases. The driver validates the file as text once and gives the reader offsets into that text. An untimed audit printed the bits of every Vela result. Python agreed on each of the 611,126 values. Every timed program also checked the count, XOR and wrapping sum.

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
d=bench/results/v0.9-linux-decimal/media
python3 -B bench/homepage/media/run.py replay --json "$d/results.json" | diff -u "$d/replay.csv" -
```
