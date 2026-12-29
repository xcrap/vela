# Vela 0.8.0-rc.5 on Linux x86-64

Both runs used stage 2 from `c9b034ec027c1ecb6064ef6bbf186a7030fa565e`. The two passes agreed with the reference answers for all 819 kernel checks, 84 app inputs per language and 41 pinned checksums. The timed answers matched too.

**Smooth earned a strict win against both rivals twice.** The guarded multiply-add path took 2.920 ms in A and 2.913 ms in B for that kernel. Blood took 3.346 and 3.434 ms, and Rust took 3.367 and 3.545 ms. The same inputs gave Vela 3.552 and 3.487 ms in [RC4](../v0.8-linux-rc4/README.md). These are separate sessions on a shared machine.

**Vela won against both rivals on 11 of 13 kernels in each run**, up from ten in RC4. Hailstone beat Rust twice and was inconclusive against Blood. Structs was inconclusive against both. Remainder retained both wins.

The application comparison yielded **four wins over both rivals per run, three repeated**. Textstat, Ledger and Manifest passed twice. Ledger took 4.514 and 4.586 ms, ahead of Blood at 5.647 and 5.559 ms and Rust at 5.810 and 5.858 ms. Balance and Tokens beat Rust twice. They beat Blood in A and B respectively and were inconclusive in the other run. Expenses was inconclusive against both. Neither strict suite met the goal of winning every comparison. No comparison recorded a confirmed CPU loss.

Among the 41 elapsed-time workloads, Vela had the lowest median on **28 in A, 26 in B and 24 in both**, up from 22 repeated leads in RC4. UTF-8 validation (1.319 and 1.185 ms) and Particles (15.716 and 14.892 ms) led both rivals twice. Two rows trailed both rivals twice, `bitset_and` and `f64_parse_and_fmt`. Additional deficits against both occurred on `bytes_eq` and `sha256_16mb` in A, and `vec_sum_i64`, `arena_alloc_20k` and `zstd_decompress` in B.

Bitset AND took 0.241 and 0.239 ms, compared with Blood at 0.207 and 0.200 ms and Rust at 0.191 and 0.217 ms. The two Vela times were lower than RC4’s 0.265 and 0.324 ms. The full Vela worker reused the same generated assembly as RC4 and linked a changed runtime. Elapsed-time comparisons between sessions include machine variation.

