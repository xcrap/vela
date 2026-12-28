# Vela versus Blood

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909)

Each percentage is Vela’s median time divided by Blood’s median time, minus one. Negative is faster for Vela. Strict CPU results require a CPU gap of at least 3% relative to the rival and a corrected paired sign test. Both runs must agree. Elapsed time is descriptive. The suites overlap and have no combined score.

## Fresh processes

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| textstat | -32.27% | -35.31% | Vela | -25.81% | -25.02% |
| ledger | -11.68% | -14.36% | Vela | -8.58% | -10.43% |
| manifest | -19.10% | -18.29% | Vela | -11.70% | -10.43% |
| balance | -1.64% | -5.48% | changed | -3.35% | -4.92% |
| tokens | -0.61% | -11.09% | inconclusive | +1.78% | -4.37% |
| expenses | -4.73% | -4.42% | Vela | -4.17% | -3.51% |
| http | -2.51% | -6.04% | changed | -1.26% | -1.59% |
| http-patch | -7.25% | -5.86% | Vela | -3.70% | -5.45% |
| tcp | -19.52% | -17.65% | Vela | -9.48% | -4.71% |
| fanout | -32.24% | -32.17% | Vela | -5.92% | -7.48% |

Vela won 7 of 10 twice. Blood won 0 twice. 1 stayed inconclusive and 2 changed verdict.

## SQLite notebook server

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| 1 worker | -16.60% | -14.91% | Vela | -10.33% | -8.62% |
| 4 workers | -10.01% | -11.51% | Vela | -4.44% | -0.98% |

Vela won 2 of 2 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

Server CPU includes all workers. Wall time per request is batch time divided by 64, a measure of throughput. These measurements do not show tail latency.

## Additional controlled inputs

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| expenses-4096 | -1.32% | -1.26% | inconclusive | -0.83% | -0.61% |
| expenses-16384 | -0.89% | -1.36% | inconclusive | -0.88% | -0.82% |
| tcp-131089 | -12.87% | -6.89% | inconclusive | -9.19% | -0.72% |
| tcp-12582985 | -26.37% | -25.83% | Vela | -6.21% | -4.08% |

Vela won 1 of 4 twice. Blood won 0 twice. 3 stayed inconclusive and 0 changed verdict.

Expense labels give database page sizes in bytes. Every program started from a copy of the same empty database and imported 4,507 purchases plus 100 updates. TCP labels give the total bytes in one random stream. The client socket settings differ. These tests are separate from the ten apps.

## All 41 pinned Blood workloads

Vela had the lower median on 37, 38, 39, 38 rows respectively. Across all four runs Vela led on 37, Blood led on 2 and 2 had mixed ranks or ties.

Requiring at least 3% less elapsed time than the other program in **each** run leaves 35 for Vela, 2 for Blood and 4 close or mixed. This descriptive check uses no sign test. Each run includes all six language orders, with five calls per process.

