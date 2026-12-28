# Vela versus Blood

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909)

Each percentage is Vela’s median time divided by Blood’s median time, minus one. Negative is faster for Vela. Strict CPU results require a CPU gap of at least 3% relative to the rival and a corrected paired sign test. Both runs must agree. Elapsed time is descriptive. The suites overlap and have no combined score.

## Fresh processes

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| textstat | -33.93% | -36.77% | Vela | -30.17% | -28.84% |
| ledger | -18.07% | -17.69% | Vela | -12.14% | -7.34% |
| manifest | -16.01% | -21.62% | Vela | -13.47% | -16.82% |
| balance | -1.98% | -8.68% | inconclusive | -6.25% | -16.03% |
| tokens | -10.70% | -10.67% | Vela | -5.39% | -8.47% |
| expenses | -4.84% | -2.66% | inconclusive | -3.70% | -3.14% |
| http | +0.46% | -12.06% | changed | +5.82% | -6.05% |
| http-patch | -4.83% | -8.61% | changed | -0.45% | -5.42% |
| tcp | -22.96% | -19.54% | Vela | -6.88% | -9.25% |
| fanout | -32.37% | -39.41% | Vela | -34.87% | -27.36% |

Vela won 6 of 10 twice. Blood won 0 twice. 2 stayed inconclusive and 2 changed verdict.

## SQLite notebook server

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| 1 worker | -15.89% | -19.83% | Vela | -15.60% | -13.19% |
| 4 workers | -21.31% | -17.20% | Vela | -4.89% | -0.94% |

Vela won 2 of 2 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

Server CPU includes all workers. Wall time per request is batch time divided by 64, a measure of throughput. These measurements do not show tail latency.

## All 41 pinned Blood workloads

Vela had the lower median on 41, 40, 39, 40 rows respectively. Across all four runs Vela led on 38, Blood led on 0 and 3 had mixed ranks or ties.

Requiring at least 3% less elapsed time than the other program in **each** run leaves 35 for Vela, 0 for Blood and 6 close or mixed. This descriptive check uses no sign test. Each run includes all six language orders, with five calls per process.

