# Vela versus Rust

Apple M4 Pro · macOS 27.2.1 · rustc 1.98.1 (48a229cea 2026-09-01)

Each percentage is Vela’s median time divided by Rust’s median time, minus one. Negative is faster for Vela. Strict CPU results require a CPU gap of at least 3% relative to the rival and a corrected paired sign test. Both runs must agree. Elapsed time is descriptive. The suites overlap and have no combined score.

## Fresh processes

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| textstat | -58.28% | -60.22% | Vela | -47.84% | -49.39% |
| ledger | -17.15% | -17.07% | Vela | -12.33% | -11.41% |
| manifest | -22.02% | -24.33% | Vela | -14.69% | -15.92% |
| balance | -6.49% | -6.22% | Vela | -5.27% | -4.39% |
| tokens | -15.87% | -13.20% | Vela | -7.88% | -7.13% |
| expenses | -5.62% | -5.72% | Vela | -3.98% | -5.16% |
| http | -6.37% | -4.97% | Vela | -7.41% | -5.06% |
| http-patch | -5.83% | -6.33% | Vela | -6.71% | -2.39% |
| tcp | -13.02% | -15.38% | Vela | -5.47% | -9.20% |
| fanout | -18.87% | -27.83% | Vela | -8.76% | -17.10% |

Vela won 10 of 10 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## SQLite notebook server

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| 1 worker | -16.26% | -17.46% | Vela | -10.59% | -10.71% |
| 4 workers | -18.88% | -18.19% | Vela | -5.54% | -3.00% |

Vela won 2 of 2 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

Server CPU includes all workers. Wall time per request is batch time divided by 64, a measure of throughput. These measurements do not show tail latency.

## Additional controlled inputs

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| expenses-4096 | -3.74% | -3.86% | Vela | -3.09% | -1.97% |
| expenses-16384 | -4.35% | -4.21% | changed | -3.56% | -2.64% |
| tcp-131089 | -8.28% | -10.40% | inconclusive | -2.27% | -5.61% |
| tcp-12582985 | -17.91% | -19.59% | Vela | -4.94% | -6.31% |

Vela won 2 of 4 twice. Rust won 0 twice. 1 stayed inconclusive and 1 changed verdict.

Expense labels give database page sizes in bytes. Every program started from a copy of the same empty database and imported 4,507 purchases plus 100 updates. TCP labels give the total bytes in one random stream. The client socket settings differ. These tests are separate from the ten apps.

## All 41 pinned Blood workloads

Vela had the lower median on 39, 40, 39, 40 rows respectively. Across all four runs Vela led on 37, Rust led on 0 and 4 had mixed ranks or ties.

Requiring at least 3% less elapsed time than the other program in **each** run leaves 37 for Vela, 0 for Rust and 4 close or mixed. This descriptive check uses no sign test. Each run includes all six language orders, with five calls per process.

