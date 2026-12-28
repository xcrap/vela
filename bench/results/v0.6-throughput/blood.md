# Vela versus Blood

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909)

Each percentage is Vela’s median time divided by Blood’s median time, minus one. Negative is faster for Vela. Strict CPU results require a CPU gap of at least 3% relative to the rival and a corrected paired sign test. Both runs must agree. Elapsed time is descriptive. The suites overlap and have no combined score.

## Fresh processes

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| textstat | -36.98% | -39.32% | Vela | -26.40% | -30.28% |
| ledger | -16.76% | -16.97% | Vela | -10.25% | -10.57% |
| manifest | -17.59% | -21.59% | Vela | -13.34% | -14.77% |
| balance | -4.78% | -4.66% | Vela | -3.85% | -4.23% |
| tokens | -16.13% | -11.54% | changed | -10.18% | -5.38% |
| expenses | -4.96% | -4.27% | Vela | -3.79% | -3.52% |
| http | -9.31% | -8.59% | Vela | -5.47% | -5.10% |
| http-patch | -7.36% | -7.46% | Vela | -4.47% | -4.35% |
| tcp | -22.12% | -21.12% | Vela | -7.14% | -7.88% |
| fanout | -32.00% | -32.00% | Vela | -8.29% | -8.94% |

Vela won 9 of 10 twice. Blood won 0 twice. 0 stayed inconclusive and 1 changed verdict.

## SQLite notebook server

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| 1 worker | -15.16% | -14.17% | Vela | -8.67% | -9.81% |
| 4 workers | -11.13% | -12.57% | Vela | -1.49% | -3.82% |

Vela won 2 of 2 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

Server CPU includes all workers. Wall time per request is batch time divided by 64, a measure of throughput. These measurements do not show tail latency.

## Additional controlled inputs

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| expenses-4096 | -1.36% | -1.64% | inconclusive | -0.99% | -2.10% |
| expenses-16384 | -1.76% | -2.04% | inconclusive | -1.25% | -2.19% |
| tcp-131089 | -12.35% | -11.53% | changed | -7.11% | -7.61% |
| tcp-12582985 | -28.00% | -28.13% | Vela | -6.26% | -5.29% |

Vela won 1 of 4 twice. Blood won 0 twice. 2 stayed inconclusive and 1 changed verdict.

Expense labels give database page sizes in bytes. Every program started from a copy of the same empty database and imported 4,507 purchases plus 100 updates. TCP labels give the total bytes in one random stream. The client socket settings differ. These tests are separate from the ten apps.

## All 41 pinned Blood workloads

Vela had the lower median on 38, 39, 39, 39 rows respectively. Across all four runs Vela led on 38, Blood led on 2 and 1 had mixed ranks or ties.

Requiring at least 3% less elapsed time than the other program in **each** run leaves 36 for Vela, 2 for Blood and 3 close or mixed. This descriptive check uses no sign test. Each run includes all six language orders, with five calls per process.

