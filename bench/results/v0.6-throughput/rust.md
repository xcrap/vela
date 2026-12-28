# Vela versus Rust

Apple M4 Pro · macOS 27.2.1 · rustc 1.98.1 (48a229cea 2026-09-01)

Each percentage is Vela’s median time divided by Rust’s median time, minus one. Negative is faster for Vela. Strict CPU results require a CPU gap of at least 3% relative to the rival and a corrected paired sign test. Both runs must agree. Elapsed time is descriptive. The suites overlap and have no combined score.

## Fresh processes

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| textstat | -61.79% | -62.92% | Vela | -50.66% | -51.33% |
| ledger | -17.29% | -16.38% | Vela | -12.13% | -11.12% |
| manifest | -23.59% | -27.90% | Vela | -17.19% | -20.52% |
| balance | -5.36% | -4.20% | Vela | -4.83% | -3.90% |
| tokens | -16.27% | -14.92% | Vela | -11.02% | -10.77% |
| expenses | -6.62% | -6.22% | Vela | -4.35% | -5.77% |
| http | -8.78% | -7.30% | Vela | -5.01% | -4.21% |
| http-patch | -6.90% | -8.00% | Vela | -4.04% | -4.50% |
| tcp | -18.29% | -17.97% | Vela | -11.01% | -6.94% |
| fanout | -18.95% | -19.37% | Vela | -8.21% | -9.33% |

Vela won 10 of 10 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## SQLite notebook server

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| 1 worker | -15.02% | -14.14% | Vela | -9.95% | -8.85% |
| 4 workers | -14.97% | -13.43% | Vela | -5.34% | -1.06% |

Vela won 2 of 2 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

Server CPU includes all workers. Wall time per request is batch time divided by 64, a measure of throughput. These measurements do not show tail latency.

## Additional controlled inputs

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| expenses-4096 | -3.67% | -3.65% | Vela | -2.49% | -3.10% |
| expenses-16384 | -4.00% | -4.51% | Vela | -3.18% | -5.02% |
| tcp-131089 | -5.91% | -5.28% | changed | -2.70% | -3.08% |
| tcp-12582985 | -24.17% | -25.07% | Vela | -9.52% | -10.38% |

Vela won 3 of 4 twice. Rust won 0 twice. 0 stayed inconclusive and 1 changed verdict.

Expense labels give database page sizes in bytes. Every program started from a copy of the same empty database and imported 4,507 purchases plus 100 updates. TCP labels give the total bytes in one random stream. The client socket settings differ. These tests are separate from the ten apps.

## All 41 pinned Blood workloads

Vela had the lower median on 38, 39, 39, 40 rows respectively. Across all four runs Vela led on 38, Rust led on 1 and 2 had mixed ranks or ties.

Requiring at least 3% less elapsed time than the other program in **each** run leaves 37 for Vela, 0 for Rust and 4 close or mixed. This descriptive check uses no sign test. Each run includes all six language orders, with five calls per process.

