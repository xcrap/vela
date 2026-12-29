# Vela 0.8.0-rc.3 on Linux x86-64

Both runs used stage 2 from `305f611a50360a966b18b12b85c069b5a26ee2dc`. All 819 kernel checks, 84 app inputs per language, 41 pinned checksums and timed answers matched on both passes.

**Hex decoding and arena allocation led both rivals twice.** Both had trailed Blood and Rust twice in [RC2](../v0.8-linux-rc2/README.md). Hex decoding took 0.452 and 0.506 ms. Arena allocation took 0.526 and 0.557 ms. UTF-8 validation and Particles also had lower medians than both rivals twice. Ledger earned strict CPU wins over both languages twice.

**Neither strict CPU suite passed.** Vela won against both rivals on 9 of 13 kernels and 4 of 6 apps in each run. No strict comparison showed a confirmed loss. Hailstone and Tokens beat Rust twice and were inconclusive against Blood. Remainder, Structs, Smooth and Expenses were inconclusive against both. Compared with RC2, Balance gained a repeated win over Blood and Tokens lost one.

Across the 41 elapsed comparisons, Vela had the lowest median on **29 workloads in A, 27 in B and 26 in both**, up from 23 repeated leads in RC2. Four rows trailed both rivals twice, `bytes_eq`, `f64_parse_and_fmt`, `zstd_decompress` and `sha256_16mb`. Other deficits against both occurred on `bitset_and` in A and `vec_sum_i64` in B. Service dispatch finished behind Rust in A and ahead of both rivals in B. These are descriptive results from a shared machine.

