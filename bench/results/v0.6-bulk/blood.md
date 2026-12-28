# Vela versus Blood

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909)

Each percentage is Vela’s median time divided by Blood’s median time, minus one. Negative is faster for Vela. Strict CPU results require a CPU gap of at least 3% relative to the rival and a corrected paired sign test. Both runs must agree. Elapsed time is descriptive. The suites overlap and have no combined score.

## Which would I choose?

For a small ARM64 command-line program I would try Vela, particularly for text processing and single-stream downloads. For a new general-purpose application that needs portability, structured concurrency, generic types or a native GUI, I would choose Blood between these two. That judgment depends on the work. Neither project has established production readiness here.

**The clearest user-visible tradeoff is the four-stream download.** Relative to Blood, Vela's total client CPU changed by -23.8% and -25.3% in the two runs, while elapsed time changed by +43.8% and +46.3%. Waiting costs little CPU. For interactive transfers the elapsed result matters.

**Single-stream TCP and Expenses.** The new TCP client changed CPU by -22.8% and -20.6% and elapsed time by -12.5% and -6.0%. It can request a larger kernel queue. Expenses changed CPU by -5.1% and -5.1%. On the standard input the new database took 224 KiB instead of 176 KiB. Vela won the CPU test for Expenses in only one run. When all clients started from identical databases, neither 4 KiB nor 16 KiB pages gave Vela a repeatable CPU lead on the second fixture. In the extra TCP tests, the 12 MiB transfer repeated its win. The smaller transfer won only once.

**Numerical and library workloads.** The time difference for N-body was -48.6% to -39.2% against Blood. Rust is the closer numerical competitor. The BLAKE3 difference was +45.2% to +48.0% and Zstandard was +20.2% to +25.3%. These rows include the native libraries selected by each implementation.

## What limits the comparison?

- **One host.** These are optimized builds on one Apple Silicon Mac. The benchmark suites ran sequentially. Other development work was active on the machine. Balanced orders reduce bias, but close rankings can change. Linux ARM64 checks here cover correctness only.
- **Same answers, different work.** All three programs matched the 41 published checksums. The Vela port uses explicit loops for some closure pipelines, tags for error values and specialized loops for service dispatch. In indexed writes, a compiler proof removes overwritten stores and leaves 4,096 of four million writes. That large gap says little about arbitrary vector access.
- **Shared components.** The HTTP clients share a libcurl-based runtime with different counter implementations. The notebook measures one SQLite endpoint with a common C transport, a 72 KiB per-worker SQLite allocation pool on the Vela side, and fresh connections. This does not measure entire frameworks under production traffic.
- **Language and tooling.** Vela's strengths include concise syntax, explicit mutation and ownership transfer, machine-readable checks and a local MCP interface. Its compiler still depends on Rust and its UI library generates HTML. Blood ships a self-hosting compiler, structured tasks, generic types, a language server, package tools and GPU-based native UI. It targets more platforms, including x86-64 Linux and WebAssembly. The Blood 0.0.24 README also describes the release as early pre-alpha with gaps in ownership checks. No productivity, safety or agent-token advantage was measured.

