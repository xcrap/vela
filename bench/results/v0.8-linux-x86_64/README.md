# Vela 0.8 development on Linux x86-64

Native cloud measurements on an Intel Xeon Platinum 8573C with a four-CPU quota. These reports cover two compiler revisions. Both strict CPU gates failed. The runtime samples cannot establish compiler speed or isolate the effect of an individual compiler change.

| Compiler and suite | vs Blood | vs Rust | Ahead of both |
| --- | ---: | ---: | ---: |
| Stage 2, [13 kernels](stage2-kernels.json) | 9 / 1 / 3 | 9 / 1 / 3 | 9/13 |
| Stage 2, [6 apps, A](stage2-apps.json) | 2 / 3 / 1 | 5 / 0 / 1 | 2/6 |
| Stage 2, [6 apps, B](stage2-apps-repeat.json) | 3 / 2 / 1 | 4 / 1 / 1 | 3/6 |
| Stage 2, [41 workloads](stage2-full.json) | 23 / 0 / 18 | 30 / 0 / 11 | 21/41 |
| Seed, [13 kernels](seed-kernels.json) | 9 / 2 / 2 | 9 / 1 / 3 | 9/13 |
| Seed, [41 workloads](seed-full.json) | 25 / 0 / 16 | 27 / 0 / 14 | 20/41 |

For kernels and apps, the three counts are **win / inconclusive / loss** under the strict CPU rule. For the 41 workloads they are **lower / equal / higher** elapsed medians. A lower elapsed median is descriptive. All comparisons are from Vela’s perspective.

## What was measured

