# Vela versus Rust

Apple M4 Pro · macOS 27.2.1 · rustc 1.98.1 (48a229cea 2026-09-01)

Each percentage is Vela’s median time divided by Rust’s median time, minus one. Negative is faster for Vela. Strict CPU results require a CPU gap of at least 3% relative to the rival and a corrected paired sign test. Both runs must agree. Elapsed time is descriptive. The suites overlap and have no combined score.

## Fresh processes

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| textstat | -56.26% | -57.49% | Vela | -49.37% | -47.29% |
| ledger | -14.36% | -18.03% | changed | -9.41% | -4.01% |
| manifest | -7.56% | -24.69% | changed | -13.68% | -19.04% |
| balance | -4.01% | -6.29% | Vela | -11.56% | -11.70% |
| tokens | -15.84% | -13.53% | Vela | -9.14% | -9.08% |
| expenses | -6.01% | -4.27% | changed | -3.87% | -2.45% |
| http | -5.16% | -10.02% | Vela | -8.24% | -5.94% |
| http-patch | -4.40% | -5.83% | inconclusive | -1.51% | -2.86% |
| tcp | -11.77% | -11.84% | Vela | +1.42% | -7.36% |
| fanout | -20.94% | -36.42% | Vela | -31.97% | -28.43% |

Vela won 6 of 10 twice. Rust won 0 twice. 1 stayed inconclusive and 3 changed verdict.

## SQLite notebook server

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| 1 worker | -15.83% | -20.51% | Vela | -11.08% | -15.50% |
| 4 workers | -18.52% | -16.87% | Vela | -15.31% | -0.48% |

Vela won 2 of 2 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

Server CPU includes all workers. Wall time per request is batch time divided by 64, a measure of throughput. These measurements do not show tail latency.

## All 41 pinned Blood workloads

Vela had the lower median on 39, 41, 40, 39 rows respectively. Across all four runs Vela led on 38, Rust led on 0 and 3 had mixed ranks or ties.

Requiring at least 3% less elapsed time than the other program in **each** run leaves 36 for Vela, 0 for Rust and 5 close or mixed. This descriptive check uses no sign test. Each run includes all six language orders, with five calls per process.

