# Vela versus Blood

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909)

Each percentage is Vela’s median time divided by Blood’s median time, minus one. Negative is faster for Vela. Strict CPU results require a CPU gap of at least 3% relative to the rival and a corrected paired sign test. Both runs must agree. Elapsed time is descriptive. The suites overlap and have no combined score.

## Fresh processes

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| textstat | -35.23% | -37.99% | Vela | -25.88% | -28.12% |
| ledger | -16.31% | -16.43% | Vela | -11.49% | -9.64% |
| manifest | -19.05% | -19.62% | Vela | -12.53% | -14.12% |
| balance | -6.91% | -7.30% | Vela | -4.89% | -6.01% |
| tokens | -13.64% | -11.01% | Vela | -6.49% | -6.71% |
| expenses | -4.08% | -3.24% | Vela | -2.79% | -0.61% |
| http | -6.11% | -6.51% | Vela | -2.94% | -4.49% |
| http-patch | -6.31% | -4.31% | Vela | -5.25% | -3.45% |
| tcp | -18.77% | -20.35% | Vela | -9.02% | -9.00% |
| fanout | -30.79% | -40.25% | Vela | -8.01% | -30.49% |

Vela won 10 of 10 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## SQLite notebook server

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| 1 worker | -17.58% | -17.81% | Vela | -7.81% | -11.81% |
| 4 workers | -19.31% | -11.77% | Vela | -2.42% | -4.46% |

Vela won 2 of 2 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

Server CPU includes all workers. Wall time per request is batch time divided by 64, a measure of throughput. These measurements do not show tail latency.

## Additional controlled inputs

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| expenses-4096 | -1.79% | -3.15% | inconclusive | -1.49% | -1.45% |
| expenses-16384 | -1.99% | -2.79% | inconclusive | -2.46% | -3.84% |
| tcp-131089 | -10.36% | -14.49% | Vela | -4.22% | -6.94% |
| tcp-12582985 | -23.83% | -22.37% | Vela | -2.41% | -5.03% |

Vela won 2 of 4 twice. Blood won 0 twice. 2 stayed inconclusive and 0 changed verdict.

Expense labels give database page sizes in bytes. Every program started from a copy of the same empty database and imported 4,507 purchases plus 100 updates. TCP labels give the total bytes in one random stream. The client socket settings differ. These tests are separate from the ten apps.

## All 41 pinned Blood workloads

Vela had the lower median on 38, 39, 39, 39 rows respectively. Across all four runs Vela led on 38, Blood led on 1 and 2 had mixed ranks or ties.

Requiring at least 3% less elapsed time than the other program in **each** run leaves 36 for Vela, 1 for Blood and 4 close or mixed. This descriptive check uses no sign test. Each run includes all six language orders, with five calls per process.