| Case | Run 1 | Run 2 | Run 3 | Run 4 | 3% in all four |
| --- | ---: | ---: | ---: | ---: | --- |
| `blake3_16mb` | +1.26% | -4.17% | -0.35% | +2.49% | close or mixed |
| `service_dispatch` | +0.65% | +0.35% | -0.86% | -0.43% | close or mixed |
| `nbody` | -1.01% | -1.34% | +3.04% | -1.20% | close or mixed |
| `bytes_eq` | -4.56% | -2.51% | +2.01% | -3.41% | close or mixed |
| `ast_enum_fold` | -5.24% | -4.51% | -8.71% | -6.46% | Vela |
| `arena_alloc_20k` | -10.33% | -8.81% | -7.23% | -8.96% | Vela |
| `bytes_find_any` | -9.06% | -10.08% | -13.93% | -9.78% | Vela |
| `heapsort` | -9.93% | -9.68% | -10.49% | -10.31% | Vela |
| `nested_map_vec_mut` | -14.43% | -10.30% | -12.79% | -14.52% | Vela |
| `sha256_16mb` | -16.19% | -14.33% | -14.05% | -14.93% | Vela |
| `hashmap` | -14.57% | -20.10% | -14.82% | -15.36% | Vela |
| `zstd_decompress` | -22.96% | -19.35% | -15.64% | -19.08% | Vela |
| `str_join` | -23.50% | -19.23% | -23.21% | -22.54% | Vela |
| `vec_sum_i64` | -24.93% | -25.38% | -23.61% | -25.04% | Vela |
| `wire_varint_codec` | -25.56% | -26.09% | -26.36% | -25.88% | Vela |
| `f64_parse_and_fmt` | -29.24% | -26.46% | -25.73% | -27.47% | Vela |
| `hex_encode` | -28.74% | -25.35% | -27.03% | -29.10% | Vela |
| `alloc_churn_mixed` | -29.71% | -30.95% | -15.67% | -31.84% | Vela |
| `map_count_words` | -35.61% | -29.30% | -30.60% | -30.86% | Vela |
| `closure_hof_chain` | -32.65% | -33.29% | -32.54% | -33.69% | Vela |
| `fails_propagate` | -36.93% | -36.59% | -37.21% | -37.20% | Vela |
| `utf8_validate_16mb` | -44.34% | -44.09% | -45.45% | -43.23% | Vela |
| `diff_10k` | -50.06% | -47.75% | -47.33% | -48.11% | Vela |
| `map_str_insert` | -49.77% | -49.25% | -50.82% | -52.13% | Vela |
| `bitset_and` | -53.70% | -51.61% | -53.41% | -54.47% | Vela |
| `u64_to_str` | -53.79% | -54.91% | -56.40% | -54.24% | Vela |
| `vec_sort_str` | -54.35% | -55.47% | -55.34% | -56.18% | Vela |
| `particles` | -57.93% | -57.73% | -58.00% | -57.53% | Vela |
| `str_split_lines` | -64.58% | -65.26% | -65.14% | -62.07% | Vela |
| `vec_sort_u64` | -69.40% | -69.49% | -69.31% | -45.42% | Vela |
| `str_to_u64` | -73.71% | -75.48% | -73.14% | -73.38% | Vela |
| `interner_100k` | -73.92% | -74.43% | -74.26% | -75.16% | Vela |
| `hex_decode` | -76.80% | -78.52% | -75.85% | -76.41% | Vela |
| `map_insert_u64` | -78.23% | -78.01% | -78.40% | -78.06% | Vela |
| `str_push` | -81.33% | -81.22% | -81.33% | -81.38% | Vela |
| `json_parse` | -83.02% | -81.92% | -83.09% | -84.42% | Vela |
| `map_u64_lookup` | -84.97% | -86.68% | -84.75% | -84.89% | Vela |
| `vec_push_pop` | -86.85% | -85.44% | -86.73% | -86.63% | Vela |
| `bytes_push` | -90.44% | -90.77% | -90.47% | -90.82% | Vela |
| `vec_push` | -92.22% | -92.39% | -92.20% | -92.30% | Vela |
| `vec_index_write` | -99.85% | -99.85% | -99.85% | -99.85% | Vela |

## Three Blood workloads with separate CPU measurements

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| vec_sum_i64 | -20.98% | -21.47% | Vela |
| u64_to_str | -89.27% | -89.09% | Vela |
| vec_index_write | -99.86% | -99.86% | Vela |

Vela won 3 of 3 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Vela kernels

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| fib | -92.56% | -92.49% | Vela |
| lcg | -98.42% | -98.43% | Vela |
| remainder | -17.70% | -18.27% | Vela |
| hailstone | -20.48% | -21.47% | Vela |
| strings | -79.72% | -78.37% | Vela |
| structs | -19.84% | -19.76% | Vela |
| heap | -62.48% | -64.01% | Vela |
| modules | -97.02% | -97.10% | Vela |
| signed | -10.88% | -10.82% | Vela |
| smooth | -21.73% | -21.84% | Vela |
| window | -41.00% | -43.18% | Vela |
| counts | -65.37% | -66.76% | Vela |
| packets | -74.55% | -73.99% | Vela |

Vela won 13 of 13 twice. Rust won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Build observations

Both compilers were already built. The first run supplies file sizes and the two runs supply the midpoint of the two build times. These observations exclude installed libraries. They say little about incremental builds or editor latency.

| Case | Vela KiB | Rust KiB | Vela ms | Rust ms |
| --- | ---: | ---: | ---: | ---: |
| textstat | 34.5 | 478.5 | 64.5 | 138.4 |
| ledger | 34.6 | 480.0 | 62.1 | 139.2 |
| manifest | 51.4 | 522.5 | 68.6 | 2115.4 |
| balance | 35.7 | 461.4 | 70.4 | 117.0 |
| tokens | 51.9 | 523.8 | 71.4 | 3081.3 |
| expenses | 87.8 | 445.6 | 103.4 | 2211.6 |
| http | 34.9 | 34.6 | 71.1 | 123.0 |
| http-patch | 88.5 | 71.6 | 75.9 | 131.2 |
| tcp | 51.8 | 479.2 | 65.8 | 131.3 |
| fanout | 69.2 | 490.1 | 67.4 | 229.6 |