| Case | Run 1 | Run 2 | Run 3 | Run 4 | 3% in all four |
| --- | ---: | ---: | ---: | ---: | --- |
| `nbody` | +1.84% | +2.02% | +2.47% | +1.89% | close or mixed |
| `service_dispatch` | +0.31% | -1.16% | +0.08% | -0.06% | close or mixed |
| `blake3_16mb` | +0.16% | +0.09% | -0.13% | -0.09% | close or mixed |
| `bytes_eq` | -4.24% | -2.74% | -3.99% | -3.54% | close or mixed |
| `zstd_decompress` | -8.02% | -8.22% | -8.22% | -8.30% | Vela |
| `heapsort` | -9.65% | -8.88% | -9.58% | -8.75% | Vela |
| `hashmap` | -8.83% | -9.42% | -10.48% | -9.48% | Vela |
| `arena_alloc_20k` | -7.67% | -11.24% | -8.35% | -10.94% | Vela |
| `bytes_find_any` | -9.67% | -10.10% | -10.39% | -9.85% | Vela |
| `nested_map_vec_mut` | -12.93% | -13.26% | -14.30% | -14.28% | Vela |
| `sha256_16mb` | -14.69% | -14.55% | -14.53% | -14.54% | Vela |
| `ast_enum_fold` | -16.93% | -17.25% | -16.82% | -15.80% | Vela |
| `vec_sum_i64` | -20.22% | -23.86% | -18.92% | -18.15% | Vela |
| `str_join` | -22.41% | -23.02% | -19.82% | -23.09% | Vela |
| `wire_varint_codec` | -25.88% | -26.11% | -23.71% | -25.64% | Vela |
| `f64_parse_and_fmt` | -26.89% | -26.49% | -26.36% | -25.72% | Vela |
| `hex_encode` | -26.61% | -26.14% | -31.01% | -28.80% | Vela |
| `map_count_words` | -30.20% | -31.25% | -30.99% | -30.97% | Vela |
| `alloc_churn_mixed` | -31.10% | -31.16% | -31.38% | -30.99% | Vela |
| `closure_hof_chain` | -33.35% | -33.27% | -33.24% | -33.52% | Vela |
| `fails_propagate` | -35.53% | -37.74% | -36.22% | -37.51% | Vela |
| `utf8_validate_16mb` | -44.10% | -44.53% | -44.03% | -44.23% | Vela |
| `diff_10k` | -47.15% | -46.97% | -47.60% | -46.68% | Vela |
| `map_str_insert` | -50.49% | -51.14% | -49.82% | -50.45% | Vela |
| `bitset_and` | -53.18% | -52.47% | -53.42% | -52.12% | Vela |
| `vec_sort_str` | -55.79% | -55.49% | -56.13% | -56.19% | Vela |
| `u64_to_str` | -56.46% | -56.06% | -56.17% | -56.11% | Vela |
| `particles` | -57.98% | -57.16% | -57.61% | -57.65% | Vela |
| `str_split_lines` | -63.39% | -63.39% | -62.29% | -64.13% | Vela |
| `vec_sort_u64` | -68.95% | -68.78% | -68.97% | -69.09% | Vela |
| `str_to_u64` | -73.48% | -73.03% | -73.26% | -73.47% | Vela |
| `interner_100k` | -74.69% | -74.94% | -73.66% | -74.40% | Vela |
| `hex_decode` | -76.23% | -76.48% | -76.02% | -76.16% | Vela |
| `map_insert_u64` | -78.19% | -78.28% | -78.29% | -78.25% | Vela |
| `str_push` | -81.49% | -81.21% | -81.43% | -81.40% | Vela |
| `json_parse` | -82.63% | -82.45% | -82.11% | -82.53% | Vela |
| `map_u64_lookup` | -85.13% | -84.90% | -84.72% | -84.74% | Vela |
| `vec_push_pop` | -86.65% | -85.25% | -85.56% | -85.63% | Vela |
| `bytes_push` | -90.69% | -90.58% | -90.55% | -90.61% | Vela |
| `vec_push` | -91.92% | -91.90% | -91.72% | -91.85% | Vela |
| `vec_index_write` | -99.85% | -99.85% | -99.85% | -99.85% | Vela |

## Three Blood workloads with separate CPU measurements

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| vec_sum_i64 | -14.84% | -17.04% | Vela |
| u64_to_str | -89.32% | -89.61% | Vela |
| vec_index_write | -99.86% | -99.86% | Vela |

Vela won 3 of 3 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Vela kernels

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| fib | -92.52% | -92.52% | Vela |
| lcg | -98.44% | -98.44% | Vela |
| remainder | -18.51% | -18.35% | Vela |
| hailstone | -20.92% | -21.00% | Vela |
| strings | -78.61% | -78.03% | Vela |
| structs | -19.82% | -19.86% | Vela |
| heap | -63.75% | -63.67% | Vela |
| modules | -97.10% | -97.11% | Vela |
| signed | -11.16% | -11.60% | Vela |
| smooth | -22.14% | -21.88% | Vela |
| window | -43.20% | -43.41% | Vela |
| counts | -67.12% | -66.25% | Vela |
| packets | -74.47% | -73.87% | Vela |

Vela won 13 of 13 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Build observations

Both compilers were already built. The first run supplies file sizes and the two runs supply the midpoint of the two build times. These observations exclude installed libraries. They say little about incremental builds or editor latency.

| Case | Vela KiB | Rust KiB | Vela ms | Rust ms |
| --- | ---: | ---: | ---: | ---: |
| textstat | 34.5 | 478.5 | 57.7 | 126.8 |
| ledger | 34.6 | 480.0 | 59.0 | 131.1 |
| manifest | 51.4 | 522.5 | 58.1 | 1907.8 |
| balance | 35.7 | 461.4 | 56.9 | 111.1 |
| tokens | 51.9 | 523.8 | 61.8 | 2793.8 |
| expenses | 87.8 | 445.6 | 99.5 | 1805.7 |
| http | 34.9 | 34.6 | 61.8 | 110.7 |
| http-patch | 88.5 | 71.6 | 65.9 | 110.2 |
| tcp | 51.8 | 479.2 | 59.0 | 121.0 |
| fanout | 69.2 | 490.1 | 59.2 | 203.0 |