- Seed compiler at `b70fd895401b26b7ef39013bb0c1cd8f69feaf0e` with `VELA_STAGE=0`. The app attempt stopped after an invalid resource reading while running Manifest. It produced no report or app verdicts.
- Rebuilt compiler at `30215935e67ed9d932fcbaa307c67dbc58f44935` with `VELA_STAGE=2`. The seed and both rebuilds agreed on assembly for all 38 Vela modules, Islands, Expenses, Tokens and the 41-workload program.
- GNU/Linux with glibc 2.41, GCC 14.2, Clang 19.1.7, Rust 1.101.0, Blood 0.0.24 and system SQLite 3.46.1. Python generated fixtures and checked database rows with SQLite 3.53.1. The Linux backend emits GNU C from checked Vela instructions and runs GCC at `-O3 -march=native` with floating-point contraction disabled. Rust uses optimized native release builds and Blood uses `--release --opt 3` and `BLOOD_CPU=native`. See the raw files for build and input fingerprints.
- Runs were serial. Scheduling on a shared cloud host can affect medians. No Mac or emulated samples are included. Each row uses the original workload and checks its answer. The CPU tables retain the 3% margin and two-sided paired sign test. An inconclusive row misses the margin, the corrected significance threshold or both. The result is a strict pass only if every comparison wins.
- [General optimizations](../../README.md#work-the-compiler-can-remove) can combine 64 wrapping recurrence updates, collapse a periodic sum and remove overwritten stores. The x86 backend uses scalar fallback loops for the optional ARM64 packed-row, sweep and repeated floating-point hints. The kernels include the Blood ABI trap check.
- The [41 workloads](../../upstream/full/README.md) include libraries and different data structures. The Linux Vela build uses stock BLAKE3 C, OpenSSL, system Zstandard and C++ numeric conversion helpers. The [apps](../../../apps/README.md) also differ in parsing and SQLite configuration. Results include those choices.

## Compiler verification

On the second revision the seed and stage 2 each passed 134 native tests with two Darwin-only TCP tests skipped. Six cache and rebuild tests passed. With `rustc` blocked, the cached Rust host rebuilt all 38 Vela modules twice. The rebuilt executable matched stage 2 byte for byte (SHA-256 `36e925e52e0622d238dcc64ce874c5ffa13819a96b081280478bfaf2b6ca4ae9`) and ran Islands. A fresh checkout still needs Rust and the Linux x86-64 backend still needs GCC.

## Thread CPU per kernel call

The C driver checks 819 edge cases and every timed result. It balances all six orders over 24 paired rounds and divides thread CPU time by calls per batch. The per-comparison threshold is 0.05/26.

Both reports have matching environment and worker fingerprints.
**9/13** workloads beat both rivals under the strict rule in both runs.

In stage 2, `remainder`, `hailstone` and `smooth` lost to both rivals. Vela’s median CPU time on `structs` was less than 3% below each rival’s and the paired tests missed the threshold.

### Stage 2 · 13 kernels

[Raw report](stage2-kernels.json) recorded at 2026-12-29T13:57:47.202158+00:00.

Strict gate **failed**. The comparison cells give the verdict, Vela/rival median ratio and paired p-value.

| Workload | Vela ms | Blood ms | Rust ms | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.30567 | 3.32159 | 3.55021 | win · 0.092× · 1.19e-07 | win · 0.086× · 1.19e-07 |
| `lcg` | 0.11276 | 0.84768 | 0.90644 | win · 0.133× · 1.19e-07 | win · 0.124× · 1.19e-07 |
| `remainder` | 9.98241 | 8.40112 | 8.81753 | loss · 1.188× · 0.00154 | loss · 1.132× · 0.00154 |
| `hailstone` | 5.85657 | 3.29021 | 4.42936 | loss · 1.780× · 1.19e-07 | loss · 1.322× · 2.98e-06 |
| `strings` | 1.46385 | 2.87113 | 3.86438 | win · 0.510× · 1.19e-07 | win · 0.379× · 1.19e-07 |
| `structs` | 5.05491 | 5.19111 | 5.20589 | inconclusive · 0.974× · 0.0227 | inconclusive · 0.971× · 0.152 |
| `heap` | 1.88924 | 3.61411 | 3.42459 | win · 0.523× · 1.19e-07 | win · 0.552× · 1.19e-07 |
| `modules` | 0.03869 | 1.29503 | 1.23109 | win · 0.030× · 1.19e-07 | win · 0.031× · 1.19e-07 |
| `signed` | 2.22449 | 3.39035 | 3.18374 | win · 0.656× · 2.98e-06 | win · 0.699× · 2.98e-06 |
| `smooth` | 5.77597 | 3.87763 | 3.70408 | loss · 1.490× · 2.98e-06 | loss · 1.559× · 1.19e-07 |
| `window` | 2.40366 | 3.61551 | 3.43337 | win · 0.665× · 3.59e-05 | win · 0.700× · 2.98e-06 |
| `counts` | 2.25919 | 4.90130 | 3.57571 | win · 0.461× · 1.19e-07 | win · 0.632× · 1.19e-07 |
| `packets` | 0.86259 | 1.87416 | 1.89591 | win · 0.460× · 3.59e-05 | win · 0.455× · 3.59e-05 |

### Seed · 13 kernels

[Raw report](seed-kernels.json) recorded at 2026-12-29T13:49:23.586559+00:00.

Strict gate **failed**. The comparison cells give the verdict, Vela/rival median ratio and paired p-value.

| Workload | Vela ms | Blood ms | Rust ms | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.27340 | 3.22641 | 2.97589 | win · 0.085× · 1.19e-07 | win · 0.092× · 1.19e-07 |
| `lcg` | 0.09708 | 0.80745 | 0.78832 | win · 0.120× · 1.19e-07 | win · 0.123× · 1.19e-07 |
| `remainder` | 8.55077 | 7.86980 | 7.71512 | inconclusive · 1.087× · 0.0227 | loss · 1.108× · 0.000277 |
| `hailstone` | 5.09492 | 3.07139 | 3.85178 | loss · 1.659× · 1.19e-07 | loss · 1.323× · 2.98e-06 |
| `strings` | 1.43058 | 2.46895 | 3.49961 | win · 0.579× · 1.19e-07 | win · 0.409× · 1.19e-07 |
| `structs` | 4.67947 | 4.64906 | 4.64236 | inconclusive · 1.007× · 0.541 | inconclusive · 1.008× · 0.839 |
| `heap` | 1.67144 | 3.21951 | 3.25623 | win · 0.519× · 1.19e-07 | win · 0.513× · 1.19e-07 |
| `modules` | 0.03561 | 1.20884 | 1.14230 | win · 0.029× · 1.19e-07 | win · 0.031× · 1.19e-07 |
| `signed` | 2.09851 | 2.97499 | 2.93357 | win · 0.705× · 2.98e-06 | win · 0.715× · 2.98e-06 |
| `smooth` | 5.62386 | 3.39418 | 3.55134 | loss · 1.657× · 1.19e-07 | loss · 1.584× · 2.98e-06 |
| `window` | 2.26719 | 3.18467 | 3.20821 | win · 0.712× · 3.59e-05 | win · 0.707× · 1.19e-07 |
| `counts` | 1.81628 | 4.20511 | 3.17464 | win · 0.432× · 1.19e-07 | win · 0.572× · 1.19e-07 |
| `packets` | 0.81151 | 1.76853 | 1.90781 | win · 0.459× · 1.19e-07 | win · 0.425× · 1.19e-07 |

## Child CPU per app invocation

All 84 checks per language passed, including rejection of bad inputs. Each timed invocation includes process startup and uses child user plus system CPU from Linux `wait4`. All six orders run five times, with the original 0.05/24 correction. The app runner and all three implementations used the same CPU affinity on logical CPU 2. Tokens uses a synthetic export of 1,009 entries. Expenses verifies the imported rows outside the clock. Peak RSS can include launcher memory inherited before exec.

Both reports have matching environment and worker fingerprints.
**2/6** workloads beat both rivals under the strict rule in both runs.

Textstat and Manifest won both comparisons in each run. Ledger lost to both in each run. Balance beat Rust twice and cleared the Blood significance threshold only in B. Tokens beat Rust twice, with inconclusive results against Blood despite lower median CPU time. Expenses beat Rust only in A. The other Expenses comparisons were inconclusive.

### Stage 2 · 6 apps, A

[Raw report](stage2-apps.json) recorded at 2026-12-29T13:58:44.203653+00:00.

Strict gate **failed**. The comparison cells give the verdict, Vela/rival median ratio and paired p-value.

| Workload | Vela ms | Blood ms | Rust ms | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| `textstat` | 6.09400 | 9.43800 | 8.61100 | win · 0.646× · 5.77e-08 | win · 0.708× · 8.43e-06 |
| `ledger` | 8.27650 | 6.71450 | 6.77100 | loss · 1.233× · 5.95e-05 | loss · 1.222× · 0.00143 |
| `manifest` | 2.82250 | 3.68400 | 3.34700 | win · 0.766× · 5.95e-05 | win · 0.843× · 0.00143 |
| `balance` | 21.11250 | 22.41600 | 22.82900 | inconclusive · 0.942× · 0.0161 | win · 0.925× · 0.00143 |
| `tokens` | 1.71000 | 1.84050 | 2.09650 | inconclusive · 0.929× · 0.0614 | win · 0.816× · 8.43e-06 |
| `expenses` | 17.98300 | 18.97850 | 19.08350 | inconclusive · 0.948× · 0.0987 | win · 0.942× · 0.00143 |

### Stage 2 · 6 apps, B

[Raw report](stage2-apps-repeat.json) recorded at 2026-12-29T14:01:44.334806+00:00.

Strict gate **failed**. The comparison cells give the verdict, Vela/rival median ratio and paired p-value.

| Workload | Vela ms | Blood ms | Rust ms | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| `textstat` | 5.89900 | 9.08300 | 8.75500 | win · 0.649× · 5.77e-08 | win · 0.674× · 1.86e-09 |
| `ledger` | 8.09100 | 6.13000 | 6.42050 | loss · 1.320× · 1.86e-09 | loss · 1.260× · 8.68e-07 |
| `manifest` | 2.68300 | 3.50600 | 3.39600 | win · 0.765× · 5.95e-05 | win · 0.790× · 1.86e-09 |
| `balance` | 20.81550 | 23.55750 | 23.03900 | win · 0.884× · 8.43e-06 | win · 0.903× · 0.00143 |
| `tokens` | 1.80800 | 2.14800 | 2.30750 | inconclusive · 0.842× · 0.00522 | win · 0.784× · 8.43e-06 |
| `expenses` | 19.12950 | 18.70350 | 18.36650 | inconclusive · 1.023× · 0.856 | inconclusive · 1.042× · 1 |

## Descriptive elapsed time

For each of the 41 pinned checksums, all three languages run in six balanced orders. Each process takes the median of five calls, excluding fixture generation and startup. The table shows the median of those six process medians. Comparisons use unrounded values.

Both reports have matching environment and worker fingerprints.
**17/41** workloads had lower elapsed medians than both rivals in both runs.
The seed run alone led both rivals on `ast_enum_fold`, `vec_push`, `wire_varint_codec`.
The stage 2 run alone led both rivals on `blake3_16mb`, `map_str_insert`, `nested_map_vec_mut`, `vec_sum_i64`.

The largest relative elapsed gaps in stage 2 were on `utf8_validate_16mb` (8.09× Blood and 9.91× Rust) and `particles` (3.14× and 3.50×). For `vec_index_write`, the optimizer can prove only the last 4,096 of four million writes affect the result. That row measures eliminated work.

### Stage 2 · 41 workloads

[Raw report](stage2-full.json) recorded at 2026-12-29T14:00:46.614987+00:00.

| Workload | Vela ms | Blood ms | Rust ms | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 1.61198 | 1.74906 | 1.97078 | lower | lower |
| `bytes_eq` | 1.30854 | 0.85205 | 0.86053 | higher | higher |
| `str_split_lines` | 1.17951 | 1.79699 | 1.49382 | lower | lower |
| `u64_to_str` | 119.10118 | 68.38699 | 66.52614 | higher | higher |
| `str_to_u64` | 2.83923 | 2.59169 | 5.52735 | higher | lower |
| `hex_encode` | 0.59336 | 0.53992 | 0.71244 | higher | lower |
| `hex_decode` | 1.27348 | 0.68876 | 0.97491 | higher | higher |
| `json_parse` | 3.36660 | 5.15913 | 24.71271 | lower | lower |
| `blake3_16mb` | 3.64370 | 6.55453 | 3.74681 | lower | lower |
| `arena_alloc_20k` | 0.64567 | 0.59801 | 0.62775 | higher | higher |
| `interner_100k` | 1.78695 | 1.94055 | 12.62549 | lower | lower |
| `bitset_and` | 0.28797 | 0.22491 | 0.28608 | higher | higher |
| `map_u64_lookup` | 0.26047 | 1.01814 | 1.21710 | lower | lower |
| `map_str_insert` | 4.70365 | 5.40327 | 15.93622 | lower | lower |
| `diff_10k` | 4.55493 | 5.78558 | 6.73012 | lower | lower |
| `str_push` | 0.05734 | 2.48416 | 0.89268 | lower | lower |
| `map_count_words` | 9.22981 | 14.74708 | 16.66551 | lower | lower |
| `vec_sort_str` | 1.33777 | 3.77179 | 4.27180 | lower | lower |
| `str_join` | 19.75507 | 25.10785 | 22.52089 | lower | lower |
| `vec_sort_u64` | 1.58116 | 1.98926 | 4.27366 | lower | lower |
| `bytes_push` | 0.53269 | 2.82079 | 4.91725 | lower | lower |
| `map_insert_u64` | 26.41568 | 42.82704 | 142.90122 | lower | lower |
| `vec_index_write` | 0.00264 | 1.49301 | 1.38974 | lower | lower |
| `vec_push_pop` | 8.54055 | 9.31601 | 24.72157 | lower | lower |
| `vec_push` | 5.02156 | 4.57121 | 21.20259 | higher | lower |
| `heapsort` | 187.95493 | 204.77268 | 158.01161 | lower | higher |
| `nbody` | 124.69234 | 105.22950 | 146.31245 | higher | lower |
| `particles` | 447.78280 | 142.64534 | 127.76400 | higher | higher |
| `hashmap` | 10.56743 | 22.84424 | 25.23778 | lower | lower |
| `ast_enum_fold` | 6.85156 | 7.40056 | 6.74162 | lower | higher |
| `closure_hof_chain` | 1.78579 | 1.65998 | 1.83616 | higher | lower |
| `fails_propagate` | 1.82242 | 5.18893 | 5.74169 | lower | lower |
| `service_dispatch` | 9.84977 | 9.53481 | 9.98197 | higher | lower |
| `alloc_churn_mixed` | 33.69049 | 41.65734 | 36.09428 | lower | lower |
| `nested_map_vec_mut` | 7.95916 | 12.10418 | 8.34258 | lower | lower |
| `bytes_find_any` | 50.58761 | 21.72422 | 25.28810 | higher | higher |
| `utf8_validate_16mb` | 18.38206 | 2.27283 | 1.85566 | higher | higher |
| `f64_parse_and_fmt` | 9.53207 | 6.57938 | 9.82824 | higher | lower |
| `wire_varint_codec` | 21.09099 | 19.96055 | 23.64381 | higher | lower |
| `zstd_decompress` | 7.72765 | 6.19471 | 8.22587 | higher | lower |
| `sha256_16mb` | 15.56093 | 14.65904 | 14.79281 | higher | higher |

### Seed · 41 workloads

[Raw report](seed-full.json) recorded at 2026-12-29T13:51:21.393410+00:00.

| Workload | Vela ms | Blood ms | Rust ms | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 1.69528 | 1.69033 | 1.88697 | higher | lower |
| `bytes_eq` | 1.30168 | 0.81203 | 0.86783 | higher | higher |
| `str_split_lines` | 1.11599 | 1.61141 | 2.05293 | lower | lower |
| `u64_to_str` | 128.37148 | 74.92899 | 65.27223 | higher | higher |
| `str_to_u64` | 2.82005 | 2.37668 | 5.13210 | higher | lower |
| `hex_encode` | 0.46814 | 0.41980 | 0.83373 | higher | lower |
| `hex_decode` | 0.92133 | 0.63056 | 1.11330 | higher | lower |
| `json_parse` | 3.92518 | 5.46027 | 20.87133 | lower | lower |
| `blake3_16mb` | 4.64756 | 8.92409 | 3.57492 | lower | higher |
| `arena_alloc_20k` | 0.67151 | 0.51084 | 0.64526 | higher | higher |
| `interner_100k` | 1.60008 | 1.80969 | 10.58222 | lower | lower |
| `bitset_and` | 0.23774 | 0.21243 | 0.21245 | higher | higher |
| `map_u64_lookup` | 0.18947 | 0.82107 | 1.42531 | lower | lower |
| `map_str_insert` | 5.41651 | 5.25512 | 15.18604 | higher | lower |
| `diff_10k` | 4.35654 | 5.49593 | 7.33639 | lower | lower |
| `str_push` | 0.05883 | 1.22047 | 0.83389 | lower | lower |
| `map_count_words` | 9.67969 | 15.67225 | 18.27366 | lower | lower |
| `vec_sort_str` | 1.29837 | 3.79103 | 4.16462 | lower | lower |
| `str_join` | 19.66013 | 22.97458 | 21.11180 | lower | lower |
| `vec_sort_u64` | 1.60880 | 1.79286 | 4.60827 | lower | lower |
| `bytes_push` | 0.36421 | 2.62987 | 4.64217 | lower | lower |
| `map_insert_u64` | 22.25356 | 39.37428 | 134.79429 | lower | lower |
| `vec_index_write` | 0.00264 | 1.34497 | 1.37595 | lower | lower |
| `vec_push_pop` | 7.18460 | 8.05604 | 23.46458 | lower | lower |
| `vec_push` | 3.96500 | 5.02095 | 18.05967 | lower | lower |
| `heapsort` | 157.86539 | 182.87644 | 148.33345 | lower | higher |
| `nbody` | 123.68117 | 114.22501 | 150.67288 | higher | lower |
| `particles` | 429.03149 | 130.39030 | 129.11905 | higher | higher |
| `hashmap` | 10.57430 | 22.43146 | 22.13756 | lower | lower |
| `ast_enum_fold` | 5.66119 | 6.76153 | 6.22828 | lower | lower |
| `closure_hof_chain` | 1.66005 | 1.84643 | 1.61624 | lower | higher |
| `fails_propagate` | 1.74896 | 4.82989 | 6.72032 | lower | lower |
| `service_dispatch` | 10.73280 | 9.31590 | 11.36425 | higher | lower |
| `alloc_churn_mixed` | 32.76944 | 39.27846 | 36.91267 | lower | lower |
| `nested_map_vec_mut` | 7.74349 | 10.44532 | 7.48208 | lower | higher |
| `bytes_find_any` | 44.90368 | 18.21998 | 22.28438 | higher | higher |
| `utf8_validate_16mb` | 16.73349 | 1.67115 | 1.53715 | higher | higher |
| `f64_parse_and_fmt` | 8.68644 | 6.01214 | 8.20082 | higher | higher |
| `wire_varint_codec` | 17.12171 | 18.19416 | 20.52689 | lower | lower |
| `zstd_decompress` | 6.76338 | 5.89104 | 6.39747 | higher | higher |
| `sha256_16mb` | 13.49595 | 13.59456 | 13.27395 | lower | higher |

## Replay without running timers

From the checkout root, check the raw samples, comparisons and worker identities for each pair.

```sh
d=bench/results/v0.8-linux-x86_64
python3 -B bench/replay_native.py "$d/seed-kernels.json" "$d/stage2-kernels.json"
python3 -B bench/replay_native.py "$d/seed-full.json" "$d/stage2-full.json"
python3 -B bench/replay_native.py "$d/stage2-apps.json" "$d/stage2-apps-repeat.json"
```

To collect new data follow the [Linux setup](../../README.md#native-linux-x86-64). Use fresh paths and run the suites one at a time. The stage 2 commands were equivalent to the following.

```sh
./vela bootstrap
export VELA_STAGE=2
mkdir -p .build/linux-stage2
./vela verify --json .build/candidate.json
taskset -c 2 python3 -B apps/bench.py --three-way --strict --json .build/linux-stage2/apps.json
python3 -B bench/upstream/full/run.py --json .build/linux-stage2/full.json
taskset -c 2 python3 -B apps/bench.py --three-way --strict --json .build/linux-stage2/apps-repeat.json
```

Use a logical CPU allowed on the host. A strict CPU miss exits 2 and still produces a report. A failed correctness check or invalid measurement stops the comparison.