| Case | Run 1 | Run 2 | Run 3 | Run 4 | 3% in all four |
| --- | ---: | ---: | ---: | ---: | --- |
| `service_dispatch` | +0.04% | -1.59% | +0.36% | +0.36% | close or mixed |
| `bytes_eq` | +9.10% | -0.53% | -1.61% | -2.58% | close or mixed |
| `nbody` | -1.20% | -1.11% | -1.90% | +2.07% | close or mixed |
| `ast_enum_fold` | -3.82% | -7.57% | -2.88% | -8.36% | close or mixed |
| `heapsort` | -22.63% | -1.92% | -6.54% | -5.68% | close or mixed |
| `arena_alloc_20k` | -7.27% | -9.49% | -13.79% | -10.91% | Vela |
| `bytes_find_any` | -14.51% | -9.78% | -12.94% | -9.98% | Vela |
| `nested_map_vec_mut` | -13.51% | -13.59% | -10.10% | -14.95% | Vela |
| `sha256_16mb` | -11.56% | -16.46% | -13.84% | -15.95% | Vela |
| `hashmap` | -15.25% | -17.22% | -21.56% | -19.90% | Vela |
| `zstd_decompress` | -24.69% | -18.72% | -22.06% | -21.59% | Vela |
| `str_join` | -21.40% | -22.51% | -23.16% | -22.61% | Vela |
| `vec_sum_i64` | -6.02% | -30.59% | -23.27% | -23.15% | Vela |
| `wire_varint_codec` | -24.64% | -24.83% | -24.39% | -25.46% | Vela |
| `f64_parse_and_fmt` | -25.80% | -31.75% | -26.76% | -26.49% | Vela |
| `hex_encode` | -34.07% | -28.68% | -28.31% | -29.74% | Vela |
| `map_count_words` | -32.92% | -29.25% | -33.16% | -29.54% | Vela |
| `alloc_churn_mixed` | -30.16% | -30.34% | -32.84% | -32.24% | Vela |
| `closure_hof_chain` | -29.53% | -33.59% | -33.40% | -33.03% | Vela |
| `blake3_16mb` | -34.33% | -34.63% | -34.76% | -34.17% | Vela |
| `utf8_validate_16mb` | -39.95% | -40.15% | -44.34% | -44.63% | Vela |
| `fails_propagate` | -44.95% | -41.80% | -43.22% | -42.09% | Vela |
| `diff_10k` | -40.21% | -50.66% | -46.51% | -46.77% | Vela |
| `map_str_insert` | -56.69% | -50.19% | -49.57% | -48.90% | Vela |
| `bitset_and` | -45.45% | -52.52% | -55.97% | -48.35% | Vela |
| `u64_to_str` | -53.35% | -52.02% | -52.65% | -54.56% | Vela |
| `vec_sort_str` | -54.45% | -55.11% | -54.68% | -55.36% | Vela |
| `particles` | -58.57% | -60.99% | -59.73% | -58.94% | Vela |
| `str_split_lines` | -66.76% | -69.63% | -67.64% | -66.11% | Vela |
| `vec_sort_u64` | -70.20% | -69.65% | -69.33% | -70.30% | Vela |
| `interner_100k` | -72.20% | -71.10% | -74.53% | -73.78% | Vela |
| `str_to_u64` | -74.61% | -71.93% | -73.89% | -74.02% | Vela |
| `hex_decode` | -76.47% | -76.64% | -76.18% | -75.69% | Vela |
| `map_insert_u64` | -76.43% | -77.58% | -77.79% | -77.84% | Vela |
| `str_push` | -82.68% | -81.74% | -81.76% | -81.86% | Vela |
| `json_parse` | -84.55% | -83.32% | -83.51% | -82.96% | Vela |
| `map_u64_lookup` | -88.21% | -84.90% | -85.24% | -84.46% | Vela |
| `vec_push_pop` | -86.41% | -85.76% | -85.15% | -85.21% | Vela |
| `bytes_push` | -91.68% | -90.68% | -90.62% | -90.46% | Vela |
| `vec_push` | -92.17% | -91.65% | -92.53% | -92.85% | Vela |
| `vec_index_write` | -99.87% | -99.85% | -99.85% | -99.85% | Vela |

## Three Blood workloads with separate CPU measurements

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| vec_sum_i64 | -19.57% | -21.58% | Vela |
| u64_to_str | -89.83% | -88.76% | Vela |
| vec_index_write | -99.87% | -99.86% | Vela |

Vela won 3 of 3 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Vela kernels

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| fib | -92.87% | -92.54% | Vela |
| lcg | -98.43% | -98.44% | Vela |
| remainder | -18.32% | -17.37% | Vela |
| hailstone | -21.97% | -20.75% | Vela |
| strings | -80.75% | -78.65% | Vela |
| structs | -22.63% | -19.32% | Vela |
| heap | -61.94% | -59.21% | Vela |
| modules | -97.19% | -97.00% | Vela |
| signed | -10.51% | -10.88% | Vela |
| smooth | -24.34% | -22.48% | Vela |
| window | -40.48% | -41.69% | Vela |
| counts | -67.52% | -66.85% | Vela |
| packets | -73.52% | -74.28% | Vela |

Vela won 13 of 13 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Build observations

Both compilers were already built. The first run supplies file sizes and the two runs supply the midpoint of the two build times. These observations exclude installed libraries. They say little about incremental builds or editor latency.

| Case | Vela KiB | Rust KiB | Vela ms | Rust ms |
| --- | ---: | ---: | ---: | ---: |
| textstat | 34.5 | 478.5 | 88.2 | 199.0 |
| ledger | 34.6 | 480.0 | 102.7 | 231.3 |
| manifest | 51.4 | 522.5 | 108.1 | 2839.2 |
| balance | 35.7 | 461.4 | 121.8 | 247.6 |
| tokens | 52.0 | 523.8 | 98.9 | 3884.7 |
| expenses | 121.6 | 445.6 | 133.6 | 2386.3 |
| http | 51.7 | 34.7 | 89.3 | 165.0 |
| http-patch | 123.3 | 71.3 | 139.2 | 127.5 |
| tcp | 51.8 | 479.2 | 91.8 | 138.6 |
| fanout | 69.2 | 490.1 | 77.7 | 245.6 |
