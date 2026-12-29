# Vela 0.8.0-rc.4 on Linux x86-64

Both runs used stage 2 from `b733360651eed5cda97d77b919e42b413c26b520`. The two passes agreed with the reference answers for all 819 kernel checks, 84 app inputs per language and 41 pinned checksums. The timed answers matched too.

**Remainder moved from inconclusive to a strict win against both rivals in both runs.** Vela took 4.370 and 4.261 ms. Blood took 8.162 and 7.607 ms, and Rust took 7.757 and 7.639 ms. In [RC3](../v0.8-linux-rc3/README.md), Vela took 7.655 and 7.670 ms on the same inputs. That comparison across snapshots includes machine variation.

**The strict suites still missed the project goal.** Vela won against both rivals on 10 of 13 kernels in each run, up from nine in RC3. Hailstone beat Rust twice and was inconclusive against Blood. Structs and Smooth were inconclusive against both.

Across six apps, Vela won against both rivals on three in A and four in B. Textstat, Ledger and Manifest won twice. Ledger took 4.920 and 5.406 ms. Tokens beat Rust twice and Blood in B. Balance beat Rust in A, down from wins over both rivals on both RC3 runs. The remaining comparisons were inconclusive, including all four for Expenses. Neither strict suite recorded a confirmed loss.

Among the 41 elapsed-time workloads, Vela had the lowest median on **26 in A, 24 in B and 22 in both**, down from 26 repeated leads in RC3. UTF-8 validation (1.476 and 2.172 ms) and Particles (16.771 and 19.441 ms) led both rivals twice. Three workloads trailed both rivals twice, `bitset_and`, `f64_parse_and_fmt` and `sha256_16mb`. Additional deficits against both occurred on `bytes_eq` and `ast_enum_fold` in A, and `vec_sum_i64`, `arena_alloc_20k`, `service_dispatch` and `zstd_decompress` in B.

**The app and 41-workload executables are identical to RC3.** All three languages produced matching executable hashes across both snapshots. The Vela worker’s assembly hash changed. A line comparison of the two assembly files found only 346 renumbered GCC labels (`.LFB`, `.LFE`, `.LFSB`). The different verdicts on these suites reflect timing variation with the same binaries on a shared machine. The kernel executable changed.

