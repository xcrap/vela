# Vela 0.8.0-rc.1 on Linux x86-64

Both runs used stage 2 from `f5355bf1bec0df8c90743d3a66f4503945286438`. All 819 kernel checks, 84 application checks per language and 41 full-suite checksums passed in each run. The [previous snapshot](../v0.8-linux-optimizer/README.md) used the same inputs and thresholds.

**Neither strict CPU suite passed.** In both runs Vela beat Blood and Rust on 9 of 13 kernels and 4 of 6 apps. No comparison met the threshold for a CPU loss. Hailstone and Tokens beat Rust twice and were inconclusive against Blood twice. Remainder, Structs, Smooth and Expenses were inconclusive against both. Tokens had beaten both rivals in the previous snapshot, so the count of repeated app wins fell from five to four.

Ledger beat both rivals on child CPU in both runs. Its medians were 4.85 and 5.13 ms, against 6.40 and 6.23 ms for Blood and 6.31 and 6.56 ms for Rust.

The lowest elapsed median belonged to Vela on **25 of 41 workloads in A, 22 in B and 20 in both**. UTF-8 validation took 1.62 and 1.47 ms. Particles took 18.04 and 17.26 ms. Both led Blood and Rust in both runs. Their raw medians and Ledger’s were higher than in the previous session. The separate sessions cannot isolate the cause.

Two of the previous snapshot’s repeated deficits reversed in both runs. Byte search took 21.85 and 21.59 ms, and unsigned integer formatting took 44.90 and 44.65 ms. Byte equality led both rivals in A and trailed both in B.

Vela trailed both rivals twice on `closure_hof_chain` and `zstd_decompress`. It also trailed both in A on `vec_sum_i64`, `f64_parse_and_fmt` and `sha256_16mb`, and in B on `bytes_eq`, `arena_alloc_20k`, `bitset_and` and `service_dispatch`.

