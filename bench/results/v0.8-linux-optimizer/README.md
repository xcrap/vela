# Vela 0.8 on Linux x86-64 with 39 compiler modules

The measurements use stage 2 at `ed45ff887d26b5f4d2cd6b8dff208e2349e090f1`. The [previous snapshot](../v0.8-linux-x86_64/README.md) contains the seed and stage 2 baselines. The two earlier runs of each suite used matching worker binaries. This snapshot uses the same workload inputs, pinned submodules and CPU thresholds.

**Ledger beat both rivals on child CPU in both runs.** Textstat, Manifest, Balance and Tokens did too. Expenses was inconclusive against both. The kernel result was 9 of 13 wins against both in each run. Hailstone beat Rust twice and remained inconclusive against Blood. Remainder, Structs and Smooth were inconclusive against both rivals twice. Neither strict CPU gate passed, and neither suite recorded a statistically confirmed loss.

Vela recorded the lowest elapsed median on 23 of 41 workloads in A, 24 in B and **19 in both**. Particles and UTF-8 validation led both rivals in both runs. Particles took 16.23 and 15.49 ms. UTF-8 validation took 1.46 and 1.34 ms.

Vela had a higher elapsed median than both rivals in both runs on `bytes_eq`, `bytes_find_any` and `u64_to_str`.

