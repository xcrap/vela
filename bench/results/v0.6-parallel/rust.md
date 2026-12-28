# Vela versus Rust

Apple M4 Pro · macOS 27.2.1 · rustc 1.98.1 (48a229cea 2026-09-01)

Each percentage is Vela’s median time divided by Rust’s median time, minus one. Negative is faster for Vela. Strict CPU results require a CPU gap of at least 3% relative to the rival and a corrected paired sign test. Both runs must agree. Elapsed time is descriptive. The suites overlap and have no combined score.

## Fresh processes

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| textstat | -56.14% | -59.26% | Vela | -46.93% | -47.15% |
| ledger | -10.68% | -15.23% | Vela | -8.51% | -12.03% |
| manifest | -21.46% | -22.41% | Vela | -17.67% | -14.28% |
| balance | -4.30% | -4.64% | changed | -2.90% | -4.26% |
| tokens | -6.28% | -18.40% | changed | +0.52% | -8.17% |
| expenses | -4.35% | -6.71% | Vela | -5.03% | -5.92% |
| http | -6.12% | -6.04% | changed | -1.75% | -2.50% |
| http-patch | -6.51% | -7.62% | Vela | -3.44% | -6.29% |
| tcp | -14.68% | -14.09% | Vela | -8.57% | -8.77% |
| fanout | -17.09% | -18.82% | Vela | -1.65% | -8.23% |

Vela won 7 of 10 twice. Rust won 0 twice. 0 stayed inconclusive and 3 changed verdict.

## SQLite notebook server

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| 1 worker | -14.89% | -15.34% | Vela | -9.33% | -9.67% |
| 4 workers | -11.65% | -14.65% | Vela | -3.39% | -0.59% |

Vela won 2 of 2 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

Server CPU includes all workers. Wall time per request is batch time divided by 64, a measure of throughput. These measurements do not show tail latency.

## Additional controlled inputs

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| expenses-4096 | -2.72% | -2.51% | inconclusive | -2.60% | -1.87% |
| expenses-16384 | -2.93% | -2.20% | inconclusive | -2.54% | -1.84% |
| tcp-131089 | -5.87% | -3.43% | inconclusive | -5.36% | -1.04% |
| tcp-12582985 | -22.99% | -21.46% | Vela | -10.57% | -9.30% |

Vela won 1 of 4 twice. Rust won 0 twice. 3 stayed inconclusive and 0 changed verdict.

Expense labels give database page sizes in bytes. Every program started from a copy of the same empty database and imported 4,507 purchases plus 100 updates. TCP labels give the total bytes in one random stream. The client socket settings differ. These tests are separate from the ten apps.

## All 41 pinned Blood workloads

Vela had the lower median on 38, 39, 38, 37 rows respectively. Across all four runs Vela led on 37, Rust led on 2 and 2 had mixed ranks or ties.

Requiring at least 3% less elapsed time than the other program in **each** run leaves 37 for Vela, 0 for Rust and 4 close or mixed. This descriptive check uses no sign test. Each run includes all six language orders, with five calls per process.