[Kernels](#strict-kernel-cpu) · [Apps](#strict-app-cpu) · [All 41 workloads](#descriptive-elapsed) · [Methods](#method) · [Replay](#host-and-replay)

## Summary

The first two columns of results show wins / inconclusive / losses for CPU comparisons and lower / equal / higher medians for elapsed time. The final column counts workloads where Vela led both languages in both runs.

| Suite and samples | vs Blood | vs Rust | Ahead of both | Ahead in both runs |
| --- | ---: | ---: | ---: | ---: |
| Strict kernel CPU [A](kernels-a.json) | 9 / 4 / 0 | 10 / 3 / 0 | 9/13 | 9/13 |
| Strict kernel CPU [B](kernels-b.json) | 9 / 4 / 0 | 10 / 3 / 0 | 9/13 | 9/13 |
| Strict app CPU [A](apps-a.json) | 4 / 2 / 0 | 5 / 1 / 0 | 4/6 | 4/6 |
| Strict app CPU [B](apps-b.json) | 4 / 2 / 0 | 5 / 1 / 0 | 4/6 | 4/6 |
| Descriptive elapsed [A](full-a.json) | 29 / 0 / 12 | 32 / 0 / 9 | 25/41 | 20/41 |
| Descriptive elapsed [B](full-b.json) | 29 / 0 / 12 | 28 / 0 / 13 | 22/41 | 20/41 |

## Changes from the 39-module snapshot

Each cell shows Vela’s two medians in milliseconds. These snapshots ran in separate sessions on a shared Cloud host. The strict tests compare languages within each run.

| Workload | Clock | Earlier A / B | Candidate A / B |
| --- | --- | ---: | ---: |
| `bytes_eq` | Elapsed | 1.4702 / 1.1326 | 0.8501 / 0.8853 |
| `bytes_find_any` | Elapsed | 52.9990 / 48.4748 | 21.8471 / 21.5894 |
| `u64_to_str` | Elapsed | 130.0546 / 114.2812 | 44.9018 / 44.6522 |
| `utf8_validate_16mb` | Elapsed | 1.4600 / 1.3447 | 1.6224 / 1.4722 |
| `particles` | Elapsed | 16.2253 / 15.4875 | 18.0446 / 17.2643 |
| `ledger` | Child CPU | 4.4055 / 4.7950 | 4.8525 / 5.1335 |
| `expenses` | Child CPU | 16.8080 / 17.3840 | 18.7210 / 17.5925 |
| `remainder` | Thread CPU | 7.8482 / 7.9254 | 7.8883 / 8.2824 |
| `hailstone` | Thread CPU | 3.0724 / 3.2524 | 3.2457 / 3.2817 |
| `smooth` | Thread CPU | 3.3883 / 3.5571 | 3.5935 / 3.8129 |
| `structs` | Thread CPU | 4.6511 / 4.6999 | 4.7623 / 5.3917 |

## Strict kernel CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/26.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `fib` | A | 0.27647 | 3.06620 | 3.07438 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.29260 | 3.35362 | 3.39697 | win · 1.19e-07 | win · 1.19e-07 |
| `lcg` | A | 0.10015 | 0.81616 | 0.78885 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.10319 | 0.85272 | 0.86250 | win · 1.19e-07 | win · 1.19e-07 |
| `remainder` | A | 7.88831 | 7.83420 | 7.69084 | inconclusive · 0.541 | inconclusive · 0.839 |
|  | B | 8.28236 | 8.56405 | 8.27735 | inconclusive · 0.152 | inconclusive · 0.541 |
| `hailstone` | A | 3.24569 | 3.17182 | 3.92040 | inconclusive · 0.152 | win · 0.00154 |
|  | B | 3.28172 | 3.38948 | 4.15868 | inconclusive · 1 | win · 2.98e-06 |
| `strings` | A | 1.45382 | 2.60276 | 3.69910 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.56034 | 2.77299 | 3.85455 | win · 1.19e-07 | win · 1.19e-07 |
| `structs` | A | 4.76226 | 4.68599 | 4.81752 | inconclusive · 0.307 | inconclusive · 0.307 |
|  | B | 5.39173 | 5.16117 | 5.49546 | inconclusive · 1 | inconclusive · 0.307 |
| `heap` | A | 1.65456 | 3.39950 | 3.34847 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.91217 | 3.70066 | 3.76957 | win · 1.19e-07 | win · 1.19e-07 |
| `modules` | A | 0.03498 | 1.17732 | 1.11879 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.03755 | 1.25946 | 1.18835 | win · 1.19e-07 | win · 1.19e-07 |
| `signed` | A | 2.09187 | 2.93330 | 2.97687 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 2.22900 | 3.05918 | 2.98109 | win · 1.19e-07 | win · 2.98e-06 |
| `smooth` | A | 3.59347 | 3.68224 | 3.64753 | inconclusive · 0.541 | inconclusive · 0.307 |
|  | B | 3.81291 | 3.96895 | 3.91643 | inconclusive · 0.307 | inconclusive · 0.307 |
| `window` | A | 2.12927 | 3.22916 | 3.29904 | win · 1.19e-07 | win · 2.98e-06 |
|  | B | 2.42256 | 3.38418 | 3.22289 | win · 2.98e-06 | win · 0.000277 |
| `counts` | A | 1.89646 | 4.30654 | 3.21356 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 2.12503 | 4.87735 | 3.76719 | win · 1.19e-07 | win · 1.19e-07 |
| `packets` | A | 0.77175 | 1.79285 | 1.76195 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.88548 | 2.17014 | 1.98292 | win · 1.19e-07 | win · 1.19e-07 |

## Strict app CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/24.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `textstat` | A | 5.10050 | 8.84450 | 8.44100 | win · 5.77e-08 | win · 5.77e-08 |
|  | B | 5.29850 | 9.03800 | 8.26400 | win · 1.86e-09 | win · 1.86e-09 |
| `ledger` | A | 4.85250 | 6.40450 | 6.31100 | win · 5.77e-08 | win · 8.43e-06 |
|  | B | 5.13350 | 6.23450 | 6.56100 | win · 8.68e-07 | win · 5.77e-08 |
| `manifest` | A | 2.41250 | 3.28350 | 3.05000 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 2.46550 | 3.56800 | 3.17900 | win · 1.86e-09 | win · 8.43e-06 |
| `balance` | A | 19.76100 | 21.83150 | 21.93750 | win · 0.000325 | win · 5.95e-05 |
|  | B | 20.61450 | 22.17700 | 23.10100 | win · 0.00143 | win · 8.43e-06 |
| `tokens` | A | 1.65650 | 2.08050 | 2.27950 | inconclusive · 0.0161 | win · 8.43e-06 |
|  | B | 1.68300 | 1.93750 | 2.08850 | inconclusive · 0.00522 | win · 8.68e-07 |
| `expenses` | A | 18.72100 | 17.89100 | 18.22100 | inconclusive · 0.0161 | inconclusive · 0.362 |
|  | B | 17.59250 | 17.69000 | 17.90450 | inconclusive · 0.585 | inconclusive · 0.362 |

## Descriptive elapsed

Elapsed times are medians in milliseconds. Lower, equal and higher compare Vela with the indicated rival using unrounded medians.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | A | 1.93207 | 1.54957 | 1.70731 | higher | higher |
|  | B | 2.15248 | 2.29206 | 2.00144 | lower | higher |
| `bytes_eq` | A | 0.85014 | 1.00802 | 0.87999 | lower | lower |
|  | B | 0.88535 | 0.78997 | 0.87919 | higher | higher |
| `str_split_lines` | A | 1.33871 | 1.66750 | 1.73224 | lower | lower |
|  | B | 1.23924 | 1.84927 | 1.69157 | lower | lower |
| `u64_to_str` | A | 44.90183 | 68.46861 | 66.59231 | lower | lower |
|  | B | 44.65219 | 74.92952 | 71.45528 | lower | lower |
| `str_to_u64` | A | 3.51112 | 2.68394 | 5.45844 | higher | lower |
|  | B | 3.35151 | 2.67039 | 5.45866 | higher | lower |
| `hex_encode` | A | 0.81107 | 0.47113 | 0.81311 | higher | lower |
|  | B | 0.53689 | 0.64096 | 0.85053 | lower | lower |
| `hex_decode` | A | 1.08272 | 0.74449 | 1.10567 | higher | lower |
|  | B | 0.91143 | 0.64118 | 1.03163 | higher | lower |
| `json_parse` | A | 4.13508 | 5.41678 | 25.08136 | lower | lower |
|  | B | 3.67960 | 5.62839 | 24.94610 | lower | lower |
| `blake3_16mb` | A | 3.88192 | 6.21474 | 3.79484 | lower | higher |
|  | B | 4.03283 | 6.75790 | 3.70395 | lower | higher |
| `arena_alloc_20k` | A | 0.69712 | 0.80237 | 0.70004 | lower | lower |
|  | B | 0.64502 | 0.58092 | 0.54739 | higher | higher |
| `interner_100k` | A | 2.59226 | 1.70374 | 12.21947 | higher | lower |
|  | B | 2.19774 | 2.11981 | 11.91856 | higher | lower |
| `bitset_and` | A | 0.25835 | 0.22636 | 0.30105 | higher | lower |
|  | B | 0.43692 | 0.18583 | 0.27392 | higher | higher |
| `map_u64_lookup` | A | 0.17380 | 1.08306 | 1.29902 | lower | lower |
|  | B | 0.18443 | 0.91916 | 1.23581 | lower | lower |
| `map_str_insert` | A | 5.29343 | 5.14991 | 14.83991 | higher | lower |
|  | B | 4.78219 | 4.93593 | 15.45062 | lower | lower |
| `diff_10k` | A | 4.37726 | 5.74107 | 6.79548 | lower | lower |
|  | B | 4.70690 | 5.52251 | 7.19638 | lower | lower |
| `str_push` | A | 0.05812 | 1.32451 | 0.78931 | lower | lower |
|  | B | 0.05892 | 1.25321 | 0.77553 | lower | lower |
| `map_count_words` | A | 9.22048 | 15.20084 | 17.90594 | lower | lower |
|  | B | 9.49115 | 16.15865 | 16.89979 | lower | lower |
| `vec_sort_str` | A | 1.30474 | 3.90232 | 4.59121 | lower | lower |
|  | B | 1.30907 | 4.11390 | 4.53973 | lower | lower |
| `str_join` | A | 20.27528 | 24.76374 | 22.43330 | lower | lower |
|  | B | 23.13174 | 24.51966 | 20.79497 | lower | higher |
| `vec_sort_u64` | A | 1.45565 | 1.96588 | 4.58694 | lower | lower |
|  | B | 1.46109 | 1.85088 | 4.97541 | lower | lower |
| `bytes_push` | A | 0.41254 | 2.48862 | 4.41356 | lower | lower |
|  | B | 0.35972 | 2.81556 | 4.49450 | lower | lower |
| `map_insert_u64` | A | 25.17169 | 42.94910 | 135.28538 | lower | lower |
|  | B | 25.96162 | 42.86663 | 135.68182 | lower | lower |
| `vec_index_write` | A | 0.00265 | 1.43346 | 1.47177 | lower | lower |
|  | B | 0.00264 | 1.36461 | 1.51787 | lower | lower |
| `vec_push_pop` | A | 6.68479 | 8.28470 | 23.70322 | lower | lower |
|  | B | 8.08506 | 9.17745 | 24.53954 | lower | lower |
| `vec_push` | A | 4.09079 | 4.74660 | 19.40462 | lower | lower |
|  | B | 5.15634 | 4.15952 | 19.98788 | higher | lower |
| `heapsort` | A | 189.08221 | 212.44802 | 145.14934 | lower | higher |
|  | B | 186.46992 | 223.64045 | 155.55408 | lower | higher |
| `nbody` | A | 147.53522 | 117.78168 | 165.41821 | higher | lower |
|  | B | 141.10143 | 106.26265 | 162.10805 | higher | lower |
| `particles` | A | 18.04464 | 155.07195 | 147.69047 | lower | lower |
|  | B | 17.26428 | 136.68900 | 121.90113 | lower | lower |
| `hashmap` | A | 11.12061 | 23.02830 | 27.58523 | lower | lower |
|  | B | 9.95960 | 25.10747 | 24.54926 | lower | lower |
| `ast_enum_fold` | A | 6.39894 | 7.50724 | 6.72513 | lower | lower |
|  | B | 6.10822 | 7.14959 | 7.02870 | lower | lower |
| `closure_hof_chain` | A | 2.55976 | 2.47913 | 2.10256 | higher | higher |
|  | B | 1.92584 | 1.73065 | 1.88939 | higher | higher |
| `fails_propagate` | A | 2.47942 | 5.06940 | 6.63882 | lower | lower |
|  | B | 1.87077 | 4.89102 | 6.65831 | lower | lower |
| `service_dispatch` | A | 11.53190 | 15.50744 | 13.59217 | lower | lower |
|  | B | 10.22128 | 9.65308 | 10.13645 | higher | higher |
| `alloc_churn_mixed` | A | 40.65708 | 55.13258 | 39.24158 | lower | higher |
|  | B | 37.44292 | 45.94696 | 36.73290 | lower | higher |
| `nested_map_vec_mut` | A | 8.56681 | 12.54091 | 8.49260 | lower | higher |
|  | B | 8.95530 | 11.11144 | 8.95181 | lower | higher |
| `bytes_find_any` | A | 21.84711 | 22.31678 | 25.97159 | lower | lower |
|  | B | 21.58938 | 23.74129 | 23.46349 | lower | lower |
| `utf8_validate_16mb` | A | 1.62240 | 2.02808 | 2.32731 | lower | lower |
|  | B | 1.47216 | 2.58544 | 2.43373 | lower | lower |
| `f64_parse_and_fmt` | A | 9.28357 | 6.83656 | 8.53123 | higher | higher |
|  | B | 10.28095 | 6.85653 | 10.47686 | higher | lower |
| `wire_varint_codec` | A | 18.24039 | 19.91900 | 26.37733 | lower | lower |
|  | B | 19.10426 | 21.33073 | 24.98640 | lower | lower |
| `zstd_decompress` | A | 8.42667 | 6.73557 | 6.42486 | higher | higher |
|  | B | 8.62527 | 6.32355 | 7.36739 | higher | higher |
| `sha256_16mb` | A | 16.77000 | 14.96305 | 15.68833 | higher | higher |
|  | B | 15.27682 | 17.44247 | 15.11164 | lower | higher |

## Method

The strict CPU rule requires Vela to beat both rivals on every workload by at least 3% in median CPU time with a corrected two-sided sign test on paired observations. An inconclusive comparison misses that rule. A strict miss exits with code 2 and still saves the samples.

- The 13 kernels use 819 independent C reference checks and 24 rounds of thread CPU time per call. Each of the six possible language orders occurs four times. The independent replay checks seeds, step counts, call counts and answers.
- The six applications use 84 checks per language. Timed runs include startup and use the child’s user plus system CPU. Each language order occurs five times. All three builds and runs use the same affinity on CPU 2. Tokens reads 1,009 synthetic entries. Expenses verifies the imported rows outside the clock.
- The [41 pinned workloads](../../upstream/full/README.md) use the median of six process medians, one process per language per order and five calls per process. Timings exclude fixture generation and process startup. All checksums must match. These results include runtime and library choices such as BLAKE3, Zstandard, OpenSSL and decimal formatting.

## Implementation and verification

[Candidate notes](../../../docs/0.8-rc1.md) describe the bootstrap, compiler comparison and platform limits. The following changes address the three workloads that took longer than both rivals in both runs of the [39-module snapshot](../v0.8-linux-optimizer/README.md).

- [Byte equality](../../../packages/vela/src/runtime/equality.c) checks lengths, empty views and identical addresses before asking libc to compare the bytes. [Byte search](../../../packages/vela/src/runtime/search.c) tests two offsets across 16, 32 or 64 starting positions at a time. It checks full candidates in order and handles the tail separately. Guard-page tests passed for SSE2, AVX2 and AVX-512BW, including unaligned slices.
- [Integer formatting](../../../packages/vela/src/runtime/x86_values.c) splits the last 16 digits of a large unsigned value into four independent groups. SSE2 converts those groups into decimal bytes. This path requires a local result slot and no prefix. Tests compared 55,595 values with reference formatting, including the transitions between decimal widths.
- The [earlier optimizations](../v0.8-linux-optimizer/README.md#implementation-and-verification) for UTF-8, particle updates and signed integer scanning remain enabled. The [general optimizer](../../README.md#work-the-compiler-can-remove) can combine batches of recurrence steps and eliminate overwritten stores. In `vec_index_write`, only the final 4,096 of four million writes affect the result.

## Host and replay

These runs used a native Intel Xeon Platinum 8573C with a four-CPU quota. Stage 2 generated GNU C and GCC 14.2 produced x86-64 code with `-O3 -march=native -ffp-contract=off`. Rust 1.101.0 used optimized builds with `target-cpu=native`. Blood 0.0.24 used `--release --opt 3` and `BLOOD_CPU=native`. The applications linked SQLite 3.46.1. Python used SQLite 3.53.1 for fixture creation and verification.

Reproduce the tables from the six raw reports and check the previous workload inputs from the checkout root.

```sh
python3 -B bench/results/v0.8-linux-rc1/replay.py --check
```

For fresh runs, follow the [Linux setup](../../README.md#native-linux-x86-64) and choose unused JSON paths. Both passes used `VELA_STAGE=2`. A used `./vela verify --json .build/candidate.json` and B used `./vela bench --strict`. Each kernel comparison was followed by `taskset -c 2 python3 -B apps/bench.py --three-way --strict` and then `python3 -B bench/upstream/full/run.py`, saving each report separately with `--json`. All timing suites ran serially.
