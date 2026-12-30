# Decimal parsing and codecs on Linux x86-64

These elapsed times compare [self-hosted Vela `2e03dd4`](https://github.com/xcrap/vela/commit/2e03dd48ebf75a394c26dd79f82f022913011683), Blood 0.0.24, Rust 1.101.0 and a specialist library. Each cell gives the median milliseconds for a whole process. Divide by the passes to obtain the per-pass values on the dashboard. The [raw report](results.json) includes every answer and both elapsed and CPU samples. [Replay the medians](replay.csv) with the command below.

| Input | Passes | Rounds | Vela | Blood | Rust | Library | Reference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| canada | 1 | 8 | 23.707 | 14.514 | 15.587 | 16.759 | fast_float |
| decimals | 1 | 4 | 285.027 | 72.276 | 336.048 | 143.014 | fast_float |
| jpeg | 10 | 8 | 676.134 | 571.811 | 642.918 | 602.061 | libjpeg-turbo |
| webp | 10 | 8 | 549.438 | 273.471 | 421.597 | 355.426 | libwebp |
| zlib-1 | 1 | 4 | 2794.603 | 1347.215 | 2220.386 | 2031.486 | libdeflate |
| zlib-6 | 1 | 4 | 4644.941 | 3677.075 | 4617.834 | 4322.406 | libdeflate |
| zlib-9 | 1 | 4 | 12484.671 | 6521.915 | 13018.774 | 11512.385 | libdeflate |
| inflate | 3 | 4 | 3656.902 | 1559.730 | 2230.290 | 2260.030 | libdeflate |

## Decimal checks

The decimal conversion algorithm is unchanged from the previous report. The [decimal reader](../../../../packages/vela/bootstrap/core/decimal.vel) checks digits in the input byte buffer. On Linux x86-64 the compiler emits SSE2 instructions for eligible groups of 8 to 16 digits. Longer fractions can use the exact remainder after division to decide how to round. The full parser still handles outliers. An untimed audit printed the bits of every Vela result. Python agreed on each of the 611,126 values. Every timed program also checked the count, XOR and wrapping sum.

The [paired trials](../paired.json) include the previous Vela executable and the updated one. Both read the same files. We alternated the order and checked their full checksum output after every process.

## Repeat on one logical CPU

We ran the two builds again on logical CPU 0. The [repeat samples](pinned.json) use the same commands, eight alternating pairs per input, executable hashes and output checks as the [first run](../paired.json). Times are median milliseconds per process.

| Workload | Before | After | Change | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 17.026 | 20.300 | +19.2% | 3/8 |
| Long decimals | 160.575 | 202.598 | +26.2% | 2/8 |
| JSON filter | 58.810 | 57.317 | -2.5% | 5/8 |

To reproduce the repeat, follow the [paired build instructions](../README.md#reproduce). Prefix the command for `bench/homepage/paired.py` with `taskset -c 0` and choose a new JSON path. To verify both archived reports and the dashboard, run `python3 -B tools/home_comparisons.py --check`.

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
d=bench/results/v0.9-linux-vectors/media
python3 -B bench/homepage/media/run.py replay --json "$d/results.json" | diff -u "$d/replay.csv" -
```