| Case | Run 1 | Run 2 | Run 3 | Run 4 | 3% in all four |
| --- | ---: | ---: | ---: | ---: | --- |
| `nbody` | +4.69% | +1.71% | +2.20% | +0.85% | close or mixed |
| `zstd_decompress` | +5.71% | +0.32% | +0.85% | +2.20% | close or mixed |
| `blake3_16mb` | -0.40% | -0.36% | +0.67% | +0.59% | close or mixed |
| `service_dispatch` | +0.04% | -0.07% | -0.22% | +0.05% | close or mixed |
| `bytes_eq` | -6.77% | -3.98% | -3.16% | -3.98% | Vela |
| `heapsort` | -12.99% | -9.01% | -10.00% | -7.67% | Vela |
| `bytes_find_any` | -9.27% | -9.98% | -9.79% | -9.70% | Vela |
| `arena_alloc_20k` | -10.06% | -9.33% | -11.46% | -10.25% | Vela |
| `nested_map_vec_mut` | -11.55% | -13.38% | -11.15% | -11.99% | Vela |
| `hashmap` | -20.38% | -10.80% | -12.91% | -12.60% | Vela |
| `ast_enum_fold` | -5.55% | -14.82% | -16.64% | -11.72% | Vela |
| `sha256_16mb` | -11.22% | -14.51% | -14.50% | -14.65% | Vela |
| `str_join` | -24.67% | -23.31% | -23.07% | -23.48% | Vela |
| `wire_varint_codec` | -21.98% | -25.51% | -26.23% | -25.98% | Vela |
| `f64_parse_and_fmt` | -27.71% | -25.24% | -26.23% | -26.20% | Vela |
| `vec_sum_i64` | -27.47% | -22.67% | -26.26% | -28.68% | Vela |
| `hex_encode` | -40.49% | -30.84% | -30.06% | -29.57% | Vela |
| `map_count_words` | -30.75% | -31.02% | -30.85% | -30.85% | Vela |
| `alloc_churn_mixed` | -31.02% | -30.94% | -31.59% | -30.44% | Vela |
| `closure_hof_chain` | -34.13% | -32.90% | -33.23% | -33.88% | Vela |
| `fails_propagate` | -37.82% | -37.21% | -37.49% | -36.83% | Vela |
| `utf8_validate_16mb` | -41.96% | -44.07% | -43.81% | -44.26% | Vela |
| `map_str_insert` | -42.40% | -44.87% | -45.77% | -45.05% | Vela |
| `diff_10k` | -50.41% | -46.50% | -47.29% | -47.67% | Vela |
| `bitset_and` | -54.62% | -52.07% | -52.14% | -53.12% | Vela |
| `vec_sort_str` | -54.61% | -56.71% | -56.24% | -54.95% | Vela |
| `u64_to_str` | -54.91% | -56.08% | -56.22% | -56.50% | Vela |
| `particles` | -58.42% | -57.59% | -57.48% | -57.73% | Vela |
| `str_split_lines` | -70.47% | -65.61% | -67.73% | -66.74% | Vela |
| `vec_sort_u64` | -69.15% | -68.74% | -69.04% | -69.14% | Vela |
| `str_to_u64` | -72.49% | -73.42% | -73.39% | -73.13% | Vela |
| `interner_100k` | -74.16% | -73.58% | -74.14% | -74.38% | Vela |
| `hex_decode` | -76.32% | -76.04% | -75.97% | -76.16% | Vela |
| `map_insert_u64` | -77.23% | -78.21% | -78.31% | -78.12% | Vela |
| `str_push` | -81.97% | -81.34% | -81.58% | -81.69% | Vela |
| `json_parse` | -84.47% | -82.19% | -82.42% | -83.06% | Vela |
| `map_u64_lookup` | -85.92% | -84.82% | -85.54% | -85.12% | Vela |
| `vec_push_pop` | -83.34% | -85.65% | -85.43% | -85.69% | Vela |
| `bytes_push` | -90.00% | -90.72% | -90.40% | -90.80% | Vela |
| `vec_push` | -92.95% | -92.09% | -91.95% | -91.59% | Vela |
| `vec_index_write` | -99.84% | -99.85% | -99.85% | -99.85% | Vela |

## Three Blood workloads with separate CPU measurements

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| vec_sum_i64 | -24.87% | -23.90% | Vela |
| u64_to_str | -89.41% | -89.32% | Vela |
| vec_index_write | -99.86% | -99.86% | Vela |

Vela won 3 of 3 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Vela kernels

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| fib | -92.55% | -92.53% | Vela |
| lcg | -98.43% | -98.44% | Vela |
| remainder | -19.03% | -18.39% | Vela |
| hailstone | -20.74% | -21.11% | Vela |
| strings | -78.90% | -78.10% | Vela |
| structs | -20.45% | -20.08% | Vela |
| heap | -63.37% | -63.93% | Vela |
| modules | -97.11% | -97.10% | Vela |
| signed | -11.17% | -11.29% | Vela |
| smooth | -20.80% | -21.81% | Vela |
| window | -43.58% | -43.27% | Vela |
| counts | -67.24% | -66.97% | Vela |
| packets | -73.41% | -72.45% | Vela |

Vela won 13 of 13 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Build observations

Both compilers were already built. The first run supplies file sizes and the two runs supply the midpoint of the two build times. These observations exclude installed libraries. They say little about incremental builds or editor latency.

| Case | Vela KiB | Rust KiB | Vela ms | Rust ms |
| --- | ---: | ---: | ---: | ---: |
| textstat | 34.5 | 478.5 | 67.8 | 145.2 |
| ledger | 34.6 | 480.0 | 72.8 | 154.9 |
| manifest | 51.4 | 522.5 | 73.2 | 2240.4 |
| balance | 35.7 | 461.4 | 67.8 | 117.9 |
| tokens | 51.9 | 523.8 | 73.9 | 3207.3 |
| expenses | 87.8 | 445.6 | 108.0 | 2091.9 |
| http | 34.9 | 34.6 | 67.0 | 134.1 |
| http-patch | 71.6 | 71.2 | 79.5 | 122.1 |
| tcp | 51.8 | 479.2 | 57.5 | 121.9 |
| fanout | 69.2 | 490.1 | 62.1 | 210.5 |
