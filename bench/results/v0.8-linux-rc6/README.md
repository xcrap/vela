# Vela 0.8.0-rc.6 on Linux x86-64

Both runs used stage 2 with the source in `f8f2e688bf094e1d3f8bd748ed0693a31ec89489`. The two passes agreed with the reference answers for all 819 kernel checks, 84 app inputs per language and 41 pinned checksums. The timed answers matched too.

The strict kernel results were the same twice. Vela beat both peers on 12 of 13 rows, including Structs. On Hailstone the Blood medians were lower both times and the sign tests were inconclusive. The app runs gave Vela five repeat wins, including Ledger. Expenses was inconclusive against Blood both times and against Rust in B. Its Vela medians were lower in both runs.

The 41 elapsed rows had 28 leads over both rivals per run, 24 in common. Particles and bitset AND led both times. UTF-8 validation beat Blood twice and Rust once. In B, Rust took 1.6295 ms and Vela took 1.6584 ms. Float parsing and formatting beat Rust both times and stayed behind Blood. SHA-256 was slower than both peers twice. Arena allocation and Zstandard were slower than both in A, as were the vector sum and byte equality in B. These are elapsed medians on a shared host.

In the separate upstream CPU comparison ([A](upstream-a.json), [B](upstream-b.json)), the four implementations passed 48 checks before each timed run. Integer formatting and indexed writes met the strict rule in both runs. The vector sum was inconclusive against both rivals twice.

