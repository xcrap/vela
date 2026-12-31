# Decimal parsing and codecs on Linux x86-64

These elapsed times compare [self-hosted Vela `cddfc5b`](https://github.com/xcrap/vela/commit/cddfc5b93ce9a04da04bb831ca624c41af1c3b89), Blood 0.0.24, Rust 1.101.0 and a specialist library. Each cell gives the median milliseconds for a whole process. Divide by the passes to obtain the per-pass values on the dashboard. The [raw report](results.json) includes every answer and both elapsed and CPU samples. [Replay the medians](replay.csv) with the command below.

| Input | Passes | Rounds | Vela | Blood | Rust | Library | Reference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| canada | 1 | 8 | 14.182 | 5.911 | 9.427 | 8.569 | fast_float |
| decimals | 1 | 4 | 162.986 | 65.998 | 272.390 | 102.104 | fast_float |
| jpeg | 10 | 8 | 722.056 | 531.646 | 550.991 | 492.156 | libjpeg-turbo |
| webp | 10 | 8 | 505.241 | 218.106 | 318.594 | 293.189 | libwebp |
| zlib-1 | 1 | 4 | 2580.512 | 1669.765 | 2036.295 | 2288.280 | libdeflate |
| zlib-6 | 1 | 4 | 5127.702 | 3340.747 | 5213.707 | 4576.075 | libdeflate |
| zlib-9 | 1 | 4 | 12283.113 | 6253.109 | 12492.935 | 12454.417 | libdeflate |
| inflate | 3 | 4 | 3709.734 | 1696.652 | 1971.010 | 2301.239 | libdeflate |

## Decimal checks

As in the previous build, the [decimal reader](../../../../packages/vela/bootstrap/core/decimal.vel) uses the quotient and remainder to round a value at the midpoint. The fast path for a 16-digit tail uses the narrower bounds of that multiplication. The [file reader](../../../homepage/media/floats.vel) validates short prefixes with bounded word reads. It accumulates full tail blocks before padding the last partial group. Other forms still use the full parser. An untimed audit printed the bits of every Vela result. Python agreed on each of the 611,126 values. Every timed program also checked the count, XOR and wrapping sum.

The [paired trials](../paired.json) include the previous Vela executable and the updated one. Both read the same files. We alternated the order and checked their full checksum output after every process.

## Repeat on one logical CPU

We ran the two builds again on logical CPU 0. The [repeat samples](pinned.json) use the same commands, eight alternating pairs per input, executable hashes and output checks as the [first run](../paired.json). Times are median milliseconds per process.

| Workload | Before | After | Change | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 16.100 | 18.159 | +12.8% | 3/8 |
| Long decimals | 182.637 | 195.095 | +6.8% | 4/8 |
| JSON filter | 85.269 | 104.885 | +23.0% | 2/8 |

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
d=bench/results/v0.9-linux-inline/media
python3 -B bench/homepage/media/run.py replay --json "$d/results.json" | diff -u "$d/replay.csv" -
```
