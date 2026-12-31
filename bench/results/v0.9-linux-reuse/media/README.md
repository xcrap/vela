# Decimal parsing and codecs on Linux x86-64

These elapsed times compare [self-hosted Vela `92961a5`](https://github.com/xcrap/vela/commit/92961a5cf7fa82770bcc06679d0399e846fb580d), Blood 0.0.24, Rust 1.101.0 and a specialist library. Each cell gives the median milliseconds for a whole process. Divide by the passes to obtain the per-pass values on the dashboard. The [raw report](results.json) includes every answer and both elapsed and CPU samples. [Replay the medians](replay.csv) with the command below.

| Input | Passes | Rounds | Vela | Blood | Rust | Library | Reference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| canada | 1 | 8 | 25.325 | 8.796 | 12.149 | 12.719 | fast_float |
| decimals | 1 | 4 | 198.439 | 93.008 | 281.356 | 139.851 | fast_float |
| jpeg | 10 | 8 | 794.322 | 595.944 | 589.616 | 598.160 | libjpeg-turbo |
| webp | 10 | 8 | 534.917 | 259.919 | 319.980 | 351.534 | libwebp |
| zlib-1 | 1 | 4 | 2805.691 | 1767.970 | 2193.719 | 2261.969 | libdeflate |
| zlib-6 | 1 | 4 | 5420.816 | 3691.851 | 4883.614 | 4983.667 | libdeflate |
| zlib-9 | 1 | 4 | 13330.121 | 7430.938 | 12621.094 | 12738.844 | libdeflate |
| inflate | 3 | 4 | 3737.596 | 1703.987 | 2002.951 | 2128.417 | libdeflate |

## Decimal checks

As in the previous build, the [decimal reader](../../../../packages/vela/bootstrap/core/decimal.vel) uses the quotient and remainder to round a value at the midpoint. The fast path for a 16-digit tail uses the narrower bounds of that multiplication. The [file reader](../../../homepage/media/floats.vel) validates short prefixes with bounded word reads. It accumulates full tail blocks before padding the last partial group. Other forms still use the full parser. An untimed audit printed the bits of every Vela result. Python agreed on each of the 611,126 values. Every timed program also checked the count, XOR and wrapping sum.

The [paired trials](../paired.json) include the previous Vela executable and the updated one. Both read the same files. We alternated the order and checked their full checksum output after every process.

## Repeat on one logical CPU

We ran the two builds again on logical CPU 0. The [repeat samples](pinned.json) use the same commands, eight alternating pairs per input, executable hashes and output checks as the [first run](../paired.json). Times are median milliseconds per process.

| Workload | Before | After | Change | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 14.844 | 18.279 | +23.1% | 3/8 |
| Long decimals | 162.412 | 148.086 | -8.8% | 5/8 |
| JSON filter | 83.940 | 84.064 | +0.1% | 5/8 |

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
d=bench/results/v0.9-linux-reuse/media
python3 -B bench/homepage/media/run.py replay --json "$d/results.json" | diff -u "$d/replay.csv" -
```