| Case | Run 1 | Run 2 | Run 3 | Run 4 | 3% in all four |
| --- | ---: | ---: | ---: | ---: | --- |
| `service_dispatch` | -0.40% | -1.50% | +0.21% | +0.50% | close or mixed |
| `zstd_decompress` | -3.97% | +0.05% | -2.05% | -3.08% | close or mixed |
| `str_join` | -2.77% | -3.42% | -3.23% | -3.13% | close or mixed |
| `bytes_eq` | -5.16% | -7.48% | +2.12% | -4.06% | close or mixed |
| `arena_alloc_20k` | -3.16% | -6.74% | -3.46% | -7.05% | Vela |
| `blake3_16mb` | -6.83% | -1.14% | -6.03% | -4.74% | close or mixed |
| `ast_enum_fold` | -9.15% | -8.45% | -9.70% | -10.39% | Vela |
| `f64_parse_and_fmt` | -8.91% | -17.69% | -10.92% | -7.96% | Vela |
| `interner_100k` | -0.58% | -6.35% | -18.78% | -14.92% | close or mixed |
| `wire_varint_codec` | -12.54% | -16.72% | -10.24% | -15.78% | Vela |
| `map_str_insert` | -18.92% | -14.77% | -12.62% | -13.57% | Vela |
| `vec_sort_u64` | -12.73% | -15.01% | -14.03% | -15.14% | Vela |
| `sha256_16mb` | -13.53% | -18.12% | -14.71% | -14.73% | Vela |
| `heapsort` | -18.46% | -7.08% | -15.56% | -14.42% | Vela |
| `alloc_churn_mixed` | -17.93% | -16.45% | -14.33% | -18.46% | Vela |
| `nested_map_vec_mut` | -14.68% | -19.86% | -12.02% | -24.53% | Vela |
| `hashmap` | -15.42% | -24.84% | -23.71% | -16.34% | Vela |
| `map_count_words` | -23.57% | -21.89% | -21.07% | -19.14% | Vela |
| `vec_sum_i64` | -13.64% | -28.11% | -23.49% | -21.24% | Vela |
| `utf8_validate_16mb` | -23.51% | -18.28% | -22.53% | -22.34% | Vela |
| `hex_decode` | -19.58% | -28.27% | -24.97% | -26.49% | Vela |
| `hex_encode` | -29.26% | -27.73% | -28.46% | -28.67% | Vela |
| `fails_propagate` | -33.45% | -32.83% | -34.60% | -28.91% | Vela |
| `closure_hof_chain` | -31.60% | -33.00% | -34.68% | -33.64% | Vela |
| `map_insert_u64` | -33.47% | -37.27% | -35.92% | -35.24% | Vela |
| `str_to_u64` | -45.60% | -35.07% | -37.14% | -36.46% | Vela |
| `u64_to_str` | -38.86% | -35.99% | -38.00% | -39.56% | Vela |
| `nbody` | -40.11% | -43.00% | -42.83% | -42.56% | Vela |
| `json_parse` | -54.57% | -45.83% | -42.04% | -39.79% | Vela |
| `diff_10k` | -45.99% | -55.04% | -53.51% | -54.20% | Vela |
| `vec_sort_str` | -60.45% | -57.74% | -57.66% | -59.96% | Vela |
| `bitset_and` | -58.80% | -60.70% | -60.08% | -59.06% | Vela |
| `str_split_lines` | -67.31% | -69.07% | -68.24% | -67.58% | Vela |
| `bytes_find_any` | -73.30% | -73.51% | -75.60% | -73.83% | Vela |
| `vec_push_pop` | -75.80% | -75.95% | -73.76% | -71.88% | Vela |
| `particles` | -77.11% | -77.70% | -77.50% | -77.60% | Vela |
| `map_u64_lookup` | -81.88% | -81.27% | -81.43% | -82.05% | Vela |
| `vec_push` | -83.45% | -83.80% | -83.43% | -83.91% | Vela |
| `str_push` | -88.76% | -88.64% | -88.96% | -88.77% | Vela |
| `bytes_push` | -91.66% | -91.22% | -91.70% | -89.83% | Vela |
| `vec_index_write` | -99.88% | -99.87% | -99.87% | -99.87% | Vela |

## Three Blood workloads with separate CPU measurements

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| vec_sum_i64 | -20.80% | -21.22% | Vela |
| u64_to_str | -42.76% | -42.67% | Vela |
| vec_index_write | -99.87% | -99.86% | Vela |

Vela won 3 of 3 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Vela kernels

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| fib | -92.73% | -92.49% | Vela |
| lcg | -98.43% | -98.43% | Vela |
| remainder | -17.47% | -17.38% | Vela |
| hailstone | -19.73% | -20.52% | Vela |
| strings | -48.03% | -42.24% | Vela |
| structs | -18.72% | -19.42% | Vela |
| heap | -62.64% | -58.91% | Vela |
| modules | -97.23% | -97.08% | Vela |
| signed | -27.99% | -26.65% | Vela |
| smooth | -20.48% | -22.60% | Vela |
| window | -40.10% | -41.66% | Vela |
| counts | -45.97% | -45.07% | Vela |
| packets | -73.51% | -74.53% | Vela |

Vela won 13 of 13 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Build observations

Both compilers were already built. The first run supplies file sizes and the two runs supply the midpoint of the two build times. These observations exclude installed libraries. They say little about incremental builds or editor latency.

| Case | Vela KiB | Blood KiB | Vela ms | Blood ms |
| --- | ---: | ---: | ---: | ---: |
| textstat | 34.5 | 197.4 | 88.2 | 674.5 |
| ledger | 34.6 | 197.4 | 102.7 | 522.7 |
| manifest | 51.4 | 359.3 | 108.1 | 788.0 |
| balance | 35.7 | 181.5 | 121.8 | 727.8 |
| tokens | 52.0 | 262.1 | 98.9 | 752.6 |
| expenses | 121.6 | 343.5 | 133.6 | 551.3 |
| http | 51.7 | 70.9 | 89.3 | 510.0 |
| http-patch | 123.3 | 107.5 | 139.2 | 390.3 |
| tcp | 51.8 | 377.5 | 91.8 | 608.0 |
| fanout | 69.2 | 410.2 | 77.7 | 702.5 |