| Case | Run 1 | Run 2 | Run 3 | Run 4 | 3% in all four |
| --- | ---: | ---: | ---: | ---: | --- |
| `blake3_16mb` | +49.81% | +40.86% | +48.27% | +55.82% | Blood |
| `service_dispatch` | +0.13% | +0.52% | -0.28% | +0.66% | close or mixed |
| `zstd_decompress` | +1.06% | -0.36% | +0.61% | -1.65% | close or mixed |
| `bytes_eq` | -0.55% | -6.03% | -1.46% | -0.74% | close or mixed |
| `str_join` | -3.36% | -4.02% | -3.26% | -3.81% | Vela |
| `arena_alloc_20k` | -5.08% | -4.28% | -2.84% | -4.52% | close or mixed |
| `ast_enum_fold` | -6.79% | -7.90% | -10.49% | -7.23% | Vela |
| `f64_parse_and_fmt` | -8.48% | -7.76% | -8.20% | -8.55% | Vela |
| `heapsort` | -14.35% | -11.59% | -10.82% | -12.67% | Vela |
| `vec_sort_u64` | -14.64% | -13.25% | -13.56% | -10.41% | Vela |
| `hashmap` | -10.30% | -20.24% | -16.50% | -10.58% | Vela |
| `sha256_16mb` | -16.11% | -14.73% | -14.88% | -15.39% | Vela |
| `nested_map_vec_mut` | -16.93% | -11.60% | -14.06% | -18.03% | Vela |
| `wire_varint_codec` | -15.81% | -15.93% | -15.94% | -16.25% | Vela |
| `interner_100k` | -17.04% | -15.05% | -16.01% | -15.99% | Vela |
| `map_str_insert` | -14.74% | -16.10% | -16.42% | -16.47% | Vela |
| `alloc_churn_mixed` | -18.43% | -17.16% | -5.49% | -17.90% | Vela |
| `map_count_words` | -21.13% | -20.83% | -22.95% | -21.24% | Vela |
| `utf8_validate_16mb` | -23.59% | -23.07% | -24.48% | -22.34% | Vela |
| `vec_sum_i64` | -24.17% | -26.29% | -21.00% | -23.98% | Vela |
| `hex_decode` | -25.60% | -28.76% | -24.06% | -25.82% | Vela |
| `hex_encode` | -28.20% | -26.80% | -28.05% | -29.12% | Vela |
| `fails_propagate` | -28.38% | -28.86% | -33.13% | -29.75% | Vela |
| `closure_hof_chain` | -33.11% | -32.72% | -32.83% | -34.09% | Vela |
| `map_insert_u64` | -35.86% | -35.92% | -35.99% | -37.09% | Vela |
| `str_to_u64` | -37.29% | -37.87% | -37.50% | -35.93% | Vela |
| `json_parse` | -40.07% | -38.36% | -39.66% | -46.21% | Vela |
| `u64_to_str` | -39.53% | -42.80% | -41.00% | -33.48% | Vela |
| `nbody` | -43.76% | -44.06% | -38.16% | -43.82% | Vela |
| `diff_10k` | -55.60% | -53.05% | -53.97% | -54.64% | Vela |
| `vec_sort_str` | -57.00% | -57.23% | -57.49% | -57.60% | Vela |
| `bitset_and` | -61.01% | -60.60% | -59.59% | -60.01% | Vela |
| `str_split_lines` | -63.86% | -65.00% | -65.92% | -64.87% | Vela |
| `bytes_find_any` | -73.16% | -73.63% | -76.72% | -73.63% | Vela |
| `vec_push_pop` | -76.05% | -74.25% | -75.06% | -75.76% | Vela |
| `particles` | -77.46% | -77.33% | -77.31% | -77.22% | Vela |
| `map_u64_lookup` | -81.25% | -81.24% | -81.08% | -81.22% | Vela |
| `vec_push` | -82.76% | -82.85% | -82.59% | -82.83% | Vela |
| `str_push` | -87.30% | -87.03% | -88.61% | -88.44% | Vela |
| `bytes_push` | -89.40% | -90.31% | -91.14% | -90.79% | Vela |
| `vec_index_write` | -99.87% | -99.87% | -99.87% | -99.87% | Vela |

## Three Blood workloads with separate CPU measurements

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| vec_sum_i64 | -17.71% | -21.54% | Vela |
| u64_to_str | -41.69% | -40.75% | Vela |
| vec_index_write | -99.86% | -99.86% | Vela |

Vela won 3 of 3 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Vela kernels

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| fib | -92.54% | -92.51% | Vela |
| lcg | -98.43% | -98.44% | Vela |
| remainder | -18.13% | -18.24% | Vela |
| hailstone | -20.48% | -21.61% | Vela |
| strings | -43.00% | -43.17% | Vela |
| structs | -19.80% | -19.80% | Vela |
| heap | -62.12% | -63.71% | Vela |
| modules | -97.05% | -97.11% | Vela |
| signed | -26.41% | -25.76% | Vela |
| smooth | -21.80% | -21.76% | Vela |
| window | -41.16% | -43.39% | Vela |
| counts | -43.53% | -45.71% | Vela |
| packets | -74.80% | -74.09% | Vela |

Vela won 13 of 13 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Build observations

Both compilers were already built. The first run supplies file sizes and the two runs supply the midpoint of the two build times. These observations exclude installed libraries. They say little about incremental builds or editor latency.

| Case | Vela KiB | Blood KiB | Vela ms | Blood ms |
| --- | ---: | ---: | ---: | ---: |
| textstat | 34.5 | 197.4 | 64.5 | 397.3 |
| ledger | 34.6 | 197.4 | 62.1 | 410.8 |
| manifest | 51.4 | 359.3 | 68.6 | 444.2 |
| balance | 35.7 | 181.5 | 70.4 | 400.4 |
| tokens | 51.9 | 262.1 | 71.4 | 481.1 |
| expenses | 87.8 | 343.5 | 103.4 | 478.9 |
| http | 34.9 | 70.9 | 71.1 | 429.8 |
| http-patch | 88.5 | 107.7 | 75.9 | 374.0 |
| tcp | 51.8 | 377.5 | 65.8 | 521.1 |
| fanout | 69.2 | 410.2 | 67.4 | 533.5 |