| Case | Run 1 | Run 2 | Run 3 | Run 4 | 3% in all four |
| --- | ---: | ---: | ---: | ---: | --- |
| `blake3_16mb` | +46.57% | +47.27% | +46.82% | +48.80% | Blood |
| `zstd_decompress` | +17.06% | +20.57% | +19.93% | +25.03% | Blood |
| `service_dispatch` | +0.29% | +0.10% | -0.08% | +0.01% | close or mixed |
| `bytes_eq` | -12.78% | -2.90% | -2.60% | -3.25% | close or mixed |
| `str_join` | -7.46% | -3.91% | -4.16% | -4.01% | Vela |
| `arena_alloc_20k` | -2.96% | -4.63% | -4.61% | -8.83% | close or mixed |
| `map_str_insert` | +0.14% | -7.85% | -8.95% | -8.15% | close or mixed |
| `f64_parse_and_fmt` | -3.12% | -7.66% | -8.87% | -8.64% | Vela |
| `heapsort` | -12.39% | -10.88% | -10.20% | -9.50% | Vela |
| `hashmap` | -22.40% | -8.43% | -13.00% | -8.89% | Vela |
| `vec_sort_u64` | -13.53% | -13.39% | -14.11% | -12.88% | Vela |
| `nested_map_vec_mut` | -14.70% | -13.34% | -10.81% | -14.08% | Vela |
| `ast_enum_fold` | -6.68% | -15.59% | -19.06% | -13.79% | Vela |
| `sha256_16mb` | -15.54% | -14.91% | -15.18% | -15.49% | Vela |
| `wire_varint_codec` | -4.45% | -15.49% | -16.06% | -16.91% | Vela |
| `interner_100k` | -14.45% | -15.80% | -17.29% | -16.34% | Vela |
| `alloc_churn_mixed` | -17.22% | -17.57% | -17.00% | -18.09% | Vela |
| `map_count_words` | -21.42% | -20.35% | -21.44% | -20.22% | Vela |
| `utf8_validate_16mb` | -17.31% | -21.57% | -21.28% | -22.03% | Vela |
| `hex_decode` | -24.71% | -24.82% | -25.09% | -25.18% | Vela |
| `hex_encode` | -27.08% | -28.63% | -28.95% | -28.05% | Vela |
| `fails_propagate` | -30.20% | -29.66% | -29.89% | -29.25% | Vela |
| `vec_sum_i64` | -35.84% | -25.44% | -30.04% | -31.38% | Vela |
| `closure_hof_chain` | -33.64% | -33.10% | -33.25% | -33.42% | Vela |
| `map_insert_u64` | -36.69% | -35.36% | -35.69% | -34.88% | Vela |
| `json_parse` | -43.67% | -36.89% | -36.51% | -36.23% | Vela |
| `str_to_u64` | -37.17% | -37.22% | -36.78% | -36.55% | Vela |
| `u64_to_str` | -38.88% | -40.87% | -41.06% | -41.09% | Vela |
| `nbody` | -42.02% | -42.12% | -42.00% | -42.38% | Vela |
| `diff_10k` | -54.70% | -53.81% | -53.35% | -55.75% | Vela |
| `vec_sort_str` | -57.22% | -57.69% | -57.16% | -58.10% | Vela |
| `bitset_and` | -60.49% | -58.62% | -58.35% | -59.22% | Vela |
| `str_split_lines` | -69.84% | -65.97% | -66.31% | -66.11% | Vela |
| `bytes_find_any` | -73.57% | -73.65% | -73.58% | -73.53% | Vela |
| `vec_push_pop` | -74.50% | -76.15% | -75.95% | -76.48% | Vela |
| `particles` | -77.36% | -77.24% | -77.15% | -77.33% | Vela |
| `map_u64_lookup` | -81.07% | -81.22% | -81.42% | -81.34% | Vela |
| `vec_push` | -86.81% | -82.42% | -82.31% | -82.73% | Vela |
| `str_push` | -88.01% | -88.52% | -88.66% | -88.61% | Vela |
| `bytes_push` | -87.68% | -91.84% | -91.71% | -90.26% | Vela |
| `vec_index_write` | -99.85% | -99.87% | -99.87% | -99.87% | Vela |

## Three Blood workloads with separate CPU measurements

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| vec_sum_i64 | -25.52% | -24.43% | Vela |
| u64_to_str | -41.41% | -41.59% | Vela |
| vec_index_write | -99.86% | -99.86% | Vela |

Vela won 3 of 3 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Vela kernels

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| fib | -92.54% | -92.53% | Vela |
| lcg | -98.42% | -98.45% | Vela |
| remainder | -18.71% | -18.52% | Vela |
| hailstone | -21.10% | -21.11% | Vela |
| strings | -41.84% | -42.32% | Vela |
| structs | -19.39% | -19.89% | Vela |
| heap | -63.26% | -63.63% | Vela |
| modules | -97.11% | -97.14% | Vela |
| signed | -26.32% | -26.41% | Vela |
| smooth | -21.71% | -21.78% | Vela |
| window | -43.88% | -43.29% | Vela |
| counts | -45.63% | -45.76% | Vela |
| packets | -73.45% | -72.41% | Vela |

Vela won 13 of 13 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Build observations

Both compilers were already built. The first run supplies file sizes and the two runs supply the midpoint of the two build times. These observations exclude installed libraries. They say little about incremental builds or editor latency.

| Case | Vela KiB | Blood KiB | Vela ms | Blood ms |
| --- | ---: | ---: | ---: | ---: |
| textstat | 34.5 | 197.4 | 67.8 | 406.1 |
| ledger | 34.6 | 197.4 | 72.8 | 449.5 |
| manifest | 51.4 | 359.3 | 73.2 | 479.8 |
| balance | 35.7 | 181.5 | 67.8 | 398.0 |
| tokens | 51.9 | 262.1 | 73.9 | 535.4 |
| expenses | 87.8 | 343.5 | 108.0 | 460.3 |
| http | 34.9 | 70.9 | 67.0 | 417.8 |
| http-patch | 71.6 | 107.4 | 79.5 | 400.8 |
| tcp | 51.8 | 377.5 | 57.5 | 500.8 |
| fanout | 69.2 | 410.2 | 62.1 | 515.0 |