[Kernels](#strict-kernel-cpu) · [Apps](#strict-app-cpu) · [All 41 workloads](#descriptive-elapsed) · [Method](#method) · [Replay](#host-and-replay)

## Summary

The first two result columns show wins / inconclusive / losses for CPU comparisons and lower / equal / higher medians for elapsed time. The final column counts workloads where Vela led both languages twice.

| Suite and samples | vs Blood | vs Rust | Ahead of both | Ahead in both runs |
| --- | ---: | ---: | ---: | ---: |
| Strict kernel CPU [A](kernels-a.json) | 11 / 2 / 0 | 12 / 1 / 0 | 11/13 | 11/13 |
| Strict kernel CPU [B](kernels-b.json) | 11 / 2 / 0 | 12 / 1 / 0 | 11/13 | 11/13 |
| Strict app CPU [A](apps-a.json) | 4 / 2 / 0 | 5 / 1 / 0 | 4/6 | 3/6 |
| Strict app CPU [B](apps-b.json) | 4 / 2 / 0 | 5 / 1 / 0 | 4/6 | 3/6 |
| Descriptive elapsed [A](full-a.json) | 31 / 0 / 10 | 34 / 0 / 7 | 28/41 | 24/41 |
| Descriptive elapsed [B](full-b.json) | 30 / 0 / 11 | 32 / 0 / 9 | 26/41 | 24/41 |

## Changes from the RC4 snapshot

Each cell shows Vela’s two medians in milliseconds. These snapshots ran in separate sessions on a shared Cloud host. The strict tests compare languages within each run.

| Workload | Clock | RC4 A / B | RC5 A / B |
| --- | --- | ---: | ---: |
| `bitset_and` | Elapsed | 0.2650 / 0.3237 | 0.2412 / 0.2386 |
| `remainder` | Thread CPU | 4.3704 / 4.2608 | 4.3206 / 4.4411 |
| `bytes_eq` | Elapsed | 0.9355 / 0.7774 | 0.7452 / 0.6338 |
| `sha256_16mb` | Elapsed | 14.1828 / 21.0450 | 13.6137 / 14.3968 |
| `hex_decode` | Elapsed | 0.4888 / 0.6110 | 0.4308 / 0.5553 |
| `arena_alloc_20k` | Elapsed | 0.5304 / 0.6072 | 0.4814 / 0.5769 |
| `service_dispatch` | Elapsed | 9.4068 / 12.3067 | 8.9522 / 8.8180 |
| `f64_parse_and_fmt` | Elapsed | 9.0053 / 9.9990 | 8.5838 / 8.8692 |
| `balance` | Child CPU | 21.0130 / 23.1360 | 18.2490 / 20.5955 |
| `closure_hof_chain` | Elapsed | 0.8437 / 1.0447 | 0.7527 / 0.8125 |
| `zstd_decompress` | Elapsed | 6.5030 / 9.8067 | 6.1719 / 6.7442 |
| `u64_to_str` | Elapsed | 40.9743 / 40.6787 | 38.5805 / 40.8387 |
| `utf8_validate_16mb` | Elapsed | 1.4762 / 2.1723 | 1.3187 / 1.1848 |
| `particles` | Elapsed | 16.7708 / 19.4413 | 15.7161 / 14.8916 |
| `ledger` | Child CPU | 4.9200 / 5.4060 | 4.5140 / 4.5860 |
| `expenses` | Child CPU | 16.5110 / 16.9490 | 15.5830 / 15.9940 |
| `tokens` | Child CPU | 1.7435 / 1.7460 | 1.6845 / 1.6160 |
| `hailstone` | Thread CPU | 3.2797 / 3.1469 | 2.9979 / 3.0693 |
| `smooth` | Thread CPU | 3.5521 / 3.4870 | 2.9200 / 2.9135 |
| `structs` | Thread CPU | 4.7070 / 4.7069 | 4.6948 / 4.6785 |

## Strict kernel CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/26.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `fib` | A | 0.27027 | 3.09776 | 3.02844 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.26453 | 3.15808 | 3.07020 | win · 1.19e-07 | win · 1.19e-07 |
| `lcg` | A | 0.09554 | 0.75717 | 0.74816 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.09143 | 0.74885 | 0.76604 | win · 1.19e-07 | win · 1.19e-07 |
| `remainder` | A | 4.32055 | 7.39190 | 7.78608 | win · 2.98e-06 | win · 1.19e-07 |
|  | B | 4.44111 | 7.69383 | 7.86307 | win · 1.19e-07 | win · 1.19e-07 |
| `hailstone` | A | 2.99794 | 2.95658 | 3.79405 | inconclusive · 0.307 | win · 1.19e-07 |
|  | B | 3.06929 | 3.15817 | 4.12374 | inconclusive · 0.839 | win · 2.98e-06 |
| `strings` | A | 1.38529 | 2.42764 | 3.53401 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.43915 | 2.46568 | 3.55329 | win · 1.19e-07 | win · 1.19e-07 |
| `structs` | A | 4.69484 | 4.55849 | 4.59618 | inconclusive · 0.541 | inconclusive · 1 |
|  | B | 4.67854 | 4.81470 | 4.67364 | inconclusive · 0.839 | inconclusive · 1 |
| `heap` | A | 1.59524 | 3.21638 | 3.24914 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.71099 | 3.27855 | 3.21093 | win · 1.19e-07 | win · 1.19e-07 |
| `modules` | A | 0.03716 | 1.14691 | 1.10234 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.03539 | 1.20293 | 1.11144 | win · 1.19e-07 | win · 1.19e-07 |
| `signed` | A | 2.03540 | 2.82465 | 2.86048 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 2.10067 | 2.90901 | 2.90728 | win · 2.98e-06 | win · 1.19e-07 |
| `smooth` | A | 2.92002 | 3.34634 | 3.36678 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 2.91347 | 3.43447 | 3.54510 | win · 2.98e-06 | win · 2.98e-06 |
| `window` | A | 2.18104 | 3.16496 | 3.11689 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 2.18993 | 3.12771 | 3.14687 | win · 0.000277 | win · 3.59e-05 |
| `counts` | A | 1.89545 | 4.17047 | 3.10621 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.85474 | 4.28599 | 3.22302 | win · 1.19e-07 | win · 1.19e-07 |
| `packets` | A | 0.84960 | 1.72373 | 1.76502 | win · 2.98e-06 | win · 2.98e-06 |
|  | B | 0.88266 | 1.77530 | 1.86396 | win · 0.00154 | win · 3.59e-05 |

## Strict app CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/24.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `textstat` | A | 4.78400 | 8.30500 | 7.71700 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 4.74600 | 8.32100 | 7.92900 | win · 1.86e-09 | win · 1.86e-09 |
| `ledger` | A | 4.51400 | 5.64750 | 5.81000 | win · 8.68e-07 | win · 1.86e-09 |
|  | B | 4.58600 | 5.55950 | 5.85800 | win · 5.77e-08 | win · 8.68e-07 |
| `manifest` | A | 2.10100 | 3.13350 | 2.94200 | win · 1.86e-09 | win · 8.68e-07 |
|  | B | 2.06900 | 3.10200 | 3.00550 | win · 1.86e-09 | win · 1.86e-09 |
| `balance` | A | 18.24900 | 20.25300 | 20.13750 | win · 8.43e-06 | win · 5.95e-05 |
|  | B | 20.59550 | 23.47650 | 24.15300 | inconclusive · 0.0161 | win · 0.00143 |
| `tokens` | A | 1.68450 | 2.04000 | 2.33000 | inconclusive · 0.0987 | win · 5.95e-05 |
|  | B | 1.61600 | 1.79750 | 2.06700 | win · 0.000325 | win · 1.86e-09 |
| `expenses` | A | 15.58300 | 16.24400 | 16.77950 | inconclusive · 0.2 | inconclusive · 0.0161 |
|  | B | 15.99400 | 16.52600 | 16.97600 | inconclusive · 0.2 | inconclusive · 0.00522 |

## Descriptive elapsed

Elapsed times are medians in milliseconds. Lower, equal and higher compare Vela with the indicated rival using unrounded medians.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | A | 1.69330 | 1.53247 | 1.70328 | higher | lower |
|  | B | 1.64204 | 1.46031 | 1.37308 | higher | higher |
| `bytes_eq` | A | 0.74521 | 0.70463 | 0.69751 | higher | higher |
|  | B | 0.63380 | 0.70878 | 0.73010 | lower | lower |
| `str_split_lines` | A | 1.05643 | 1.60416 | 1.51646 | lower | lower |
|  | B | 1.14805 | 1.54480 | 1.37280 | lower | lower |
| `u64_to_str` | A | 38.58049 | 61.09274 | 59.10756 | lower | lower |
|  | B | 40.83866 | 60.84077 | 58.96013 | lower | lower |
| `str_to_u64` | A | 2.79126 | 2.54170 | 4.69463 | higher | lower |
|  | B | 3.16994 | 2.38308 | 4.79593 | higher | lower |
| `hex_encode` | A | 0.45480 | 0.40958 | 0.59831 | higher | lower |
|  | B | 0.44533 | 0.39233 | 0.63580 | higher | lower |
| `hex_decode` | A | 0.43084 | 0.49805 | 0.89239 | lower | lower |
|  | B | 0.55530 | 0.57158 | 0.91960 | lower | lower |
| `json_parse` | A | 2.60919 | 4.13418 | 19.03884 | lower | lower |
|  | B | 2.74139 | 4.36652 | 20.49913 | lower | lower |
| `blake3_16mb` | A | 3.34188 | 5.81849 | 3.30826 | lower | higher |
|  | B | 3.60739 | 5.83793 | 3.42796 | lower | higher |
| `arena_alloc_20k` | A | 0.48138 | 0.48732 | 0.58543 | lower | lower |
|  | B | 0.57692 | 0.48688 | 0.54865 | higher | higher |
| `interner_100k` | A | 1.71559 | 1.74187 | 9.32369 | lower | lower |
|  | B | 1.61400 | 1.76150 | 10.61452 | lower | lower |
| `bitset_and` | A | 0.24123 | 0.20654 | 0.19047 | higher | higher |
|  | B | 0.23861 | 0.19988 | 0.21714 | higher | higher |
| `map_u64_lookup` | A | 0.14403 | 0.89462 | 1.10320 | lower | lower |
|  | B | 0.16287 | 0.90170 | 1.05077 | lower | lower |
| `map_str_insert` | A | 4.45991 | 4.38708 | 13.15503 | higher | lower |
|  | B | 3.84359 | 4.24272 | 13.47416 | lower | lower |
| `diff_10k` | A | 4.03782 | 5.04094 | 6.20769 | lower | lower |
|  | B | 4.17578 | 5.07827 | 6.48831 | lower | lower |
| `str_push` | A | 0.06070 | 1.25591 | 0.81312 | lower | lower |
|  | B | 0.05766 | 1.17340 | 0.76295 | lower | lower |
| `map_count_words` | A | 8.84506 | 12.88647 | 15.40686 | lower | lower |
|  | B | 8.99520 | 13.25833 | 16.13300 | lower | lower |
| `vec_sort_str` | A | 1.27386 | 3.88565 | 4.05011 | lower | lower |
|  | B | 1.27198 | 3.57509 | 4.37234 | lower | lower |
| `str_join` | A | 19.36190 | 22.95779 | 20.81178 | lower | lower |
|  | B | 18.35457 | 22.35547 | 20.31204 | lower | lower |
| `vec_sort_u64` | A | 1.41423 | 1.75881 | 4.13883 | lower | lower |
|  | B | 1.44585 | 1.68371 | 4.00543 | lower | lower |
| `bytes_push` | A | 0.35895 | 2.52353 | 3.88404 | lower | lower |
|  | B | 0.46513 | 2.44223 | 3.66676 | lower | lower |
| `map_insert_u64` | A | 23.03428 | 38.19211 | 129.66789 | lower | lower |
|  | B | 22.84248 | 36.93186 | 126.17677 | lower | lower |
| `vec_index_write` | A | 0.00264 | 1.28325 | 1.28869 | lower | lower |
|  | B | 0.00265 | 1.32437 | 1.26226 | lower | lower |
| `vec_push_pop` | A | 6.35437 | 8.52512 | 21.36019 | lower | lower |
|  | B | 5.88111 | 8.72805 | 21.00577 | lower | lower |
| `vec_push` | A | 4.07567 | 4.42767 | 18.73130 | lower | lower |
|  | B | 3.98785 | 3.64446 | 16.28136 | higher | lower |
| `heapsort` | A | 165.44261 | 188.63555 | 141.04793 | lower | higher |
|  | B | 156.48650 | 175.30130 | 130.70509 | lower | higher |
| `nbody` | A | 119.67362 | 98.91622 | 140.12620 | higher | lower |
|  | B | 115.43140 | 98.73911 | 139.01079 | higher | lower |
| `particles` | A | 15.71610 | 132.10026 | 116.82092 | lower | lower |
|  | B | 14.89163 | 127.59792 | 119.97738 | lower | lower |
| `hashmap` | A | 8.47819 | 18.94022 | 21.72962 | lower | lower |
|  | B | 8.70265 | 18.94639 | 20.47587 | lower | lower |
| `ast_enum_fold` | A | 5.93193 | 5.95463 | 6.03959 | lower | lower |
|  | B | 5.66830 | 5.62221 | 5.91149 | higher | lower |
| `closure_hof_chain` | A | 0.75269 | 1.56571 | 1.52682 | lower | lower |
|  | B | 0.81249 | 1.45681 | 1.53450 | lower | lower |
| `fails_propagate` | A | 1.71701 | 4.51472 | 5.63492 | lower | lower |
|  | B | 1.65720 | 4.37005 | 5.41184 | lower | lower |
| `service_dispatch` | A | 8.95216 | 9.44804 | 8.99261 | lower | lower |
|  | B | 8.81799 | 8.63549 | 9.30785 | higher | lower |
| `alloc_churn_mixed` | A | 31.34357 | 38.53132 | 33.08790 | lower | lower |
|  | B | 31.67106 | 37.35931 | 32.02419 | lower | lower |
| `nested_map_vec_mut` | A | 7.62007 | 10.92468 | 7.57858 | lower | higher |
|  | B | 8.01284 | 10.66272 | 7.40140 | lower | higher |
| `bytes_find_any` | A | 18.09113 | 18.48577 | 21.84746 | lower | lower |
|  | B | 17.93794 | 18.11412 | 21.98840 | lower | lower |
| `utf8_validate_16mb` | A | 1.31875 | 1.78313 | 1.69415 | lower | lower |
|  | B | 1.18478 | 1.80428 | 1.76483 | lower | lower |
| `f64_parse_and_fmt` | A | 8.58380 | 6.41451 | 8.18824 | higher | higher |
|  | B | 8.86917 | 6.21494 | 8.30448 | higher | higher |
| `wire_varint_codec` | A | 17.47728 | 18.29568 | 21.16990 | lower | lower |
|  | B | 17.08278 | 17.48987 | 20.16656 | lower | lower |
| `zstd_decompress` | A | 6.17186 | 6.04899 | 6.49424 | higher | lower |
|  | B | 6.74416 | 6.03836 | 5.62961 | higher | higher |
| `sha256_16mb` | A | 13.61367 | 12.83256 | 13.27493 | higher | higher |
|  | B | 14.39681 | 14.79729 | 13.41752 | lower | higher |

## Method

The strict CPU rule requires Vela to beat both rivals on every workload by at least 3% in median CPU time with a corrected two-sided sign test on paired observations. An inconclusive comparison misses that rule. A strict miss exits with code 2 and still saves the samples.

- The 13 kernels use 819 independent C reference checks and 24 rounds of thread CPU time per call. Each of the six possible language orders occurs four times. The independent replay checks seeds, step counts, call counts and answers.
- The six applications use 84 checks per language. Timed runs include startup and use the child’s user plus system CPU. Each language order occurs five times. All three builds and runs use the same affinity on CPU 2. Tokens reads 1,009 synthetic entries. Expenses verifies the imported rows outside the clock.
- The [41 pinned workloads](../../upstream/full/README.md) use the median of six process medians, one process per language per order and five calls per process. Timings exclude fixture generation and process startup. All checksums must match. These results include runtime and library choices such as BLAKE3, Zstandard, OpenSSL and decimal formatting.

## Implementation and verification

- The [bitset runtime](../../../packages/vela/src/runtime/bitsets.c) uses AVX-512 VPOPCNTDQ on this machine to count eight 64-bit results after a pairwise AND, OR or XOR. It still processes every input word. Complete groups use unaligned loads, and the final words use scalar counts. The [tests](../../../packages/vela/tests/x86_bitsets.c) include page boundaries, aliasing, unsigned wraparound and the earlier vector path.
- The [shared multiply-add check](../../../packages/vela/src/ir.rs) requires an unshared product and a positive power-of-two scale. The generated x86-64 code checks that the input and scaled result are normal before using hardware FMA. The multiplication is exact for that exponent range. The [numerical test](../../../packages/vela/tests/x86_scaled.py) compares separate operations with the emitted code, including 258 moving-average prefixes. General floating-point contraction stays disabled.
- The [compiler notes](../../../docs/0.8-rc5.md) describe moving loop and record-assignment decisions to Vela. The seed retains independent implementations. The replay compares kernel seeds, steps and results, app fixtures, outputs and rival binaries, pinned upstream revision, checksums and rival workers with [RC4](../v0.8-linux-rc4/README.md).
- The decimal workload uses the [native C++ adapter](../../upstream/full/native/binary.cpp). Its conversion routines are separate from the Vela runtime. The workload and all language adapters were unchanged.

[Earlier optimizations](../v0.8-linux-rc4/README.md#implementation-and-verification) remain active. Recurrence rewrites can combine steps and remove overwritten stores. Only the last 4,096 of four million writes affect `vec_index_write`. Timings include the effects of those rewrites.

## Host and replay

These runs used a native Intel Xeon Platinum 8573C with a four-CPU quota. Stage 2 generated GNU C and GCC 14.2 produced x86-64 code with `-O3 -march=native -ffp-contract=off`. Rust 1.101.0 used optimized builds with `target-cpu=native`. Blood 0.0.24 used `--release --opt 3` and `BLOOD_CPU=native`. The applications linked SQLite 3.46.1. Python used SQLite 3.53.1 for fixture creation and verification.

Reproduce the tables from the six raw reports and check the previous workload inputs from the checkout root.

```sh
python3 -B bench/results/v0.8-linux-rc5/replay.py --check
```

For fresh runs, follow the [Linux setup](../../README.md#native-linux-x86-64) and choose unused JSON paths. Both passes used `VELA_STAGE=2`. A used `./vela verify --json .build/candidate.json` and B used `./vela bench --strict`. Each kernel comparison was followed by `taskset -c 2 python3 -B apps/bench.py --three-way --strict` and then `python3 -B bench/upstream/full/run.py`, saving each report separately with `--json`. All timing suites ran serially.