[Kernels](#strict-kernel-cpu) · [Apps](#strict-app-cpu) · [All 41 workloads](#descriptive-elapsed) · [Upstream CPU](#strict-upstream-cpu) · [Method](#method) · [Replay](#host-and-replay)

## Summary

The first two result columns show wins / inconclusive / losses for CPU comparisons and lower / equal / higher medians for elapsed time. The final column counts workloads where Vela led both languages twice.

| Suite and samples | vs Blood | vs Rust | Ahead of both | Ahead in both runs |
| --- | ---: | ---: | ---: | ---: |
| Strict kernel CPU [A](kernels-a.json) | 12 / 1 / 0 | 13 / 0 / 0 | 12/13 | 12/13 |
| Strict kernel CPU [B](kernels-b.json) | 12 / 1 / 0 | 13 / 0 / 0 | 12/13 | 12/13 |
| Strict app CPU [A](apps-a.json) | 5 / 1 / 0 | 6 / 0 / 0 | 5/6 | 5/6 |
| Strict app CPU [B](apps-b.json) | 5 / 1 / 0 | 5 / 1 / 0 | 5/6 | 5/6 |
| Descriptive elapsed [A](full-a.json) | 31 / 0 / 10 | 35 / 0 / 6 | 28/41 | 24/41 |
| Descriptive elapsed [B](full-b.json) | 33 / 0 / 8 | 33 / 0 / 8 | 28/41 | 24/41 |

## Changes from the RC5 snapshot

Each cell shows Vela’s two medians in milliseconds. These snapshots ran in separate sessions on a shared Cloud host. The strict tests compare languages within each run.

| Workload | Clock | RC5 A / B | RC6 A / B |
| --- | --- | ---: | ---: |
| `bitset_and` | Elapsed | 0.2412 / 0.2386 | 0.0689 / 0.0646 |
| `remainder` | Thread CPU | 4.3206 / 4.4411 | 4.1714 / 3.9591 |
| `bytes_eq` | Elapsed | 0.7452 / 0.6338 | 0.6241 / 0.8957 |
| `sha256_16mb` | Elapsed | 13.6137 / 14.3968 | 14.0208 / 14.5933 |
| `hex_decode` | Elapsed | 0.4308 / 0.5553 | 0.5109 / 0.4778 |
| `arena_alloc_20k` | Elapsed | 0.4814 / 0.5769 | 0.6021 / 0.5223 |
| `service_dispatch` | Elapsed | 8.9522 / 8.8180 | 8.8177 / 9.1084 |
| `f64_parse_and_fmt` | Elapsed | 8.5838 / 8.8692 | 7.3597 / 7.6179 |
| `balance` | Child CPU | 18.2490 / 20.5955 | 17.7265 / 17.8835 |
| `closure_hof_chain` | Elapsed | 0.7527 / 0.8125 | 0.7248 / 0.8355 |
| `zstd_decompress` | Elapsed | 6.1719 / 6.7442 | 6.7526 / 6.8902 |
| `u64_to_str` | Elapsed | 38.5805 / 40.8387 | 37.9311 / 39.8241 |
| `utf8_validate_16mb` | Elapsed | 1.3187 / 1.1848 | 1.2481 / 1.6584 |
| `particles` | Elapsed | 15.7161 / 14.8916 | 15.5276 / 15.7407 |
| `ledger` | Child CPU | 4.5140 / 4.5860 | 4.2265 / 4.2945 |
| `expenses` | Child CPU | 15.5830 / 15.9940 | 15.3715 / 15.4270 |
| `tokens` | Child CPU | 1.6845 / 1.6160 | 1.6400 / 1.5340 |
| `hailstone` | Thread CPU | 2.9979 / 3.0693 | 3.1808 / 3.0393 |
| `smooth` | Thread CPU | 2.9200 / 2.9135 | 2.9110 / 2.7864 |
| `structs` | Thread CPU | 4.6948 / 4.6785 | 3.6027 / 3.2565 |

## Strict kernel CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/26.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `fib` | A | 0.27519 | 3.09582 | 3.19629 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.25342 | 2.86695 | 2.90578 | win · 1.19e-07 | win · 1.19e-07 |
| `lcg` | A | 0.09444 | 0.75568 | 0.75685 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.09368 | 0.75153 | 0.72940 | win · 1.19e-07 | win · 1.19e-07 |
| `remainder` | A | 4.17144 | 7.60808 | 7.34315 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 3.95913 | 7.17261 | 7.28409 | win · 2.98e-06 | win · 2.98e-06 |
| `hailstone` | A | 3.18080 | 3.03345 | 3.95947 | inconclusive · 0.152 | win · 1.19e-07 |
|  | B | 3.03930 | 2.89877 | 3.65245 | inconclusive · 0.0227 | win · 1.19e-07 |
| `strings` | A | 1.44759 | 2.39492 | 3.73900 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.31571 | 2.28543 | 3.34610 | win · 1.19e-07 | win · 1.19e-07 |
| `structs` | A | 3.60266 | 4.80259 | 4.71860 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 3.25653 | 4.33494 | 4.34896 | win · 1.19e-07 | win · 1.19e-07 |
| `heap` | A | 1.72514 | 3.23787 | 3.29015 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.58972 | 3.10756 | 2.98595 | win · 1.19e-07 | win · 1.19e-07 |
| `modules` | A | 0.03441 | 1.18952 | 1.09913 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.03337 | 1.08760 | 1.06458 | win · 1.19e-07 | win · 1.19e-07 |
| `signed` | A | 2.09590 | 2.86068 | 2.83345 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 2.02015 | 2.75422 | 2.76756 | win · 2.98e-06 | win · 2.98e-06 |
| `smooth` | A | 2.91103 | 3.41217 | 3.45452 | win · 2.98e-06 | win · 2.98e-06 |
|  | B | 2.78644 | 3.36629 | 3.30489 | win · 2.98e-06 | win · 2.98e-06 |
| `window` | A | 2.19653 | 3.10704 | 3.18241 | win · 2.98e-06 | win · 2.98e-06 |
|  | B | 2.02374 | 2.89258 | 2.94903 | win · 1.19e-07 | win · 1.19e-07 |
| `counts` | A | 1.87172 | 4.24693 | 3.11557 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 1.77864 | 3.98302 | 3.61086 | win · 1.19e-07 | win · 1.19e-07 |
| `packets` | A | 0.80786 | 1.76482 | 1.73571 | win · 1.19e-07 | win · 1.19e-07 |
|  | B | 0.77689 | 1.65540 | 1.69807 | win · 1.19e-07 | win · 1.19e-07 |

## Strict app CPU

Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.
The per-comparison threshold is 0.05/24.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `textstat` | A | 4.54600 | 7.92750 | 7.40500 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 4.56000 | 8.04150 | 7.51250 | win · 1.86e-09 | win · 1.86e-09 |
| `ledger` | A | 4.22650 | 5.42250 | 5.61200 | win · 5.77e-08 | win · 1.86e-09 |
|  | B | 4.29450 | 5.49000 | 5.67600 | win · 8.68e-07 | win · 8.68e-07 |
| `manifest` | A | 1.96300 | 2.98750 | 2.81500 | win · 1.86e-09 | win · 1.86e-09 |
|  | B | 2.03900 | 3.03900 | 2.81850 | win · 1.86e-09 | win · 1.86e-09 |
| `balance` | A | 17.72650 | 19.18150 | 19.67150 | win · 5.95e-05 | win · 0.000325 |
|  | B | 17.88350 | 19.73200 | 19.67950 | win · 8.43e-06 | win · 8.43e-06 |
| `tokens` | A | 1.64000 | 1.86450 | 2.10700 | win · 0.000325 | win · 0.000325 |
|  | B | 1.53400 | 1.70300 | 1.95700 | win · 5.77e-08 | win · 1.86e-09 |
| `expenses` | A | 15.37150 | 15.81150 | 16.26700 | inconclusive · 0.362 | win · 0.00143 |
|  | B | 15.42700 | 15.81950 | 16.24100 | inconclusive · 0.0987 | inconclusive · 0.00522 |

## Descriptive elapsed

Elapsed times are medians in milliseconds. Lower, equal and higher compare Vela with the indicated rival using unrounded medians.

| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | A | 1.38990 | 1.41023 | 1.57905 | lower | lower |
|  | B | 1.64711 | 1.64090 | 1.53040 | higher | higher |
| `bytes_eq` | A | 0.62415 | 0.75637 | 0.63646 | lower | lower |
|  | B | 0.89574 | 0.71982 | 0.73234 | higher | higher |
| `str_split_lines` | A | 1.22274 | 1.57384 | 1.36960 | lower | lower |
|  | B | 1.15599 | 1.48349 | 1.39896 | lower | lower |
| `u64_to_str` | A | 37.93109 | 58.47052 | 55.88981 | lower | lower |
|  | B | 39.82410 | 62.27996 | 60.31654 | lower | lower |
| `str_to_u64` | A | 2.83969 | 2.12999 | 4.55567 | higher | lower |
|  | B | 2.76317 | 2.17782 | 4.78313 | higher | lower |
| `hex_encode` | A | 0.50981 | 0.50586 | 0.68832 | higher | lower |
|  | B | 0.42292 | 0.52563 | 0.63353 | lower | lower |
| `hex_decode` | A | 0.51089 | 0.56548 | 1.06848 | lower | lower |
|  | B | 0.47782 | 0.51115 | 0.82850 | lower | lower |
| `json_parse` | A | 2.78343 | 3.79266 | 20.89716 | lower | lower |
|  | B | 2.77586 | 4.07046 | 21.07139 | lower | lower |
| `blake3_16mb` | A | 3.58645 | 5.76557 | 3.62252 | lower | lower |
|  | B | 3.55859 | 5.61724 | 3.62514 | lower | lower |
| `arena_alloc_20k` | A | 0.60211 | 0.50857 | 0.56351 | higher | higher |
|  | B | 0.52229 | 0.54283 | 0.54341 | lower | lower |
| `interner_100k` | A | 1.87909 | 1.72925 | 10.17875 | higher | lower |
|  | B | 1.74784 | 1.52281 | 10.26291 | higher | lower |
| `bitset_and` | A | 0.06885 | 0.21682 | 0.18799 | lower | lower |
|  | B | 0.06462 | 0.20255 | 0.27628 | lower | lower |
| `map_u64_lookup` | A | 0.15896 | 0.90658 | 1.12468 | lower | lower |
|  | B | 0.15736 | 0.88817 | 1.24097 | lower | lower |
| `map_str_insert` | A | 3.99977 | 4.94709 | 15.98330 | lower | lower |
|  | B | 4.28177 | 4.66536 | 13.56629 | lower | lower |
| `diff_10k` | A | 4.19633 | 5.30835 | 8.69649 | lower | lower |
|  | B | 3.99595 | 5.41888 | 6.06984 | lower | lower |
| `str_push` | A | 0.05865 | 1.14238 | 0.74389 | lower | lower |
|  | B | 0.05853 | 1.14174 | 0.79268 | lower | lower |
| `map_count_words` | A | 9.14696 | 15.50777 | 16.47122 | lower | lower |
|  | B | 9.20393 | 14.92132 | 17.22407 | lower | lower |
| `vec_sort_str` | A | 1.17862 | 3.38705 | 3.92237 | lower | lower |
|  | B | 1.23069 | 3.75306 | 4.47014 | lower | lower |
| `str_join` | A | 19.23712 | 23.36580 | 20.56244 | lower | lower |
|  | B | 20.03446 | 23.30766 | 21.36109 | lower | lower |
| `vec_sort_u64` | A | 1.46020 | 1.87655 | 4.26147 | lower | lower |
|  | B | 1.46066 | 1.94829 | 4.57365 | lower | lower |
| `bytes_push` | A | 0.35299 | 2.50986 | 3.54147 | lower | lower |
|  | B | 0.33208 | 2.68839 | 4.31147 | lower | lower |
| `map_insert_u64` | A | 27.56570 | 36.58060 | 129.98563 | lower | lower |
|  | B | 25.51544 | 40.09523 | 141.03289 | lower | lower |
| `vec_index_write` | A | 0.00265 | 1.25819 | 1.27964 | lower | lower |
|  | B | 0.00264 | 1.43114 | 1.39131 | lower | lower |
| `vec_push_pop` | A | 7.09073 | 8.49912 | 23.70060 | lower | lower |
|  | B | 5.93902 | 7.61134 | 21.26898 | lower | lower |
| `vec_push` | A | 4.19122 | 3.51056 | 17.91878 | higher | lower |
|  | B | 4.32741 | 4.14347 | 17.88006 | higher | lower |
| `heapsort` | A | 176.48159 | 187.51756 | 141.49778 | lower | higher |
|  | B | 167.96447 | 185.85851 | 163.25295 | lower | higher |
| `nbody` | A | 120.61507 | 95.52545 | 144.69168 | higher | lower |
|  | B | 117.66930 | 92.49811 | 146.42987 | higher | lower |
| `particles` | A | 15.52761 | 128.64510 | 116.18357 | lower | lower |
|  | B | 15.74065 | 142.42516 | 119.11743 | lower | lower |
| `hashmap` | A | 9.92013 | 18.67674 | 19.57591 | lower | lower |
|  | B | 8.84155 | 20.72972 | 22.04452 | lower | lower |
| `ast_enum_fold` | A | 5.28836 | 5.91578 | 5.90958 | lower | lower |
|  | B | 5.56063 | 6.17077 | 5.66972 | lower | lower |
| `closure_hof_chain` | A | 0.72477 | 1.51868 | 1.47446 | lower | lower |
|  | B | 0.83551 | 1.52919 | 1.49725 | lower | lower |
| `fails_propagate` | A | 1.67837 | 4.27244 | 5.75591 | lower | lower |
|  | B | 1.68362 | 4.56265 | 5.53024 | lower | lower |
| `service_dispatch` | A | 8.81765 | 8.96588 | 8.60168 | lower | higher |
|  | B | 9.10837 | 9.13717 | 9.10253 | lower | higher |
| `alloc_churn_mixed` | A | 29.26384 | 38.45326 | 32.10608 | lower | lower |
|  | B | 33.38955 | 39.78690 | 32.36026 | lower | higher |
| `nested_map_vec_mut` | A | 7.41749 | 10.26629 | 7.38171 | lower | higher |
|  | B | 7.82267 | 10.86004 | 8.40254 | lower | lower |
| `bytes_find_any` | A | 18.39230 | 16.31055 | 21.94192 | higher | lower |
|  | B | 18.85088 | 20.88149 | 25.00327 | lower | lower |
| `utf8_validate_16mb` | A | 1.24814 | 1.85529 | 1.53076 | lower | lower |
|  | B | 1.65841 | 2.17643 | 1.62946 | lower | higher |
| `f64_parse_and_fmt` | A | 7.35969 | 5.94806 | 8.50197 | higher | lower |
|  | B | 7.61786 | 7.46692 | 8.46853 | higher | lower |
| `wire_varint_codec` | A | 16.47809 | 18.54561 | 21.23360 | lower | lower |
|  | B | 18.67509 | 18.95106 | 22.20973 | lower | lower |
| `zstd_decompress` | A | 6.75260 | 6.03430 | 6.58427 | higher | higher |
|  | B | 6.89023 | 7.44703 | 6.75408 | lower | higher |
| `sha256_16mb` | A | 14.02079 | 13.70569 | 13.88063 | higher | higher |
|  | B | 14.59329 | 14.33791 | 14.37683 | higher | higher |


## Strict upstream CPU

Median thread CPU time per call in milliseconds. C is a supplemental reference.

| Row | Run | Vela | Blood | Rust | C | vs Blood | vs Rust |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | A | 1.6589 | 1.5078 | 1.4819 | 1.5453 | inconclusive | inconclusive |
| `u64_to_str` | A | 40.2460 | 62.7944 | 132.2872 | 152.9889 | win | win |
| `vec_index_write` | A | 0.0030 | 3.0742 | 1.3888 | 2.7074 | win | win |
| `vec_sum_i64` | B | 1.5549 | 1.3997 | 1.5628 | 1.5955 | inconclusive | inconclusive |
| `u64_to_str` | B | 41.4974 | 66.2232 | 141.7903 | 160.3923 | win | win |
| `vec_index_write` | B | 0.0031 | 3.3226 | 1.3716 | 2.7915 | win | win |
## Method

The strict CPU rule requires Vela to beat both rivals on every workload by at least 3% in median CPU time with a corrected two-sided sign test on paired observations. An inconclusive comparison misses that rule. A strict miss exits with code 2 and still saves the samples.

- The 13 kernels use 819 independent C reference checks and 24 rounds of thread CPU time per call. Each of the six possible language orders occurs four times. The independent replay checks seeds, step counts, call counts and answers.
- The six applications use 84 checks per language. Timed runs include startup and use the child’s user plus system CPU. Each language order occurs five times. All three builds and runs use the same affinity on CPU 2. Tokens reads 1,009 synthetic entries. Expenses verifies the imported rows outside the clock.
- The [41 pinned workloads](../../upstream/full/README.md) use the median of six process medians, one process per language per order and five calls per process. Timings exclude fixture generation and process startup. All checksums must match. These results include runtime and library choices such as BLAKE3, Zstandard, OpenSSL and decimal formatting.

- The [compiler changes](../../../docs/0.8-rc6.md) include 45 Vela modules, checked callback expressions, vector and dictionary planning, and narrower wrapping operations on Linux x86-64. The 8,411 loop comparisons and independent seed checks cover both transformed and unchanged loops.
- [Bitset scratch allocation](../../../packages/vela/src/opt/bitsets.rs) can omit the initial zero fill for private storage fully overwritten before a read. Size and allocation checks stay in place. The bitwise computation still reads both input streams. Aliases and observable initialized contents keep the original allocation.
- Vela’s [native C++ adapter](../../upstream/full/native/decimal.hpp) has a direct path for additional uniquely representable decimal fractions. It falls back to the standard formatter on ambiguity. [Byte comparisons](../../upstream/full/test_decimal.cpp) include random inputs, perturbed fractions, large integers and short output buffers. This change affects the comparison adapter, separate from the Vela runtime.
- The [three additional upstream rows](../../upstream/README.md) use the same fixed four million inputs, 48 preflight checks and all 24 native orders. We used the four compiled languages and the original six-test correction for Blood and Rust. C provides a reference. These rows overlap the elapsed comparison and use a different clock. PHP was unavailable.
- The replay checks the kernel inputs and answers, app inputs, outputs and rival binaries, and the 41 workload checksums and rival binaries against [RC5](../v0.8-linux-rc5/README.md). The app source inventory also records changes to the Web package’s tests. The workload fixtures and rival implementations are unchanged.

[Earlier optimizations](../v0.8-linux-rc5/README.md#implementation-and-verification) remain active. Recurrence rewrites can combine steps and remove overwritten stores. Only the last 4,096 of four million writes affect `vec_index_write`. Timings include the effects of those rewrites.

## HTTP integration check

After the two complete runs, [the HTTP integration](https://github.com/xcrap/vela/commit/d8059d85320903ae68faaa77b9ccc2bb5e76c223) updated the package and freestanding runtime. Its additional stage 2 verification finished with 164 tests passing and two Darwin-only skips. The [extra kernel run](kernels-http.json) reproduced the Vela assembly hash and all 26 verdicts from A. Hailstone was inconclusive against Blood and all other comparisons were wins. The strict command returned 2. This check is separate from runs A and B.

```sh
python3 -B bench/replay_native.py bench/results/v0.8-linux-rc6/kernels-http.json
```

## Host and replay

These runs used a native Intel Xeon Platinum 8573C with a four-CPU quota. Stage 2 generated GNU C and GCC 14.2 produced x86-64 code with `-O3 -march=native -ffp-contract=off`. Rust 1.101.0 used optimized builds with `target-cpu=native`. Blood 0.0.24 used `--release --opt 3` and `BLOOD_CPU=native`. The applications linked SQLite 3.46.1. Python used SQLite 3.53.1 for fixture creation and verification.

Reproduce the tables from the eight raw reports and check the previous workload inputs from the checkout root.

```sh
python3 -B bench/results/v0.8-linux-rc6/replay.py --check
```

For fresh runs, follow the [Linux setup](../../README.md#native-linux-x86-64) and choose unused JSON paths. Both passes used `VELA_STAGE=2`. A used `./vela verify --json .build/candidate.json` and B used `./vela bench --strict`. Each kernel comparison was followed by `taskset -c 2 python3 -B apps/bench.py --three-way --strict` and then `python3 -B bench/upstream/full/run.py`, saving each report separately with `--json`. Finally we ran `python3 -B bench/upstream/run.py --native-only --strict` twice, each with a fresh `--json` path. All timing suites ran serially.