See [Blood's project documentation](https://github.com/anomalyco/blood), the [pinned suite](https://github.com/anomalyco/blood/tree/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr) and [Vela's source and limits](https://github.com/xcrap/vela). To reproduce the numeric tables, run `python3 bench/head_to_head.py bench/results/v0.6-bulk` from the Vela root.

## Fresh processes

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| textstat | -35.26% | -35.51% | Vela | -28.28% | -26.03% |
| ledger | -12.64% | -16.10% | Vela | -7.09% | -11.12% |
| manifest | -16.65% | -15.63% | Vela | -11.57% | -8.70% |
| balance | -5.89% | -5.57% | Vela | -4.85% | -5.25% |
| tokens | -12.44% | -11.39% | changed | -8.51% | -7.39% |
| expenses | -5.06% | -5.13% | changed | -4.98% | -13.49% |
| http | -8.31% | -9.68% | Vela | -7.70% | -9.02% |
| http-patch | -6.54% | -7.59% | Vela | -5.52% | -4.51% |
| tcp | -22.80% | -20.58% | Vela | -12.51% | -5.99% |
| fanout | -23.76% | -25.30% | Vela | +43.84% | +46.31% |

Vela won 8 of 10 twice. Blood won 0 twice. 0 stayed inconclusive and 2 changed verdict.

## SQLite notebook server

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| 1 worker | -10.35% | -10.69% | Vela | -6.77% | -6.09% |
| 4 workers | -1.52% | -6.31% | changed | -3.34% | -1.64% |

Vela won 1 of 2 twice. Blood won 0 twice. 0 stayed inconclusive and 1 changed verdict.

Server CPU includes all workers. Wall time per request is batch time divided by 64, a measure of throughput. These measurements do not show tail latency.

## Additional controlled inputs

| Case | CPU 1 | CPU 2 | Repeated CPU verdict | Wall 1 | Wall 2 |
| --- | --- | --- | --- | --- | --- |
| expenses-4096 | -1.72% | -0.54% | inconclusive | -2.69% | -4.32% |
| expenses-16384 | -3.25% | +2.65% | inconclusive | -1.71% | +0.41% |
| tcp-131089 | -10.15% | -9.92% | changed | -6.22% | -0.22% |
| tcp-12582985 | -25.02% | -21.70% | Vela | -5.63% | -4.98% |

Vela won 1 of 4 twice. Blood won 0 twice. 2 stayed inconclusive and 1 changed verdict.

Expense labels give database page sizes in bytes. Every program started from a copy of the same empty database and imported 4,507 purchases plus 100 updates. TCP labels give the total bytes in one random stream. The client socket settings differ. These tests are separate from the ten apps.

## All 41 pinned Blood workloads

Vela had the lower median on 38, 37, 38, 38 rows respectively. Across all four runs Vela led on 35, Blood led on 2 and 4 had mixed ranks or ties.

Requiring at least 3% less elapsed time than the other program in **each** run leaves 34 for Vela, 2 for Blood and 5 close or mixed. This descriptive check uses no sign test. Each run includes all six language orders, with five calls per process.

| Case | Run 1 | Run 2 | Run 3 | Run 4 | 3% in all four |
| --- | ---: | ---: | ---: | ---: | --- |
| `blake3_16mb` | +47.95% | +47.72% | +47.73% | +45.16% | Blood |
| `zstd_decompress` | +25.27% | +21.56% | +23.64% | +20.21% | Blood |
| `service_dispatch` | +2.14% | -0.08% | -1.40% | -0.40% | close or mixed |
| `utf8_validate_16mb` | -3.16% | +0.16% | -0.99% | +0.11% | close or mixed |
| `str_join` | -2.07% | +2.08% | -4.22% | -7.04% | close or mixed |
| `bytes_eq` | -3.92% | -9.22% | +3.01% | -3.47% | close or mixed |
| `map_str_insert` | -2.64% | -5.92% | -3.03% | -8.59% | close or mixed |
| `arena_alloc_20k` | -7.47% | -3.46% | -6.02% | -6.60% | Vela |
| `f64_parse_and_fmt` | -9.06% | -8.34% | -8.11% | -8.59% | Vela |
| `ast_enum_fold` | -3.37% | -8.76% | -9.17% | -8.89% | Vela |
| `heapsort` | -15.13% | -13.38% | -9.88% | -12.97% | Vela |
| `hashmap` | -15.40% | -13.24% | -13.53% | -7.96% | Vela |
| `nested_map_vec_mut` | -14.12% | -12.98% | -13.02% | -13.83% | Vela |
| `vec_sort_u64` | -16.57% | -13.79% | -10.37% | -14.26% | Vela |
| `sha256_16mb` | -15.47% | -15.43% | -14.81% | -16.12% | Vela |
| `wire_varint_codec` | -16.28% | -16.28% | -16.45% | -19.67% | Vela |
| `interner_100k` | -19.84% | -21.97% | -13.26% | -14.58% | Vela |
| `alloc_churn_mixed` | -17.49% | -11.23% | -20.01% | -18.83% | Vela |
| `map_count_words` | -18.67% | -20.21% | -21.06% | -23.01% | Vela |
| `hex_decode` | -23.76% | -26.07% | -24.81% | -24.20% | Vela |
| `vec_sum_i64` | -29.20% | -21.08% | -29.74% | -25.66% | Vela |
| `hex_encode` | -20.79% | -30.06% | -28.67% | -28.01% | Vela |
| `fails_propagate` | -35.33% | -29.98% | -27.99% | -29.61% | Vela |
| `closure_hof_chain` | -32.96% | -33.26% | -33.43% | -31.82% | Vela |
| `map_insert_u64` | -36.70% | -40.13% | -37.09% | -35.87% | Vela |
| `str_to_u64` | -39.03% | -36.69% | -35.64% | -38.08% | Vela |
| `nbody` | -39.32% | -39.85% | -48.55% | -39.20% | Vela |
| `u64_to_str` | -41.30% | -40.64% | -39.82% | -39.22% | Vela |
| `json_parse` | -43.84% | -41.25% | -41.54% | -36.06% | Vela |
| `diff_10k` | -53.54% | -50.19% | -53.98% | -58.52% | Vela |
| `vec_sort_str` | -57.74% | -57.01% | -58.04% | -54.87% | Vela |
| `bitset_and` | -63.75% | -59.39% | -59.23% | -58.32% | Vela |
| `str_split_lines` | -67.23% | -69.02% | -62.88% | -69.60% | Vela |
| `bytes_find_any` | -74.20% | -74.99% | -74.03% | -73.87% | Vela |
| `vec_push_pop` | -73.49% | -73.66% | -75.45% | -76.79% | Vela |
| `particles` | -78.45% | -77.32% | -78.61% | -77.31% | Vela |
| `map_u64_lookup` | -81.78% | -81.03% | -83.15% | -82.38% | Vela |
| `vec_push` | -84.10% | -82.48% | -82.03% | -83.52% | Vela |
| `str_push` | -88.49% | -85.68% | -87.29% | -88.13% | Vela |
| `bytes_push` | -91.56% | -91.49% | -92.09% | -91.77% | Vela |
| `vec_index_write` | -99.87% | -99.86% | -99.88% | -99.86% | Vela |

## Three Blood workloads with separate CPU measurements

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| vec_sum_i64 | -23.99% | -28.79% | Vela |
| u64_to_str | -39.87% | -41.61% | Vela |
| vec_index_write | -99.86% | -99.86% | Vela |

Vela won 3 of 3 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Vela kernels

| Case | CPU 1 | CPU 2 | Repeated CPU verdict |
| --- | --- | --- | --- |
| fib | -92.52% | -92.51% | Vela |
| lcg | -98.44% | -98.44% | Vela |
| remainder | -18.39% | -17.90% | Vela |
| hailstone | -20.97% | -20.36% | Vela |
| strings | -43.65% | -43.03% | Vela |
| structs | -19.94% | -19.91% | Vela |
| heap | -63.14% | -63.37% | Vela |
| modules | -97.14% | -97.16% | Vela |
| signed | -26.33% | -26.89% | Vela |
| smooth | -21.65% | -21.07% | Vela |
| window | -43.43% | -43.10% | Vela |
| counts | -43.48% | -44.40% | Vela |
| packets | -74.83% | -74.36% | Vela |

Vela won 13 of 13 twice. Blood won 0 twice. 0 stayed inconclusive and 0 changed verdict.

## Build observations

Both compilers were already built. The first run supplies file sizes and the two runs supply the midpoint of the two build times. These observations exclude installed libraries. They say little about incremental builds or editor latency.

| Case | Vela KiB | Blood KiB | Vela ms | Blood ms |
| --- | ---: | ---: | ---: | ---: |
| textstat | 34.4 | 197.4 | 72.1 | 446.5 |
| ledger | 34.5 | 197.4 | 97.2 | 691.5 |
| manifest | 51.4 | 359.3 | 105.7 | 698.1 |
| balance | 35.6 | 181.5 | 68.5 | 480.7 |
| tokens | 51.9 | 262.1 | 70.2 | 492.4 |
| expenses | 87.7 | 343.5 | 105.0 | 557.9 |
| http | 34.9 | 70.8 | 64.0 | 407.2 |
| http-patch | 71.6 | 91.2 | 68.9 | 379.4 |
| tcp | 51.8 | 377.5 | 86.8 | 565.4 |
| fanout | 69.0 | 410.2 | 64.8 | 556.1 |