| Case | Run 1 | Run 2 | Run 3 | Run 4 | 3% in all four |
| --- | ---: | ---: | ---: | ---: | --- |
| `blake3_16mb` | +48.27% | +46.84% | +47.21% | +47.40% | Blood |
| `zstd_decompress` | +10.39% | +9.54% | +10.21% | +10.34% | Blood |
| `service_dispatch` | +0.26% | -1.10% | -0.04% | -0.12% | close or mixed |
| `bytes_eq` | -6.74% | -5.69% | -2.28% | -2.37% | close or mixed |
| `str_join` | -3.37% | -4.56% | -4.37% | -4.35% | Vela |
| `arena_alloc_20k` | -2.40% | -6.46% | -4.30% | -5.42% | close or mixed |
| `hashmap` | -5.87% | -7.82% | -10.11% | -7.81% | Vela |
| `f64_parse_and_fmt` | -9.80% | -8.77% | -8.94% | -8.09% | Vela |
| `heapsort` | -10.06% | -11.00% | -10.83% | -10.25% | Vela |
| `nested_map_vec_mut` | -13.06% | -12.61% | -13.73% | -13.16% | Vela |
| `vec_sort_u64` | -14.51% | -14.87% | -13.70% | -13.91% | Vela |
| `sha256_16mb` | -14.75% | -15.47% | -14.76% | -15.08% | Vela |
| `wire_varint_codec` | -16.10% | -15.79% | -13.14% | -15.78% | Vela |
| `interner_100k` | -15.58% | -16.98% | -16.49% | -16.84% | Vela |
| `map_str_insert` | -16.69% | -18.41% | -15.75% | -17.28% | Vela |
| `ast_enum_fold` | -18.54% | -19.03% | -18.71% | -17.60% | Vela |
| `alloc_churn_mixed` | -18.45% | -17.66% | -19.37% | -19.33% | Vela |
| `map_count_words` | -20.95% | -20.85% | -19.71% | -20.75% | Vela |
| `utf8_validate_16mb` | -21.79% | -22.23% | -21.86% | -22.16% | Vela |
| `vec_sum_i64` | -30.61% | -25.97% | -20.56% | -21.25% | Vela |
| `hex_decode` | -24.45% | -27.70% | -24.55% | -25.16% | Vela |
| `hex_encode` | -25.77% | -27.56% | -30.62% | -27.94% | Vela |
| `fails_propagate` | -28.02% | -29.33% | -29.01% | -30.09% | Vela |
| `closure_hof_chain` | -33.27% | -33.28% | -33.30% | -33.52% | Vela |
| `map_insert_u64` | -35.56% | -35.60% | -36.02% | -35.64% | Vela |
| `str_to_u64` | -37.03% | -38.27% | -37.02% | -36.82% | Vela |
| `json_parse` | -37.60% | -35.04% | -37.15% | -37.26% | Vela |
| `u64_to_str` | -40.78% | -40.87% | -40.90% | -40.93% | Vela |
| `nbody` | -41.93% | -41.92% | -41.64% | -41.87% | Vela |
| `diff_10k` | -54.49% | -53.30% | -54.19% | -53.64% | Vela |
| `vec_sort_str` | -58.25% | -57.70% | -57.90% | -57.86% | Vela |
| `bitset_and` | -59.44% | -58.84% | -58.69% | -58.59% | Vela |
| `str_split_lines` | -63.72% | -63.20% | -62.42% | -62.66% | Vela |
| `bytes_find_any` | -73.78% | -73.79% | -73.93% | -73.77% | Vela |
| `vec_push_pop` | -75.84% | -76.08% | -75.88% | -76.24% | Vela |
| `particles` | -77.47% | -77.25% | -77.24% | -77.30% | Vela |
| `map_u64_lookup` | -81.39% | -81.25% | -81.48% | -81.17% | Vela |
| `vec_push` | -82.57% | -82.46% | -81.88% | -82.26% | Vela |
| `str_push` | -88.62% | -88.58% | -88.60% | -88.63% | Vela |
| `bytes_push` | -87.99% | -91.87% | -90.31% | -91.83% | Vela |
| `vec_index_write` | -99.87% | -99.86% | -99.86% | -99.87% | Vela |

## Three Blood workloads with separate CPU measurements

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| vec_sum_i64 | -14.14% | -14.70% | Vela |
| u64_to_str | -41.37% | -41.62% | Vela |
| vec_index_write | -99.86% | -99.86% | Vela |

Vela won 3 of 3 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Vela kernels

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| fib | -92.51% | -92.53% | Vela |
| lcg | -98.44% | -98.44% | Vela |
| remainder | -18.58% | -18.30% | Vela |
| hailstone | -20.90% | -21.07% | Vela |
| strings | -43.42% | -42.49% | Vela |
| structs | -19.80% | -20.09% | Vela |
| heap | -63.62% | -63.58% | Vela |
| modules | -97.13% | -97.13% | Vela |
| signed | -26.31% | -26.44% | Vela |
| smooth | -21.97% | -21.48% | Vela |
| window | -43.32% | -43.49% | Vela |
| counts | -45.80% | -45.13% | Vela |
| packets | -74.45% | -73.91% | Vela |

Vela won 13 of 13 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Build observations

Both compilers were already built. The first run supplies file sizes and the two runs supply the midpoint of the two build times. These observations exclude installed libraries. They say little about incremental builds or editor latency.

| Case | Vela KiB | Blood KiB | Vela ms | Blood ms |
| --- | ---: | ---: | ---: | ---: |
| textstat | 34.5 | 197.4 | 57.7 | 376.7 |
| ledger | 34.6 | 197.4 | 59.0 | 370.3 |
| manifest | 51.4 | 359.3 | 58.1 | 418.1 |
| balance | 35.7 | 181.5 | 56.9 | 353.9 |
| tokens | 51.9 | 262.1 | 61.8 | 451.5 |
| expenses | 87.8 | 343.5 | 99.5 | 3112.9 |
| http | 34.9 | 70.9 | 61.8 | 347.3 |
| http-patch | 88.5 | 107.7 | 65.9 | 342.3 |
| tcp | 51.8 | 377.5 | 59.0 | 465.5 |
| fanout | 69.2 | 410.2 | 59.2 | 503.8 |