[Kernel details](#strict-kernel-cpu) · [App details](#strict-app-cpu) · [All 41 elapsed comparisons](#descriptive-elapsed) · [Methods and verification](#implementation-and-verification) · [Replay](#host-and-replay)

## Summary

CPU comparisons show wins / inconclusive / losses. Elapsed comparisons show lower / equal / higher medians.

| Suite and samples | vs Blood | vs Rust | Ahead of both | Ahead in both runs |
| --- | ---: | ---: | ---: | ---: |
| Strict kernel CPU [A](kernels-a.json) | 9 / 4 / 0 | 10 / 3 / 0 | 9/13 | 9/13 |
| Strict kernel CPU [B](kernels-b.json) | 9 / 4 / 0 | 10 / 3 / 0 | 9/13 | 9/13 |
| Strict app CPU [A](apps-a.json) | 5 / 1 / 0 | 5 / 1 / 0 | 5/6 | 5/6 |
| Strict app CPU [B](apps-b.json) | 5 / 1 / 0 | 5 / 1 / 0 | 5/6 | 5/6 |
| Descriptive elapsed [A](full-a.json) | 26 / 0 / 15 | 32 / 0 / 9 | 23/41 | 19/41 |
| Descriptive elapsed [B](full-b.json) | 27 / 0 / 14 | 32 / 0 / 9 | 24/41 | 19/41 |

## Changes from the earlier Linux snapshot

Each cell shows Vela’s two run medians in milliseconds. The two builds were measured in separate sessions. Cloud scheduling and machine load can affect the measurements. The strict verdicts compare languages within a run.

| Workload | Clock | Earlier A / B | Current A / B |
| --- | --- | ---: | ---: |
| `utf8_validate_16mb` | Elapsed | 16.7335 / 18.3821 | 1.4600 / 1.3447 |
| `particles` | Elapsed | 429.0315 / 447.7828 | 16.2253 / 15.4875 |
| `ledger` | Child CPU | 8.2765 / 8.0910 | 4.4055 / 4.7950 |
| `remainder` | Thread CPU | 8.5508 / 9.9824 | 7.8482 / 7.9254 |
| `hailstone` | Thread CPU | 5.0949 / 5.8566 | 3.0724 / 3.2524 |
| `smooth` | Thread CPU | 5.6239 / 5.7760 | 3.3883 / 3.5571 |
| `structs` | Thread CPU | 4.6795 / 5.0549 | 4.6511 / 4.6999 |

## Strict kernel CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/26.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `fib` | A | 0.27174 | 3.07131 | 3.21811 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.27291 | 3.09973 | 3.06772 | win · 1.19e-07 | win · 1.19e-07 |
| `lcg` | A | 0.09791 | 0.77043 | 0.78669 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.09729 | 0.77816 | 0.77079 | win · 1.19e-07 | win · 1.19e-07 |
| `remainder` | A | 7.84823 | 7.74237 | 7.71508 | inconclusive · 1 | inconclusive · 0.839 |
|  | B | 7.92542 | 7.69840 | 7.93783 | inconclusive · 0.541 | inconclusive · 0.152 |
| `hailstone` | A | 3.07240 | 3.16023 | 3.90481 | inconclusive · 0.541 | win · 0.00154 |
|  | B | 3.25239 | 3.10225 | 4.00788 | inconclusive · 0.0639 | win · 2.98e-06 |
| `strings` | A | 1.38759 | 2.47828 | 3.60090 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.39945 | 2.50831 | 3.58481 | win · 1.19e-07 | win · 1.19e-07 |
| `structs` | A | 4.65107 | 4.71300 | 4.60806 | inconclusive · 0.541 | inconclusive · 0.0639 |
|  | B | 4.69991 | 4.71383 | 4.72730 | inconclusive · 0.307 | inconclusive · 0.307 |
| `heap` | A | 1.70239 | 3.33680 | 3.23258 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.74194 | 3.30869 | 3.31307 | win · 1.19e-07 | win · 1.19e-07 |
| `modules` | A | 0.03584 | 1.18963 | 1.06895 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.03549 | 1.23710 | 1.12348 | win · 1.19e-07 | win · 1.19e-07 |
| `signed` | A | 2.09731 | 2.88968 | 2.97496 | win · 1.19e-07 | win · 2.98e-06 |
|  | B | 2.11632 | 2.91414 | 3.02206 | win · 1.19e-07 | win · 1.19e-07 |
| `smooth` | A | 3.38828 | 3.50731 | 3.37408 | inconclusive · 0.0639 | inconclusive · 0.839 |
|  | B | 3.55713 | 3.60578 | 3.53770 | inconclusive · 1 | inconclusive · 0.541 |
| `window` | A | 2.12538 | 3.19561 | 3.11944 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 2.19415 | 3.28004 | 3.43408 | win · 1.19e-07 | win · 1.19e-07 |
| `counts` | A | 1.87813 | 4.46851 | 3.16330 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.97475 | 4.37128 | 3.23531 | win · 1.19e-07 | win · 2.98e-06 |
| `packets` | A | 0.80694 | 1.76432 | 1.75254 | win · 3.59e-05 | win · 3.59e-05 |
|  | B | 0.79157 | 1.76079 | 1.80863 | win · 1.19e-07 | win · 1.19e-07 |

## Strict app CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/24.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `textstat` | A | 4.99900 | 8.56750 | 8.11950 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 5.21250 | 8.56650 | 8.34250 | win · 1.86e-09 | win · 1.86e-09 |
| `ledger` | A | 4.40550 | 5.92100 | 6.11600 | win · 1.86e-09 | win · 5.77e-08 |
|  | B | 4.79500 | 6.22950 | 6.28300 | win · 8.68e-07 | win · 1.86e-09 |
| `manifest` | A | 2.18600 | 3.19350 | 2.97100 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 2.29350 | 3.43200 | 3.25000 | win · 1.86e-09 | win · 8.68e-07 |
| `balance` | A | 19.10950 | 21.38650 | 21.02750 | win · 5.95e-05 | win · 5.95e-05 |
|  | B | 20.19700 | 22.16200 | 22.66450 | win · 5.95e-05 | win · 8.68e-07 |
| `tokens` | A | 1.64450 | 1.84700 | 2.08700 | win · 0.000325 | win · 5.77e-08 |
|  | B | 1.65600 | 1.85600 | 2.08650 | win · 5.95e-05 | win · 8.43e-06 |
| `expenses` | A | 16.80800 | 16.38550 | 17.01250 | inconclusive · 0.856 | inconclusive · 0.585 |
|  | B | 17.38400 | 17.07200 | 18.10950 | inconclusive · 0.585 | inconclusive · 0.2 |

## Descriptive elapsed

Elapsed times are medians in milliseconds. Lower, equal and higher compare Vela with the indicated rival using unrounded medians.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | A | 1.80222 | 1.53695 | 1.59054 | higher | higher |
|  | B | 1.96887 | 2.21396 | 1.94964 | lower | higher |
| `bytes_eq` | A | 1.47024 | 0.78718 | 0.73548 | higher | higher |
|  | B | 1.13257 | 0.76504 | 0.88985 | higher | higher |
| `str_split_lines` | A | 1.19344 | 1.44804 | 1.48739 | lower | lower |
|  | B | 1.14928 | 1.65953 | 1.99514 | lower | lower |
| `u64_to_str` | A | 130.05458 | 62.46698 | 67.07507 | higher | higher |
|  | B | 114.28118 | 66.97092 | 64.17324 | higher | higher |
| `str_to_u64` | A | 3.15004 | 2.78354 | 5.29078 | higher | lower |
|  | B | 2.90329 | 2.26733 | 5.10276 | higher | lower |
| `hex_encode` | A | 0.49467 | 0.46994 | 0.80812 | higher | lower |
|  | B | 0.51004 | 0.60286 | 0.65016 | lower | lower |
| `hex_decode` | A | 1.09420 | 0.60947 | 1.00032 | higher | higher |
|  | B | 0.88447 | 0.67834 | 0.96126 | higher | lower |
| `json_parse` | A | 3.27129 | 4.55222 | 24.36671 | lower | lower |
|  | B | 3.04622 | 4.55947 | 24.05600 | lower | lower |
| `blake3_16mb` | A | 3.98885 | 6.32449 | 3.85918 | lower | higher |
|  | B | 3.98428 | 6.72204 | 3.77013 | lower | higher |
| `arena_alloc_20k` | A | 0.59044 | 0.67543 | 0.59549 | lower | lower |
|  | B | 0.60025 | 0.54078 | 0.64386 | higher | lower |
| `interner_100k` | A | 2.03192 | 1.89881 | 14.77097 | higher | lower |
|  | B | 1.80990 | 2.03718 | 11.08618 | lower | lower |
| `bitset_and` | A | 0.31674 | 0.21279 | 0.35252 | higher | lower |
|  | B | 0.29368 | 0.22070 | 0.21089 | higher | higher |
| `map_u64_lookup` | A | 0.21034 | 1.01309 | 1.27304 | lower | lower |
|  | B | 0.18281 | 0.96466 | 1.21804 | lower | lower |
| `map_str_insert` | A | 5.47275 | 4.88860 | 14.21759 | higher | lower |
|  | B | 3.87223 | 4.50695 | 16.63834 | lower | lower |
| `diff_10k` | A | 4.16984 | 5.46223 | 6.63888 | lower | lower |
|  | B | 4.40994 | 5.02975 | 6.88926 | lower | lower |
| `str_push` | A | 0.05737 | 1.15804 | 0.71034 | lower | lower |
|  | B | 0.05767 | 1.12326 | 0.83190 | lower | lower |
| `map_count_words` | A | 9.21240 | 14.41772 | 16.55113 | lower | lower |
|  | B | 9.87580 | 14.82916 | 17.73325 | lower | lower |
| `vec_sort_str` | A | 1.25716 | 3.54545 | 4.01403 | lower | lower |
|  | B | 1.17650 | 3.86409 | 4.13284 | lower | lower |
| `str_join` | A | 18.57917 | 24.04684 | 20.65015 | lower | lower |
|  | B | 20.17193 | 24.17860 | 20.88886 | lower | lower |
| `vec_sort_u64` | A | 1.57854 | 1.80171 | 4.47745 | lower | lower |
|  | B | 1.65693 | 1.98086 | 4.49513 | lower | lower |
| `bytes_push` | A | 0.38404 | 2.75884 | 4.48402 | lower | lower |
|  | B | 0.36142 | 2.38890 | 4.32167 | lower | lower |
| `map_insert_u64` | A | 24.99432 | 39.87034 | 144.87264 | lower | lower |
|  | B | 23.60159 | 38.60333 | 133.96219 | lower | lower |
| `vec_index_write` | A | 0.00264 | 1.48535 | 1.34573 | lower | lower |
|  | B | 0.00265 | 1.28232 | 1.31612 | lower | lower |
| `vec_push_pop` | A | 6.60685 | 9.98317 | 24.25237 | lower | lower |
|  | B | 7.54585 | 9.64168 | 25.53028 | lower | lower |
| `vec_push` | A | 4.88811 | 4.02755 | 18.53812 | higher | lower |
|  | B | 4.49853 | 3.85152 | 18.01110 | higher | lower |
| `heapsort` | A | 184.46335 | 193.99406 | 150.45332 | lower | higher |
|  | B | 183.63987 | 183.11666 | 150.29645 | higher | higher |
| `nbody` | A | 120.87526 | 100.31790 | 150.01754 | higher | lower |
|  | B | 132.78375 | 99.20602 | 150.65952 | higher | lower |
| `particles` | A | 16.22529 | 134.63502 | 127.80665 | lower | lower |
|  | B | 15.48746 | 137.98268 | 127.02007 | lower | lower |
| `hashmap` | A | 10.32954 | 25.33293 | 24.99756 | lower | lower |
|  | B | 8.53429 | 20.80052 | 22.14901 | lower | lower |
| `ast_enum_fold` | A | 5.88999 | 5.82809 | 6.63650 | higher | lower |
|  | B | 6.06543 | 6.72044 | 6.49704 | lower | lower |
| `closure_hof_chain` | A | 1.68461 | 1.71914 | 1.69746 | lower | lower |
|  | B | 1.74439 | 1.66367 | 1.88313 | higher | lower |
| `fails_propagate` | A | 1.80932 | 4.88637 | 5.91177 | lower | lower |
|  | B | 1.95235 | 4.87048 | 5.97923 | lower | lower |
| `service_dispatch` | A | 9.64286 | 9.77634 | 10.15696 | lower | lower |
|  | B | 9.40365 | 9.68777 | 9.26516 | lower | higher |
| `alloc_churn_mixed` | A | 32.71026 | 41.10387 | 36.59678 | lower | lower |
|  | B | 32.54359 | 41.50320 | 34.34058 | lower | lower |
| `nested_map_vec_mut` | A | 9.96216 | 15.85445 | 8.42093 | lower | higher |
|  | B | 8.37195 | 11.26737 | 8.52987 | lower | lower |
| `bytes_find_any` | A | 52.99904 | 21.38703 | 23.69597 | higher | higher |
|  | B | 48.47478 | 19.19574 | 24.51709 | higher | higher |
| `utf8_validate_16mb` | A | 1.46003 | 2.19929 | 2.01236 | lower | lower |
|  | B | 1.34467 | 1.82939 | 1.89168 | lower | lower |
| `f64_parse_and_fmt` | A | 9.05120 | 7.11031 | 9.39974 | higher | lower |
|  | B | 9.65038 | 6.36067 | 8.76640 | higher | higher |
| `wire_varint_codec` | A | 17.53375 | 21.10280 | 23.15039 | lower | lower |
|  | B | 17.80108 | 20.17089 | 23.04166 | lower | lower |
| `zstd_decompress` | A | 7.69072 | 6.91905 | 7.08370 | higher | higher |
|  | B | 6.99140 | 6.69833 | 7.05920 | higher | lower |
| `sha256_16mb` | A | 13.64366 | 14.18163 | 15.63490 | lower | lower |
|  | B | 14.19517 | 13.95484 | 14.29336 | higher | lower |

## Reading the results

The kernel and app columns give **wins / inconclusive / losses** from Vela’s perspective. A win requires at least 3% lower median CPU time and a two-sided paired sign test meeting the corrected threshold. A loss uses the opposite direction. A strict suite pass requires every comparison to win. The 41-row columns give **lower / equal / higher** elapsed medians. These elapsed rankings are descriptive, with no CPU verdict.

- The 13 kernels use the same native driver and 819 independent correctness cases. Each pair of languages ran on the same inputs over 24 rounds balanced across the six orders. The driver reports median thread CPU per call and checks all timed answers.
- The six apps use 84 checks per language and a fresh process for every timed invocation. The runner cycles through all six orders five times, with the original 0.05/24 correction. Child user plus system CPU includes startup. All app builds and invocations ran with the same affinity on logical CPU 2. Tokens uses 1,009 synthetic entries. Expenses verifies persisted rows outside the clock. Linux peak RSS can include inherited launcher memory.
- Each of the 41 [pinned workloads](../../upstream/full/README.md) runs in all six language orders. Each process takes the median of five calls. Each cell shows the median of the six process medians, excluding startup and fixture generation. Every checksum must match. These workloads include runtime and library choices such as BLAKE3, Zstandard, OpenSSL and decimal formatting.

## Implementation and verification

The [Vela optimizer](../../../packages/vela/bootstrap/peepholes.vel) selects adjacent instruction rewrites and decides when to replace a conditional reduction with identity operands. The Vela expression checker handles `pop` and `joinText`. The seed and both stages produced matching assembly for 39 modules and four reference programs. The seed and stage 2 each passed 150 native tests with two Darwin-only skips. All six rebuild checks passed. Reusing the cached Rust host while blocking `rustc` produced a byte-identical stage 2 executable. A fresh build still requires Rust.

- [UTF-8](../../../packages/vela/src/runtime/x86_utf8.c) checks overlapping byte history in 64-byte AVX-512 or 32-byte AVX2 vectors. Short inputs and tails stay within bounds. The independent scalar oracle tested 36,825,480 calls per configuration, including NUL handling, truncated input and protected page boundaries.
- [Row sweeps](../../../packages/vela/src/x86/rows.rs) keep four or eight independent rows in registers across steps. A combined predicate bypasses updates only if no lane needs one. Unrecognized or partial groups retain the checked loop. A scalar reference verified the actual particle computation for 55 combinations of row and step counts.
- [Signed decimal scanning](../../../packages/vela/src/x86/integer.h) inlines short delimited tokens using SSSE3. The general parser handles long numbers, overflow and inputs with fewer than eight readable bytes. The Ledger source and both rival executables match the baseline.
- The x86 backend preserves arithmetic-only floating-point temporaries in their natural register class, selects narrower unsigned division when both operands fit and emits a mask for conditional increments. The [existing general optimizations](../../README.md#work-the-compiler-can-remove) can combine 64 recurrence steps, collapse periodic sums and remove overwritten stores. Only the last 4,096 of four million writes affect `vec_index_write`.

## Host and replay

Native Intel Xeon Platinum 8573C, Linux x86-64 with a four-CPU quota. The Vela backend uses GCC 14.2 at `-O3 -march=native` with floating-point contraction disabled. Blood 0.0.24 uses `--release --opt 3` and `BLOOD_CPU=native`. Rust 1.101.0 uses optimized builds with `target-cpu=native`. System SQLite is 3.46.1 and Python uses SQLite 3.53.1 for fixture creation and verification. Each JSON records toolchains and raw observations. All timing suites ran serially.

From the checkout root, recompute the comparisons and verify the tables without starting any timers.

```sh
python3 -B bench/results/v0.8-linux-optimizer/replay.py --check
```

For new measurements use the [Linux setup](../../README.md#native-linux-x86-64) and fresh output paths. The first kernel run used `VELA_STAGE=2 ./vela verify --json .build/candidate.json` and the second used `./vela bench --strict` with the same stage. Each kernel run was followed by `taskset -c 2 python3 -B apps/bench.py --three-way --strict` and then `python3 -B bench/upstream/full/run.py`, saving each report separately with `--json`. A strict miss exits 2 and still saves the samples.
