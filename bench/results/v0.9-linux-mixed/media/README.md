# Decimal parsing and codecs on Linux x86-64

These elapsed times compare [self-hosted Vela `88fc43c`](https://github.com/xcrap/vela/commit/88fc43cc1ee0cc464bfe1e5e4c8a53099a055d4d), Blood 0.0.24, Rust 1.101.0 and a specialist library. Each cell gives the median milliseconds for a whole process. Divide by the passes to obtain the per-pass values on the dashboard. The [raw report](results.json) includes every answer and both elapsed and CPU samples. [Replay the medians](replay.csv) with the command below.

| Input | Passes | Rounds | Vela | Blood | Rust | Library | Reference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| canada | 1 | 8 | 15.515 | 6.927 | 9.718 | 11.195 | fast_float |
| decimals | 1 | 4 | 180.729 | 61.386 | 234.397 | 99.037 | fast_float |
| jpeg | 10 | 8 | 690.709 | 508.938 | 602.004 | 555.644 | libjpeg-turbo |
| webp | 10 | 8 | 548.799 | 217.895 | 347.016 | 340.415 | libwebp |
| zlib-1 | 1 | 4 | 2465.433 | 1497.445 | 2142.612 | 2334.682 | libdeflate |
| zlib-6 | 1 | 4 | 5281.936 | 4101.070 | 6183.738 | 5185.655 | libdeflate |
| zlib-9 | 1 | 4 | 12856.619 | 7527.155 | 14168.762 | 13976.451 | libdeflate |
| inflate | 3 | 4 | 4115.958 | 1970.541 | 2290.447 | 2047.125 | libdeflate |

## What changed

The [decimal reader](../../../../packages/vela/bootstrap/core/decimal.vel) checks digits in the input byte buffer. On Linux x86-64 the compiler emits SSE2 instructions for eligible groups of 8 to 16 digits. Longer fractions can use the exact remainder after division to decide how to round. The full parser still handles outliers. An untimed audit printed the bits of every Vela result. Python agreed on each of the 611,126 values. Every timed program also checked the count, XOR and wrapping sum.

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
d=bench/results/v0.9-linux-mixed/media
python3 -B bench/homepage/media/run.py replay --json "$d/results.json" | diff -u "$d/replay.csv" -
```
