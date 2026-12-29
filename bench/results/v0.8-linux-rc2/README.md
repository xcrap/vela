# Vela 0.8.0-rc.2 on Linux x86-64

Both runs used stage 2 from `74d59f6c15707c0a2aa16fa51b72b43bd80bea97`. Every timed answer, 819 kernel checks, 84 app inputs per language and 41 full-suite checksums matched in both runs.

**The closure chain led both rivals twice.** Vela took 0.73 and 0.74 ms, improving from 2.56 and 1.93 ms in [RC1](../v0.8-linux-rc1/README.md). Zstandard finished ahead of Rust and behind Blood twice. Its decoder changed from system libzstd 1.5.7 to the same upstream 1.6.0 source revision used by Rust.

**Neither strict CPU suite passed.** In both runs Vela beat Blood and Rust on 9 of 13 kernels and 4 of 6 apps. No individual CPU comparison was a confirmed loss. Hailstone and Balance beat Rust twice and were inconclusive against Blood. Remainder, Structs and Smooth were inconclusive against both. Expenses beat Rust in A only and was inconclusive against Blood twice.

Ledger and Tokens beat both rivals twice. Balance lost its previous repeat win against Blood. In [direct comparisons with RC1](#alternating-rc1-and-rc2), neither Tokens nor Expenses showed a statistically confirmed CPU improvement. Those comparisons reused the same inputs and verified every output and imported database.

Vela had the lowest elapsed median on **25 of 41 workloads in A, 27 in B and 23 in both**, up from 20 repeated leads in RC1. UTF-8 validation and Particles led both rivals twice. Four workloads trailed both rivals twice, `hex_decode`, `arena_alloc_20k`, `service_dispatch` and `f64_parse_and_fmt`. Additional deficits against both occurred in A on `vec_sum_i64`, `heapsort` and `sha256_16mb`, and in B on `bytes_eq` and `bitset_and`.

[Kernels](#strict-kernel-cpu) · [Apps](#strict-app-cpu) · [All 41 workloads](#descriptive-elapsed) · [Methods](#method) · [Replay](#host-and-replay)

## Summary

The first two columns of results show wins / inconclusive / losses for CPU comparisons and lower / equal / higher medians for elapsed time. The final column counts workloads where Vela led both languages in both runs.

| Suite and samples | vs Blood | vs Rust | Ahead of both | Ahead in both runs |
| --- | ---: | ---: | ---: | ---: |
| Strict kernel CPU [A](kernels-a.json) | 9 / 4 / 0 | 10 / 3 / 0 | 9/13 | 9/13 |
| Strict kernel CPU [B](kernels-b.json) | 9 / 4 / 0 | 10 / 3 / 0 | 9/13 | 9/13 |
| Strict app CPU [A](apps-a.json) | 4 / 2 / 0 | 6 / 0 / 0 | 4/6 | 4/6 |
| Strict app CPU [B](apps-b.json) | 4 / 2 / 0 | 5 / 1 / 0 | 4/6 | 4/6 |
| Descriptive elapsed [A](full-a.json) | 29 / 0 / 12 | 30 / 0 / 11 | 25/41 | 23/41 |
| Descriptive elapsed [B](full-b.json) | 29 / 0 / 12 | 33 / 0 / 8 | 27/41 | 23/41 |

## Changes from the RC1 snapshot

Each cell shows Vela’s two medians in milliseconds. These snapshots ran in separate sessions on a shared Cloud host. The strict tests compare languages within each run.

| Workload | Clock | RC1 A / B | RC2 A / B |
| --- | --- | ---: | ---: |
| `closure_hof_chain` | Elapsed | 2.5598 / 1.9258 | 0.7261 / 0.7398 |
| `zstd_decompress` | Elapsed | 8.4267 / 8.6253 | 7.5047 / 6.4066 |
| `u64_to_str` | Elapsed | 44.9018 / 44.6522 | 39.2178 / 38.8377 |
| `utf8_validate_16mb` | Elapsed | 1.6224 / 1.4722 | 1.2988 / 1.3817 |
| `particles` | Elapsed | 18.0446 / 17.2643 | 19.8342 / 14.8157 |
| `ledger` | Child CPU | 4.8525 / 5.1335 | 4.4280 / 4.4050 |
| `expenses` | Child CPU | 18.7210 / 17.5925 | 16.1560 / 16.1665 |
| `tokens` | Child CPU | 1.6565 / 1.6830 | 1.6050 / 1.5635 |
| `remainder` | Thread CPU | 7.8883 / 8.2824 | 7.6118 / 7.5079 |
| `hailstone` | Thread CPU | 3.2457 / 3.2817 | 3.0785 / 3.0940 |
| `smooth` | Thread CPU | 3.5935 / 3.8129 | 3.5968 / 3.5043 |
| `structs` | Thread CPU | 4.7623 / 5.3917 | 4.6804 / 4.4485 |

## Alternating RC1 and RC2

Each app ran 160 pairs in a balanced shuffled order on CPU 2. One warm-up per version was excluded. Child CPU medians include startup. These two diagnostics use the 3% margin and 0.05/2 sign-test correction. [Raw pairs](paired.json)

| Workload | RC1 ms | RC2 ms | Faster pairs for RC2 | p-value | RC2 verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| tokens | 1.62500 | 1.61950 | 80/160 | 1 | inconclusive |
| expenses | 16.75600 | 17.01050 | 72/160 | 0.2356 | inconclusive |

### Separate checkout diagnostic

Each app ran 160 pairs in a balanced shuffled order on CPU 2. One warm-up per version was excluded. Child CPU medians include startup. These two diagnostics use the 3% margin and 0.05/2 sign-test correction. [Raw pairs](paired-clone.json)

| Workload | RC1 ms | RC2 ms | Faster pairs for RC2 | p-value | RC2 verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| tokens | 1.59950 | 1.62050 | 80/160 | 1 | inconclusive |
| expenses | 17.44000 | 17.16900 | 80/160 | 1 | inconclusive |

In the first diagnostic, RC1 read Tokens from another checkout. Its binary embedded a different absolute path in bounds diagnostics. Both binaries were reproduced. The assembly matched after changing only that path prefix. The comparison above uses identical source paths and matches the archived three-language app binaries for both versions.

## Strict kernel CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/26.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `fib` | A | 0.27489 | 3.18042 | 3.03911 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.24616 | 3.07601 | 3.05170 | win · 1.19e-07 | win · 1.19e-07 |
| `lcg` | A | 0.09885 | 0.82170 | 0.79433 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.10156 | 0.74081 | 0.77477 | win · 1.19e-07 | win · 1.19e-07 |
| `remainder` | A | 7.61179 | 7.76951 | 8.09726 | inconclusive · 0.541 | inconclusive · 1 |
|  | B | 7.50790 | 7.67550 | 7.97041 | inconclusive · 1 | inconclusive · 1 |
| `hailstone` | A | 3.07850 | 3.04968 | 3.99644 | inconclusive · 0.307 | win · 2.98e-06 |
|  | B | 3.09396 | 3.13263 | 3.90179 | inconclusive · 0.839 | win · 2.98e-06 |
| `strings` | A | 1.39079 | 2.45806 | 3.66196 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.35052 | 2.42261 | 3.51903 | win · 1.19e-07 | win · 1.19e-07 |
| `structs` | A | 4.68035 | 4.73290 | 4.69063 | inconclusive · 1 | inconclusive · 1 |
|  | B | 4.44846 | 4.64630 | 4.73663 | inconclusive · 0.0639 | inconclusive · 0.541 |
| `heap` | A | 1.67498 | 3.28854 | 3.27591 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.66123 | 3.23843 | 3.27720 | win · 1.19e-07 | win · 1.19e-07 |
| `modules` | A | 0.03315 | 1.17789 | 1.16141 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.03524 | 1.12452 | 1.12518 | win · 1.19e-07 | win · 1.19e-07 |
| `signed` | A | 2.20243 | 3.14450 | 2.97266 | win · 2.98e-06 | win · 2.98e-06 |
|  | B | 2.02318 | 2.84337 | 2.88023 | win · 1.19e-07 | win · 1.19e-07 |
| `smooth` | A | 3.59683 | 3.51052 | 3.68271 | inconclusive · 0.839 | inconclusive · 0.839 |
|  | B | 3.50430 | 3.40944 | 3.49367 | inconclusive · 0.839 | inconclusive · 0.541 |
| `window` | A | 2.22548 | 3.22144 | 3.30536 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 2.35467 | 3.32394 | 3.11221 | win · 2.98e-06 | win · 2.98e-06 |
| `counts` | A | 2.03335 | 4.38098 | 3.40107 | win · 2.98e-06 | win · 2.98e-06 |
|  | B | 1.92788 | 4.34768 | 3.14005 | win · 1.19e-07 | win · 1.19e-07 |
| `packets` | A | 0.78233 | 1.78981 | 2.15560 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.78908 | 1.86739 | 1.91675 | win · 1.19e-07 | win · 1.19e-07 |

## Strict app CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/24.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `textstat` | A | 5.10500 | 8.82350 | 8.35600 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 4.72000 | 8.14800 | 7.59450 | win · 1.86e-09 | win · 1.86e-09 |
| `ledger` | A | 4.42800 | 5.78250 | 5.90750 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 4.40500 | 5.65450 | 5.82450 | win · 5.77e-08 | win · 8.68e-07 |
| `manifest` | A | 2.24350 | 3.37900 | 3.21200 | win · 8.68e-07 | win · 5.77e-08 |
|  | B | 2.18400 | 3.16800 | 3.02900 | win · 5.77e-08 | win · 8.68e-07 |
| `balance` | A | 19.22250 | 22.90800 | 22.81150 | inconclusive · 0.00522 | win · 5.95e-05 |
|  | B | 20.05300 | 21.99700 | 22.71550 | inconclusive · 0.00522 | win · 8.43e-06 |
| `tokens` | A | 1.60500 | 1.81000 | 2.05000 | win · 5.95e-05 | win · 8.43e-06 |
|  | B | 1.56350 | 1.74850 | 2.00900 | win · 0.000325 | win · 1.86e-09 |
| `expenses` | A | 16.15600 | 16.02850 | 16.74200 | inconclusive · 0.856 | win · 0.000325 |
|  | B | 16.16650 | 16.30600 | 16.79900 | inconclusive · 1 | inconclusive · 0.0161 |

## Descriptive elapsed

Elapsed times are medians in milliseconds. Lower, equal and higher compare Vela with the indicated rival using unrounded medians.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | A | 1.83556 | 1.72419 | 1.65273 | higher | higher |
|  | B | 1.53295 | 1.77006 | 1.53908 | lower | lower |
| `bytes_eq` | A | 0.74408 | 1.34631 | 1.69271 | lower | lower |
|  | B | 0.83649 | 0.76506 | 0.80775 | higher | higher |
| `str_split_lines` | A | 1.39040 | 2.51116 | 2.02052 | lower | lower |
|  | B | 1.17637 | 1.62610 | 1.48543 | lower | lower |
| `u64_to_str` | A | 39.21775 | 68.73788 | 66.31017 | lower | lower |
|  | B | 38.83774 | 60.82086 | 60.52898 | lower | lower |
| `str_to_u64` | A | 2.76381 | 2.27349 | 4.90562 | higher | lower |
|  | B | 2.70271 | 2.21781 | 4.63561 | higher | lower |
| `hex_encode` | A | 0.55982 | 0.41843 | 0.65683 | higher | lower |
|  | B | 0.44999 | 0.39429 | 0.54252 | higher | lower |
| `hex_decode` | A | 1.02775 | 0.49457 | 0.98960 | higher | higher |
|  | B | 0.76994 | 0.50990 | 0.73793 | higher | higher |
| `json_parse` | A | 2.90183 | 4.59342 | 23.56292 | lower | lower |
|  | B | 2.70221 | 4.09343 | 20.10663 | lower | lower |
| `blake3_16mb` | A | 3.66420 | 5.72281 | 3.84519 | lower | lower |
|  | B | 3.21749 | 5.29733 | 3.40655 | lower | lower |
| `arena_alloc_20k` | A | 0.66660 | 0.51298 | 0.65208 | higher | higher |
|  | B | 0.58077 | 0.49291 | 0.57718 | higher | higher |
| `interner_100k` | A | 1.69863 | 1.79218 | 11.89157 | lower | lower |
|  | B | 1.51993 | 1.51520 | 10.10698 | higher | lower |
| `bitset_and` | A | 0.20895 | 0.21837 | 0.18701 | lower | higher |
|  | B | 0.26311 | 0.17690 | 0.15781 | higher | higher |
| `map_u64_lookup` | A | 0.17730 | 0.89241 | 1.17276 | lower | lower |
|  | B | 0.13853 | 0.83585 | 1.08044 | lower | lower |
| `map_str_insert` | A | 3.95190 | 4.51541 | 14.57838 | lower | lower |
|  | B | 3.84081 | 4.03071 | 12.89142 | lower | lower |
| `diff_10k` | A | 4.38655 | 5.24101 | 6.97317 | lower | lower |
|  | B | 3.72945 | 5.23245 | 6.02385 | lower | lower |
| `str_push` | A | 0.06098 | 1.18753 | 0.72327 | lower | lower |
|  | B | 0.06490 | 2.39316 | 0.70756 | lower | lower |
| `map_count_words` | A | 9.28467 | 14.10975 | 16.45764 | lower | lower |
|  | B | 8.60215 | 13.58567 | 25.58187 | lower | lower |
| `vec_sort_str` | A | 1.25848 | 3.55638 | 4.06505 | lower | lower |
|  | B | 1.21681 | 3.59807 | 4.36322 | lower | lower |
| `str_join` | A | 21.61669 | 25.37383 | 21.20295 | lower | higher |
|  | B | 17.60810 | 22.34937 | 19.43795 | lower | lower |
| `vec_sort_u64` | A | 1.43433 | 3.07097 | 4.23451 | lower | lower |
|  | B | 1.44542 | 1.68621 | 4.21051 | lower | lower |
| `bytes_push` | A | 0.34581 | 2.47133 | 4.26500 | lower | lower |
|  | B | 0.35265 | 3.34765 | 3.87671 | lower | lower |
| `map_insert_u64` | A | 25.81489 | 40.25290 | 138.37931 | lower | lower |
|  | B | 23.21954 | 44.87741 | 149.24606 | lower | lower |
| `vec_index_write` | A | 0.00264 | 1.32817 | 2.96476 | lower | lower |
|  | B | 0.00264 | 1.43433 | 1.40723 | lower | lower |
| `vec_push_pop` | A | 16.86937 | 22.74662 | 49.31385 | lower | lower |
|  | B | 7.18915 | 9.63653 | 23.96316 | lower | lower |
| `vec_push` | A | 9.76392 | 9.39541 | 36.73560 | higher | lower |
|  | B | 3.78327 | 4.79946 | 17.71431 | lower | lower |
| `heapsort` | A | 207.80169 | 202.47141 | 158.89129 | higher | higher |
|  | B | 159.45637 | 182.57520 | 147.62409 | lower | higher |
| `nbody` | A | 127.52511 | 107.19832 | 162.88630 | higher | lower |
|  | B | 133.17651 | 95.61404 | 141.82436 | higher | lower |
| `particles` | A | 19.83422 | 153.29747 | 159.25666 | lower | lower |
|  | B | 14.81573 | 126.80843 | 116.62860 | lower | lower |
| `hashmap` | A | 11.38642 | 22.78012 | 24.91943 | lower | lower |
|  | B | 8.74429 | 20.29690 | 22.66440 | lower | lower |
| `ast_enum_fold` | A | 5.25496 | 5.72842 | 5.56315 | lower | lower |
|  | B | 5.86195 | 5.87530 | 6.04704 | lower | lower |
| `closure_hof_chain` | A | 0.72608 | 1.49515 | 1.54039 | lower | lower |
|  | B | 0.73978 | 1.52370 | 1.49460 | lower | lower |
| `fails_propagate` | A | 1.68074 | 4.35098 | 5.49541 | lower | lower |
|  | B | 1.70277 | 4.41356 | 5.62474 | lower | lower |
| `service_dispatch` | A | 9.29970 | 9.16215 | 8.85361 | higher | higher |
|  | B | 9.22985 | 8.76929 | 8.96424 | higher | higher |
| `alloc_churn_mixed` | A | 32.98672 | 38.07297 | 31.33512 | lower | higher |
|  | B | 31.46068 | 37.06228 | 34.03638 | lower | lower |
| `nested_map_vec_mut` | A | 9.00452 | 10.17981 | 8.28541 | lower | higher |
|  | B | 7.73370 | 10.40879 | 7.35180 | lower | higher |
| `bytes_find_any` | A | 20.34588 | 20.52669 | 24.48397 | lower | lower |
|  | B | 18.41248 | 18.41932 | 21.43884 | lower | lower |
| `utf8_validate_16mb` | A | 1.29878 | 2.14387 | 2.09893 | lower | lower |
|  | B | 1.38174 | 1.71597 | 1.76006 | lower | lower |
| `f64_parse_and_fmt` | A | 10.27254 | 6.26829 | 8.51963 | higher | higher |
|  | B | 8.95639 | 6.08282 | 8.53402 | higher | higher |
| `wire_varint_codec` | A | 18.86494 | 18.98667 | 22.31915 | lower | lower |
|  | B | 16.30222 | 17.80579 | 20.72267 | lower | lower |
| `zstd_decompress` | A | 7.50473 | 7.02346 | 7.57447 | higher | lower |
|  | B | 6.40655 | 6.11870 | 6.47883 | higher | lower |
| `sha256_16mb` | A | 15.68838 | 14.14412 | 13.96780 | higher | higher |
|  | B | 13.86277 | 13.06590 | 13.89195 | higher | lower |

## Method

The strict CPU rule requires Vela to beat both rivals on every workload by at least 3% in median CPU time with a corrected two-sided sign test on paired observations. An inconclusive comparison misses that rule. A strict miss exits with code 2 and still saves the samples.

- The 13 kernels use 819 independent C reference checks and 24 rounds of thread CPU time per call. Each of the six possible language orders occurs four times. The independent replay checks seeds, step counts, call counts and answers.
- The six applications use 84 checks per language. Timed runs include startup and use the child’s user plus system CPU. Each language order occurs five times. All three builds and runs use the same affinity on CPU 2. Tokens reads 1,009 synthetic entries. Expenses verifies the imported rows outside the clock.
- The [41 pinned workloads](../../upstream/full/README.md) use the median of six process medians, one process per language per order and five calls per process. Timings exclude fixture generation and process startup. All checksums must match. These results include runtime and library choices such as BLAKE3, Zstandard, OpenSSL and decimal formatting.

## Implementation and verification

[Candidate notes](../../../docs/0.8-rc2.md) describe the bootstrap and test coverage. [RC1 results](../v0.8-linux-rc1/README.md) are preserved separately. The input fixtures, reference outputs and Rust and Blood builds for the full suite and six applications agree across snapshots.

- For conditional folds, the [x86-64 backend](../../../packages/vela/src/x86.rs) uses a shared mask for a pair of identity selections. The inlined higher-order loop retains the same operations on the same inputs. Its arithmetic no longer needs a branch on each element in the tested GCC build.
- The [Linux adapter](../../upstream/full/zstd.md) moved from system libzstd 1.5.7 to the stock Zstandard 1.6.0 decoder with upstream x86-64 assembly. The decoder now uses the same source revision as the Rust worker. Changes in this row reflect the native library as well as compiler output. The entire frame is still decompressed and the complete output folded in order.
- The [JSON reader](../../../packages/vela-json/src/) uses a vector mask for string boundaries on x86-64. Short unsigned projections use the existing eight-digit arithmetic after validation. The Tokens and Expenses application sources are unchanged.
- The [RC1 optimizations](../v0.8-linux-rc1/README.md#implementation-and-verification) remain active. General optimizations can combine recurrence steps and eliminate overwritten stores. Only the last 4,096 of four million writes affect `vec_index_write`.

## Host and replay

These runs used a native Intel Xeon Platinum 8573C with a four-CPU quota. Stage 2 generated GNU C and GCC 14.2 produced x86-64 code with `-O3 -march=native -ffp-contract=off`. Rust 1.101.0 used optimized builds with `target-cpu=native`. Blood 0.0.24 used `--release --opt 3` and `BLOOD_CPU=native`. The applications linked SQLite 3.46.1. Python used SQLite 3.53.1 for fixture creation and verification.

Reproduce the tables from the eight raw reports and check the previous workload inputs from the checkout root.

```sh
python3 -B bench/results/v0.8-linux-rc2/replay.py --check
```

For fresh runs, follow the [Linux setup](../../README.md#native-linux-x86-64) and choose unused JSON paths. Both passes used `VELA_STAGE=2`. A used `./vela verify --json .build/candidate.json` and B used `./vela bench --strict`. Each kernel comparison was followed by `taskset -c 2 python3 -B apps/bench.py --three-way --strict` and then `python3 -B bench/upstream/full/run.py`, saving each report separately with `--json`. All timing suites ran serially.

After the two passes, the [version runner](../../versions.py) alternated the RC1 and RC2 applications. `PREVIOUS` denotes a recursive checkout of RC1 with its prebuilt stage 2 in `.build/`. For the comparison with identical source paths, both compilers read the unchanged pinned app files from the current checkout. For the first diagnostic, replace `.` below with `"$PREVIOUS"` and use a separate output path.

```sh
VELA_STAGE=2 taskset -c 2 python3 -B bench/versions.py . \
    --previous-driver "$PREVIOUS/.build/vela-stage2" --recheck tokens expenses \
    --json .build/paired.json
```