[Kernels](#strict-kernel-cpu) · [Apps](#strict-app-cpu) · [All 41 workloads](#descriptive-elapsed) · [Method](#method) · [Replay](#host-and-replay)

## Summary

The first two result columns show wins / inconclusive / losses for CPU comparisons and lower / equal / higher medians for elapsed time. The final column counts workloads where Vela led both languages twice.

| Suite and samples | vs Blood | vs Rust | Ahead of both | Ahead in both runs |
| --- | ---: | ---: | ---: | ---: |
| Strict kernel CPU [A](kernels-a.json) | 10 / 3 / 0 | 11 / 2 / 0 | 10/13 | 10/13 |
| Strict kernel CPU [B](kernels-b.json) | 10 / 3 / 0 | 11 / 2 / 0 | 10/13 | 10/13 |
| Strict app CPU [A](apps-a.json) | 3 / 3 / 0 | 5 / 1 / 0 | 3/6 | 3/6 |
| Strict app CPU [B](apps-b.json) | 4 / 2 / 0 | 4 / 2 / 0 | 4/6 | 3/6 |
| Descriptive elapsed [A](full-a.json) | 30 / 0 / 11 | 32 / 0 / 9 | 26/41 | 22/41 |
| Descriptive elapsed [B](full-b.json) | 27 / 0 / 14 | 31 / 0 / 10 | 24/41 | 22/41 |

## Changes from the RC3 snapshot

Each cell shows Vela’s two medians in milliseconds. These snapshots ran in separate sessions on a shared Cloud host. The strict tests compare languages within each run.

| Workload | Clock | RC3 A / B | RC4 A / B |
| --- | --- | ---: | ---: |
| `remainder` | Thread CPU | 7.6550 / 7.6696 | 4.3704 / 4.2608 |
| `bytes_eq` | Elapsed | 1.3175 / 0.8042 | 0.9355 / 0.7774 |
| `sha256_16mb` | Elapsed | 14.5433 / 14.4363 | 14.1828 / 21.0450 |
| `hex_decode` | Elapsed | 0.4520 / 0.5062 | 0.4888 / 0.6110 |
| `arena_alloc_20k` | Elapsed | 0.5264 / 0.5568 | 0.5304 / 0.6072 |
| `service_dispatch` | Elapsed | 9.8462 / 8.9372 | 9.4068 / 12.3067 |
| `f64_parse_and_fmt` | Elapsed | 9.6026 / 9.1788 | 9.0053 / 9.9990 |
| `balance` | Child CPU | 20.2010 / 19.8415 | 21.0130 / 23.1360 |
| `closure_hof_chain` | Elapsed | 0.8397 / 0.7316 | 0.8437 / 1.0447 |
| `zstd_decompress` | Elapsed | 6.8852 / 6.8474 | 6.5030 / 9.8067 |
| `u64_to_str` | Elapsed | 50.7188 / 39.7015 | 40.9743 / 40.6787 |
| `utf8_validate_16mb` | Elapsed | 1.2888 / 1.4871 | 1.4762 / 2.1723 |
| `particles` | Elapsed | 15.9216 / 15.9250 | 16.7708 / 19.4413 |
| `ledger` | Child CPU | 4.7180 / 4.7320 | 4.9200 / 5.4060 |
| `expenses` | Child CPU | 19.6680 / 17.3155 | 16.5110 / 16.9490 |
| `tokens` | Child CPU | 1.9700 / 1.7275 | 1.7435 / 1.7460 |
| `hailstone` | Thread CPU | 3.1403 / 3.0696 | 3.2797 / 3.1469 |
| `smooth` | Thread CPU | 3.4451 / 3.5364 | 3.5521 / 3.4870 |
| `structs` | Thread CPU | 4.5599 / 4.5138 | 4.7070 / 4.7069 |

## Strict kernel CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/26.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `fib` | A | 0.27298 | 3.09943 | 3.06550 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.27405 | 3.16327 | 3.19368 | win · 1.19e-07 | win · 1.19e-07 |
| `lcg` | A | 0.09729 | 0.76680 | 0.77267 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.09510 | 0.75860 | 0.81103 | win · 1.19e-07 | win · 1.19e-07 |
| `remainder` | A | 4.37042 | 8.16231 | 7.75682 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 4.26077 | 7.60689 | 7.63868 | win · 1.19e-07 | win · 1.19e-07 |
| `hailstone` | A | 3.27967 | 3.13645 | 3.97984 | inconclusive · 0.307 | win · 2.98e-06 |
|  | B | 3.14694 | 3.07647 | 3.94658 | inconclusive · 0.307 | win · 3.59e-05 |
| `strings` | A | 1.49150 | 2.51037 | 3.60174 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.43600 | 2.53203 | 3.71426 | win · 1.19e-07 | win · 1.19e-07 |
| `structs` | A | 4.70696 | 4.77412 | 4.84749 | inconclusive · 0.307 | inconclusive · 1 |
|  | B | 4.70691 | 4.66471 | 4.96314 | inconclusive · 0.839 | inconclusive · 0.307 |
| `heap` | A | 1.73088 | 3.43552 | 3.38153 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.70863 | 3.35231 | 3.30783 | win · 1.19e-07 | win · 1.19e-07 |
| `modules` | A | 0.03578 | 1.18808 | 1.15085 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.03564 | 1.17242 | 1.08662 | win · 1.19e-07 | win · 1.19e-07 |
| `signed` | A | 2.12466 | 2.96985 | 2.96386 | win · 2.98e-06 | win · 2.98e-06 |
|  | B | 2.14161 | 3.09666 | 2.99398 | win · 1.19e-07 | win · 2.98e-06 |
| `smooth` | A | 3.55214 | 3.62603 | 3.50016 | inconclusive · 0.152 | inconclusive · 0.839 |
|  | B | 3.48701 | 3.49926 | 3.48634 | inconclusive · 0.839 | inconclusive · 0.541 |
| `window` | A | 2.26301 | 3.23179 | 3.21009 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 2.22469 | 3.22368 | 3.10248 | win · 1.19e-07 | win · 1.19e-07 |
| `counts` | A | 1.95806 | 4.42576 | 3.18840 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.94866 | 4.24256 | 3.29546 | win · 2.98e-06 | win · 2.98e-06 |
| `packets` | A | 0.84570 | 1.84070 | 1.88966 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.88109 | 1.80670 | 1.81177 | win · 1.19e-07 | win · 1.19e-07 |

## Strict app CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/24.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `textstat` | A | 5.26900 | 8.75750 | 8.57900 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 5.14950 | 9.15750 | 8.45000 | win · 1.86e-09 | win · 1.86e-09 |
| `ledger` | A | 4.92000 | 6.20950 | 6.10700 | win · 0.00143 | win · 0.000325 |
|  | B | 5.40600 | 7.73400 | 8.23300 | win · 8.43e-06 | win · 8.43e-06 |
| `manifest` | A | 2.26200 | 3.57900 | 3.34100 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 2.39900 | 3.58900 | 3.31750 | win · 5.95e-05 | win · 8.43e-06 |
| `balance` | A | 21.01300 | 22.29500 | 22.75400 | inconclusive · 0.0428 | win · 5.95e-05 |
|  | B | 23.13600 | 24.04050 | 26.18050 | inconclusive · 0.2 | inconclusive · 0.0428 |
| `tokens` | A | 1.74350 | 1.95300 | 2.11500 | inconclusive · 0.0161 | win · 8.43e-06 |
|  | B | 1.74600 | 1.87650 | 2.10650 | win · 0.00143 | win · 8.43e-06 |
| `expenses` | A | 16.51100 | 17.74000 | 18.19300 | inconclusive · 0.2 | inconclusive · 0.00522 |
|  | B | 16.94900 | 16.89650 | 18.21050 | inconclusive · 0.585 | inconclusive · 0.0987 |

## Descriptive elapsed

Elapsed times are medians in milliseconds. Lower, equal and higher compare Vela with the indicated rival using unrounded medians.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | A | 1.61447 | 1.67599 | 1.78733 | lower | lower |
|  | B | 1.60306 | 1.49443 | 1.50222 | higher | higher |
| `bytes_eq` | A | 0.93545 | 0.80272 | 0.72087 | higher | higher |
|  | B | 0.77741 | 0.81057 | 0.77256 | lower | higher |
| `str_split_lines` | A | 1.14120 | 1.73436 | 1.53310 | lower | lower |
|  | B | 1.18140 | 1.52511 | 1.37058 | lower | lower |
| `u64_to_str` | A | 40.97426 | 64.28844 | 63.00075 | lower | lower |
|  | B | 40.67874 | 66.79602 | 64.61981 | lower | lower |
| `str_to_u64` | A | 2.89358 | 2.36639 | 5.12394 | higher | lower |
|  | B | 2.77434 | 2.24507 | 4.95405 | higher | lower |
| `hex_encode` | A | 0.47929 | 0.41530 | 0.73061 | higher | lower |
|  | B | 0.53513 | 0.42814 | 0.60934 | higher | lower |
| `hex_decode` | A | 0.48883 | 0.53604 | 1.01641 | lower | lower |
|  | B | 0.61097 | 0.54226 | 0.87905 | higher | lower |
| `json_parse` | A | 2.87769 | 4.27289 | 21.38510 | lower | lower |
|  | B | 4.14917 | 4.15418 | 24.64810 | lower | lower |
| `blake3_16mb` | A | 3.50746 | 5.52586 | 3.69647 | lower | lower |
|  | B | 3.94433 | 6.37186 | 3.42672 | lower | higher |
| `arena_alloc_20k` | A | 0.53043 | 0.49349 | 0.58802 | higher | lower |
|  | B | 0.60717 | 0.55292 | 0.60026 | higher | higher |
| `interner_100k` | A | 1.68106 | 1.67855 | 10.82308 | higher | lower |
|  | B | 1.54992 | 1.56943 | 11.37398 | lower | lower |
| `bitset_and` | A | 0.26500 | 0.21365 | 0.19066 | higher | higher |
|  | B | 0.32372 | 0.23518 | 0.27775 | higher | higher |
| `map_u64_lookup` | A | 0.16400 | 0.90196 | 1.24152 | lower | lower |
|  | B | 0.18523 | 0.82255 | 1.32003 | lower | lower |
| `map_str_insert` | A | 4.45089 | 4.57679 | 13.74983 | lower | lower |
|  | B | 4.74786 | 4.93217 | 14.11220 | lower | lower |
| `diff_10k` | A | 3.92291 | 5.16048 | 6.78663 | lower | lower |
|  | B | 3.97731 | 5.49499 | 6.70120 | lower | lower |
| `str_push` | A | 0.06049 | 1.22273 | 0.79360 | lower | lower |
|  | B | 0.05772 | 1.22601 | 0.77277 | lower | lower |
| `map_count_words` | A | 9.39729 | 13.94166 | 16.34212 | lower | lower |
|  | B | 8.98784 | 14.64173 | 16.35291 | lower | lower |
| `vec_sort_str` | A | 1.47115 | 3.76530 | 4.24902 | lower | lower |
|  | B | 1.24201 | 3.74164 | 4.03667 | lower | lower |
| `str_join` | A | 18.74867 | 24.36875 | 20.94645 | lower | lower |
|  | B | 18.99473 | 22.44665 | 20.17542 | lower | lower |
| `vec_sort_u64` | A | 1.54526 | 1.85355 | 4.42546 | lower | lower |
|  | B | 1.53352 | 1.73821 | 4.32379 | lower | lower |
| `bytes_push` | A | 0.40539 | 2.42342 | 4.14819 | lower | lower |
|  | B | 0.30978 | 2.68206 | 4.22276 | lower | lower |
| `map_insert_u64` | A | 23.64544 | 38.07294 | 133.72826 | lower | lower |
|  | B | 24.50456 | 39.81991 | 136.05059 | lower | lower |
| `vec_index_write` | A | 0.00264 | 1.29240 | 1.37107 | lower | lower |
|  | B | 0.00265 | 1.31914 | 1.51974 | lower | lower |
| `vec_push_pop` | A | 6.06360 | 7.68544 | 21.78570 | lower | lower |
|  | B | 7.47611 | 8.90436 | 23.01528 | lower | lower |
| `vec_push` | A | 4.10022 | 4.02823 | 17.82401 | higher | lower |
|  | B | 4.85923 | 4.43817 | 19.78593 | higher | lower |
| `heapsort` | A | 171.21037 | 185.84530 | 149.85978 | lower | higher |
|  | B | 181.29295 | 187.67086 | 139.27408 | lower | higher |
| `nbody` | A | 124.57068 | 102.06884 | 142.45427 | higher | lower |
|  | B | 139.02665 | 124.02675 | 149.14625 | higher | lower |
| `particles` | A | 16.77075 | 137.71180 | 128.44805 | lower | lower |
|  | B | 19.44128 | 182.58365 | 158.49616 | lower | lower |
| `hashmap` | A | 12.64225 | 26.49930 | 27.01604 | lower | lower |
|  | B | 12.99579 | 32.28887 | 37.32738 | lower | lower |
| `ast_enum_fold` | A | 6.31694 | 6.24043 | 6.28775 | higher | higher |
|  | B | 8.75813 | 7.85615 | 9.01357 | higher | lower |
| `closure_hof_chain` | A | 0.84374 | 1.64913 | 1.72845 | lower | lower |
|  | B | 1.04475 | 2.27810 | 2.05644 | lower | lower |
| `fails_propagate` | A | 1.80657 | 4.52221 | 5.95073 | lower | lower |
|  | B | 2.09968 | 4.78787 | 5.88731 | lower | lower |
| `service_dispatch` | A | 9.40681 | 9.49374 | 9.34547 | lower | higher |
|  | B | 12.30675 | 11.14868 | 9.29875 | higher | higher |
| `alloc_churn_mixed` | A | 33.09082 | 40.80569 | 35.88036 | lower | lower |
|  | B | 38.86746 | 52.22893 | 49.09989 | lower | lower |
| `nested_map_vec_mut` | A | 8.08514 | 11.48841 | 7.98104 | lower | higher |
|  | B | 11.02766 | 15.41049 | 11.81476 | lower | lower |
| `bytes_find_any` | A | 20.21009 | 20.35944 | 24.46910 | lower | lower |
|  | B | 24.43628 | 27.72208 | 30.71268 | lower | lower |
| `utf8_validate_16mb` | A | 1.47620 | 2.11252 | 1.80838 | lower | lower |
|  | B | 2.17233 | 3.55973 | 2.96004 | lower | lower |
| `f64_parse_and_fmt` | A | 9.00528 | 6.66623 | 8.78090 | higher | higher |
|  | B | 9.99900 | 7.99631 | 9.30022 | higher | higher |
| `wire_varint_codec` | A | 17.64938 | 19.25116 | 22.45598 | lower | lower |
|  | B | 23.84064 | 23.43072 | 24.49735 | higher | lower |
| `zstd_decompress` | A | 6.50295 | 6.70148 | 6.28088 | lower | higher |
|  | B | 9.80667 | 9.24777 | 8.39063 | higher | higher |
| `sha256_16mb` | A | 14.18276 | 14.03692 | 13.84240 | higher | higher |
|  | B | 21.04500 | 18.75531 | 20.75675 | higher | higher |

## Method

The strict CPU rule requires Vela to beat both rivals on every workload by at least 3% in median CPU time with a corrected two-sided sign test on paired observations. An inconclusive comparison misses that rule. A strict miss exits with code 2 and still saves the samples.

- The 13 kernels use 819 independent C reference checks and 24 rounds of thread CPU time per call. Each of the six possible language orders occurs four times. The independent replay checks seeds, step counts, call counts and answers.
- The six applications use 84 checks per language. Timed runs include startup and use the child’s user plus system CPU. Each language order occurs five times. All three builds and runs use the same affinity on CPU 2. Tokens reads 1,009 synthetic entries. Expenses verifies the imported rows outside the clock.
- The [41 pinned workloads](../../upstream/full/README.md) use the median of six process medians, one process per language per order and five calls per process. Timings exclude fixture generation and process startup. All checksums must match. These results include runtime and library choices such as BLAKE3, Zstandard, OpenSSL and decimal formatting.

## Implementation and verification

The [x86-64 backend](../../../packages/vela/src/x86.rs) recognizes unsigned remainder updates in which the divisor can be calculated independently of the loop-carried numerator. On the narrow path it can start a divide for the reciprocal before the numerator is available. The [helper](../../../packages/vela/src/x86/prelude.h) computes `m = ceil(2^64 / b)` modulo 2⁶⁴, then takes the high 64 bits of `low64(a * m) * b`. When both inputs fit in 32 bits and `b > 0`, the rounding error multiplied by `a` is less than 2⁶⁴. The high word therefore gives `a % b`. The usual zero guard runs first. Wide inputs retain full-width remainder.

The [arithmetic test](../../../packages/vela/tests/x86_arith.py) checks 1,514 outputs against scalar arithmetic, including a divisor tied to the previous result. It also checks the error location when the divisor becomes zero. See the [RC4 compiler notes](../../../docs/0.8-rc4.md) for the bootstrap and native checks.

The replay compares each report with [RC3](../v0.8-linux-rc3/README.md). It checks kernel seeds, steps and answers, application fixtures, outputs and rival binaries, and the pinned upstream revision, checksums and rival workers. The workload sources, Zstandard decoder and toolchain settings stayed fixed. The compiler changes are recorded separately from the workloads.

[Earlier optimizations](../v0.8-linux-rc3/README.md#implementation-and-verification) remain active. Recurrence rewrites can combine steps and remove overwritten stores. Only the last 4,096 of four million writes affect `vec_index_write`. Timings include the effects of those rewrites.

## Host and replay

These runs used a native Intel Xeon Platinum 8573C with a four-CPU quota. Stage 2 generated GNU C and GCC 14.2 produced x86-64 code with `-O3 -march=native -ffp-contract=off`. Rust 1.101.0 used optimized builds with `target-cpu=native`. Blood 0.0.24 used `--release --opt 3` and `BLOOD_CPU=native`. The applications linked SQLite 3.46.1. Python used SQLite 3.53.1 for fixture creation and verification.

Reproduce the tables from the six raw reports and check the previous workload inputs from the checkout root.

```sh
python3 -B bench/results/v0.8-linux-rc4/replay.py --check
```

For fresh runs, follow the [Linux setup](../../README.md#native-linux-x86-64) and choose unused JSON paths. Both passes used `VELA_STAGE=2`. A used `./vela verify --json .build/candidate.json` and B used `./vela bench --strict`. Each kernel comparison was followed by `taskset -c 2 python3 -B apps/bench.py --three-way --strict` and then `python3 -B bench/upstream/full/run.py`, saving each report separately with `--json`. All timing suites ran serially.