[Kernels](#strict-kernel-cpu) · [Apps](#strict-app-cpu) · [All 41 workloads](#descriptive-elapsed) · [Method](#method) · [Replay](#host-and-replay)

## Summary

The first two result columns show wins / inconclusive / losses for CPU comparisons and lower / equal / higher medians for elapsed time. The final column counts workloads where Vela led both languages twice.

| Suite and samples | vs Blood | vs Rust | Ahead of both | Ahead in both runs |
| --- | ---: | ---: | ---: | ---: |
| Strict kernel CPU [A](kernels-a.json) | 9 / 4 / 0 | 10 / 3 / 0 | 9/13 | 9/13 |
| Strict kernel CPU [B](kernels-b.json) | 9 / 4 / 0 | 10 / 3 / 0 | 9/13 | 9/13 |
| Strict app CPU [A](apps-a.json) | 4 / 2 / 0 | 5 / 1 / 0 | 4/6 | 4/6 |
| Strict app CPU [B](apps-b.json) | 4 / 2 / 0 | 5 / 1 / 0 | 4/6 | 4/6 |
| Descriptive elapsed [A](full-a.json) | 31 / 0 / 10 | 34 / 0 / 7 | 29/41 | 26/41 |
| Descriptive elapsed [B](full-b.json) | 31 / 0 / 10 | 32 / 0 / 9 | 27/41 | 26/41 |

## Changes from the RC2 snapshot

Each cell shows Vela’s two medians in milliseconds. These snapshots ran in separate sessions on a shared Cloud host. The strict tests compare languages within each run.

| Workload | Clock | RC2 A / B | RC3 A / B |
| --- | --- | ---: | ---: |
| `hex_decode` | Elapsed | 1.0277 / 0.7699 | 0.4520 / 0.5062 |
| `arena_alloc_20k` | Elapsed | 0.6666 / 0.5808 | 0.5264 / 0.5568 |
| `service_dispatch` | Elapsed | 9.2997 / 9.2299 | 9.8462 / 8.9372 |
| `f64_parse_and_fmt` | Elapsed | 10.2725 / 8.9564 | 9.6026 / 9.1788 |
| `balance` | Child CPU | 19.2225 / 20.0530 | 20.2010 / 19.8415 |
| `closure_hof_chain` | Elapsed | 0.7261 / 0.7398 | 0.8397 / 0.7316 |
| `zstd_decompress` | Elapsed | 7.5047 / 6.4066 | 6.8852 / 6.8474 |
| `u64_to_str` | Elapsed | 39.2178 / 38.8377 | 50.7188 / 39.7015 |
| `utf8_validate_16mb` | Elapsed | 1.2988 / 1.3817 | 1.2888 / 1.4871 |
| `particles` | Elapsed | 19.8342 / 14.8157 | 15.9216 / 15.9250 |
| `ledger` | Child CPU | 4.4280 / 4.4050 | 4.7180 / 4.7320 |
| `expenses` | Child CPU | 16.1560 / 16.1665 | 19.6680 / 17.3155 |
| `tokens` | Child CPU | 1.6050 / 1.5635 | 1.9700 / 1.7275 |
| `remainder` | Thread CPU | 7.6118 / 7.5079 | 7.6550 / 7.6696 |
| `hailstone` | Thread CPU | 3.0785 / 3.0940 | 3.1403 / 3.0696 |
| `smooth` | Thread CPU | 3.5968 / 3.5043 | 3.4451 / 3.5364 |
| `structs` | Thread CPU | 4.6804 / 4.4485 | 4.5599 / 4.5138 |

## Strict kernel CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/26.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `fib` | A | 0.27562 | 3.11982 | 3.16302 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.27928 | 3.22752 | 3.07711 | win · 1.19e-07 | win · 1.19e-07 |
| `lcg` | A | 0.09769 | 0.77109 | 0.79484 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.09780 | 0.75985 | 0.74948 | win · 1.19e-07 | win · 1.19e-07 |
| `remainder` | A | 7.65497 | 7.79531 | 7.90273 | inconclusive · 0.839 | inconclusive · 0.839 |
|  | B | 7.66960 | 7.80567 | 7.96452 | inconclusive · 0.839 | inconclusive · 0.307 |
| `hailstone` | A | 3.14027 | 3.22887 | 3.90989 | inconclusive · 0.839 | win · 1.19e-07 |
|  | B | 3.06955 | 3.10235 | 3.94462 | inconclusive · 1 | win · 1.19e-07 |
| `strings` | A | 1.45241 | 2.50656 | 3.64054 | win · 2.98e-06 | win · 1.19e-07 |
|  | B | 1.45281 | 2.42973 | 3.56019 | win · 1.19e-07 | win · 1.19e-07 |
| `structs` | A | 4.55992 | 4.74116 | 4.64631 | inconclusive · 0.0639 | inconclusive · 0.839 |
|  | B | 4.51376 | 4.76894 | 4.77209 | inconclusive · 0.307 | inconclusive · 0.839 |
| `heap` | A | 1.63885 | 3.26014 | 3.27383 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.70148 | 3.30062 | 3.24835 | win · 1.19e-07 | win · 1.19e-07 |
| `modules` | A | 0.03584 | 1.17166 | 1.11004 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.03720 | 1.16145 | 1.13399 | win · 1.19e-07 | win · 1.19e-07 |
| `signed` | A | 2.15496 | 2.98042 | 2.91364 | win · 2.98e-06 | win · 2.98e-06 |
|  | B | 2.07139 | 3.00200 | 3.02950 | win · 1.19e-07 | win · 1.19e-07 |
| `smooth` | A | 3.44511 | 3.48039 | 3.42138 | inconclusive · 0.541 | inconclusive · 0.839 |
|  | B | 3.53642 | 3.56707 | 3.56045 | inconclusive · 0.541 | inconclusive · 0.839 |
| `window` | A | 2.20387 | 3.17877 | 3.19935 | win · 2.98e-06 | win · 2.98e-06 |
|  | B | 2.16846 | 3.36240 | 3.15820 | win · 1.19e-07 | win · 1.19e-07 |
| `counts` | A | 1.97089 | 4.19654 | 3.14881 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.93172 | 4.38347 | 3.26417 | win · 1.19e-07 | win · 1.19e-07 |
| `packets` | A | 0.83886 | 1.77651 | 1.83293 | win · 1.19e-07 | win · 2.98e-06 |
|  | B | 0.90406 | 1.87714 | 1.79337 | win · 1.19e-07 | win · 1.19e-07 |

## Strict app CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/24.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `textstat` | A | 5.22200 | 8.87300 | 8.25750 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 6.14350 | 10.47650 | 9.64750 | win · 8.68e-07 | win · 8.68e-07 |
| `ledger` | A | 4.71800 | 5.90850 | 6.43350 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 4.73200 | 6.31350 | 6.25600 | win · 8.68e-07 | win · 8.68e-07 |
| `manifest` | A | 2.39350 | 3.47750 | 3.09500 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 2.12000 | 3.50600 | 3.44900 | win · 1.86e-09 | win · 1.86e-09 |
| `balance` | A | 20.20100 | 22.23150 | 23.61450 | win · 0.00143 | win · 0.000325 |
|  | B | 19.84150 | 21.95750 | 22.14000 | win · 0.000325 | win · 0.000325 |
| `tokens` | A | 1.97000 | 2.17600 | 2.20400 | inconclusive · 0.136 | win · 0.00143 |
|  | B | 1.72750 | 1.99250 | 2.17100 | inconclusive · 0.00522 | win · 5.77e-08 |
| `expenses` | A | 19.66800 | 18.95250 | 20.16200 | inconclusive · 1 | inconclusive · 0.362 |
|  | B | 17.31550 | 17.76850 | 19.14750 | inconclusive · 0.362 | inconclusive · 0.0428 |

## Descriptive elapsed

Elapsed times are medians in milliseconds. Lower, equal and higher compare Vela with the indicated rival using unrounded medians.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | A | 2.52011 | 1.95882 | 2.52026 | higher | lower |
|  | B | 1.95909 | 1.51968 | 1.46908 | higher | higher |
| `bytes_eq` | A | 1.31747 | 0.87807 | 1.02725 | higher | higher |
|  | B | 0.80415 | 0.80170 | 0.72898 | higher | higher |
| `str_split_lines` | A | 1.23808 | 1.58251 | 2.02218 | lower | lower |
|  | B | 1.11114 | 1.60602 | 1.45551 | lower | lower |
| `u64_to_str` | A | 50.71881 | 76.97188 | 65.92190 | lower | lower |
|  | B | 39.70153 | 63.72919 | 67.17880 | lower | lower |
| `str_to_u64` | A | 2.99940 | 2.36280 | 5.32017 | higher | lower |
|  | B | 2.94107 | 2.29568 | 4.84458 | higher | lower |
| `hex_encode` | A | 0.48036 | 0.45775 | 0.65459 | higher | lower |
|  | B | 0.61345 | 0.44740 | 0.85862 | higher | lower |
| `hex_decode` | A | 0.45203 | 0.57682 | 0.85603 | lower | lower |
|  | B | 0.50622 | 0.55492 | 0.96700 | lower | lower |
| `json_parse` | A | 2.92356 | 4.24578 | 21.91716 | lower | lower |
|  | B | 2.67483 | 4.56862 | 21.94715 | lower | lower |
| `blake3_16mb` | A | 3.48086 | 5.64969 | 3.61193 | lower | lower |
|  | B | 5.15326 | 6.90491 | 3.77845 | lower | higher |
| `arena_alloc_20k` | A | 0.52639 | 0.54508 | 0.60011 | lower | lower |
|  | B | 0.55683 | 0.67832 | 0.62092 | lower | lower |
| `interner_100k` | A | 1.57438 | 1.64935 | 10.66071 | lower | lower |
|  | B | 1.78098 | 1.67034 | 11.11764 | higher | lower |
| `bitset_and` | A | 0.27768 | 0.20812 | 0.19838 | higher | higher |
|  | B | 0.27360 | 0.29457 | 0.22969 | lower | higher |
| `map_u64_lookup` | A | 0.17164 | 0.81862 | 1.18911 | lower | lower |
|  | B | 0.18079 | 0.94333 | 1.15296 | lower | lower |
| `map_str_insert` | A | 4.19965 | 4.48772 | 13.85888 | lower | lower |
|  | B | 4.23695 | 4.37910 | 14.21540 | lower | lower |
| `diff_10k` | A | 4.08782 | 5.16205 | 6.73240 | lower | lower |
|  | B | 3.91208 | 5.10254 | 7.10961 | lower | lower |
| `str_push` | A | 0.05734 | 1.19975 | 0.78487 | lower | lower |
|  | B | 0.05744 | 1.16563 | 0.73209 | lower | lower |
| `map_count_words` | A | 8.84536 | 14.47815 | 15.84217 | lower | lower |
|  | B | 9.28186 | 14.45060 | 15.45053 | lower | lower |
| `vec_sort_str` | A | 1.28678 | 3.69217 | 4.24783 | lower | lower |
|  | B | 1.31743 | 3.63593 | 4.09269 | lower | lower |
| `str_join` | A | 19.15125 | 22.98840 | 20.94663 | lower | lower |
|  | B | 19.56571 | 23.60104 | 20.97638 | lower | lower |
| `vec_sort_u64` | A | 1.54066 | 1.82531 | 4.36003 | lower | lower |
|  | B | 1.36824 | 1.86916 | 4.49537 | lower | lower |
| `bytes_push` | A | 0.32371 | 2.46946 | 4.22849 | lower | lower |
|  | B | 0.28199 | 2.45006 | 4.09024 | lower | lower |
| `map_insert_u64` | A | 23.43899 | 38.11002 | 133.53244 | lower | lower |
|  | B | 23.79469 | 38.87096 | 138.59906 | lower | lower |
| `vec_index_write` | A | 0.00264 | 1.33108 | 1.45958 | lower | lower |
|  | B | 0.00264 | 1.36409 | 1.89909 | lower | lower |
| `vec_push_pop` | A | 6.38675 | 7.94132 | 21.53310 | lower | lower |
|  | B | 6.56394 | 9.02991 | 22.01376 | lower | lower |
| `vec_push` | A | 4.05011 | 4.32259 | 18.24917 | lower | lower |
|  | B | 4.31890 | 4.72909 | 17.87129 | lower | lower |
| `heapsort` | A | 167.75075 | 189.69578 | 154.39476 | lower | higher |
|  | B | 171.60689 | 189.63047 | 148.15039 | lower | higher |
| `nbody` | A | 123.36144 | 107.30932 | 143.66660 | higher | lower |
|  | B | 123.02328 | 100.71709 | 139.44889 | higher | lower |
| `particles` | A | 15.92164 | 136.52563 | 122.18405 | lower | lower |
|  | B | 15.92501 | 131.97714 | 121.30813 | lower | lower |
| `hashmap` | A | 12.75577 | 23.16815 | 23.85927 | lower | lower |
|  | B | 9.49556 | 20.97147 | 22.14579 | lower | lower |
| `ast_enum_fold` | A | 6.04790 | 6.23497 | 6.31903 | lower | lower |
|  | B | 5.62275 | 6.16637 | 6.12451 | lower | lower |
| `closure_hof_chain` | A | 0.83970 | 1.57659 | 1.72451 | lower | lower |
|  | B | 0.73162 | 1.52250 | 1.66325 | lower | lower |
| `fails_propagate` | A | 1.66269 | 4.60842 | 5.82726 | lower | lower |
|  | B | 1.72145 | 4.76957 | 5.56684 | lower | lower |
| `service_dispatch` | A | 9.84622 | 9.85924 | 9.46785 | lower | higher |
|  | B | 8.93721 | 9.13833 | 9.30454 | lower | lower |
| `alloc_churn_mixed` | A | 34.94268 | 39.80016 | 35.73667 | lower | lower |
|  | B | 32.74281 | 40.67080 | 33.58959 | lower | lower |
| `nested_map_vec_mut` | A | 8.12959 | 11.38290 | 8.16765 | lower | lower |
|  | B | 8.01990 | 11.51359 | 7.95718 | lower | higher |
| `bytes_find_any` | A | 19.05868 | 19.56024 | 24.23311 | lower | lower |
|  | B | 18.88642 | 19.52939 | 23.32304 | lower | lower |
| `utf8_validate_16mb` | A | 1.28882 | 1.99342 | 2.08781 | lower | lower |
|  | B | 1.48713 | 2.11866 | 1.70201 | lower | lower |
| `f64_parse_and_fmt` | A | 9.60258 | 6.39379 | 8.91715 | higher | higher |
|  | B | 9.17878 | 6.11986 | 8.90071 | higher | higher |
| `wire_varint_codec` | A | 18.63205 | 18.32133 | 22.00065 | higher | lower |
|  | B | 19.23759 | 18.82244 | 21.67745 | higher | lower |
| `zstd_decompress` | A | 6.88524 | 6.32814 | 6.67359 | higher | higher |
|  | B | 6.84742 | 6.36645 | 6.04753 | higher | higher |
| `sha256_16mb` | A | 14.54330 | 13.90788 | 13.72596 | higher | higher |
|  | B | 14.43631 | 13.83666 | 13.80307 | higher | higher |

## Method

The strict CPU rule requires Vela to beat both rivals on every workload by at least 3% in median CPU time with a corrected two-sided sign test on paired observations. An inconclusive comparison misses that rule. A strict miss exits with code 2 and still saves the samples.

- The 13 kernels use 819 independent C reference checks and 24 rounds of thread CPU time per call. Each of the six possible language orders occurs four times. The independent replay checks seeds, step counts, call counts and answers.
- The six applications use 84 checks per language. Timed runs include startup and use the child’s user plus system CPU. Each language order occurs five times. All three builds and runs use the same affinity on CPU 2. Tokens reads 1,009 synthetic entries. Expenses verifies the imported rows outside the clock.
- The [41 pinned workloads](../../upstream/full/README.md) use the median of six process medians, one process per language per order and five calls per process. Timings exclude fixture generation and process startup. All checksums must match. These results include runtime and library choices such as BLAKE3, Zstandard, OpenSSL and decimal formatting.

## Implementation and verification

[Candidate notes](../../../docs/0.8-rc3.md) describe the bootstrap and test coverage. The [RC2 results](../v0.8-linux-rc2/README.md) remain available. The replay compares input fingerprints, checksums and answers across both snapshots. The full suite and the applications used identical Rust and Blood worker binaries. The app manifest also records the compiler changes and eleven Web test files from the subsequent Web pin update.

- [Hex decoding and byte sums](../../../packages/vela/src/runtime/x86_bytes.h) process complete vector blocks, with common runtime paths for tails. Invalid digits still clear the destination. Tests cover every possible input byte, unaligned buffers, overlapping reads and writes, and guard pages.
- [XOR grouping](../../../packages/vela/src/x86.rs) preserves the order of an independent load and a loop-carried shift in word reductions. It changes no accesses or iteration counts. The arena workload checks the same words after the same allocations. [Fold tests](../../../packages/vela/tests/x86_folds.py) cover shifted and invariant operands across multiple buffer lengths.
- [Earlier optimizations](../v0.8-linux-rc2/README.md#implementation-and-verification) remain active. Recurrence rewrites can combine steps and remove overwritten stores. Only the last 4,096 of four million writes affect `vec_index_write`. These comparisons measure complete implementations including runtime and library choices.

## Host and replay

These runs used a native Intel Xeon Platinum 8573C with a four-CPU quota. Stage 2 generated GNU C and GCC 14.2 produced x86-64 code with `-O3 -march=native -ffp-contract=off`. Rust 1.101.0 used optimized builds with `target-cpu=native`. Blood 0.0.24 used `--release --opt 3` and `BLOOD_CPU=native`. The applications linked SQLite 3.46.1. Python used SQLite 3.53.1 for fixture creation and verification.

Reproduce the tables from the six raw reports and check the previous workload inputs from the checkout root.

```sh
python3 -B bench/results/v0.8-linux-rc3/replay.py --check
```

For fresh runs, follow the [Linux setup](../../README.md#native-linux-x86-64) and choose unused JSON paths. Both passes used `VELA_STAGE=2`. A used `./vela verify --json .build/candidate.json` and B used `./vela bench --strict`. Each kernel comparison was followed by `taskset -c 2 python3 -B apps/bench.py --three-way --strict` and then `python3 -B bench/upstream/full/run.py`, saving each report separately with `--json`. All timing suites ran serially.
