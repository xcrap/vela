# Vela 0.5 first performance run

This snapshot predates the adaptive UTF-8 validator. See the [final repeat](../v0.5-performance/README.md) for measurements of the current code.

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**The strict performance gate failed.** Vela won 14 of 20 application comparisons twice. All 41 official Blood checksums matched in both runs. Vela had the lowest elapsed time on 29 workloads in the first run, 29 in the repeat and 29 in both.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 14 | 0 | 6 |
| Apps including HTTP and TCP | 2 | 15 | 0 | 5 |
| Notebook server | 1 | 0 | 0 | 4 |
| Notebook server | 2 | 0 | 0 | 4 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 21 | 0 | 5 |
| Vela kernels | 2 | 21 | 0 | 5 |

Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md).

## What changed since the initial 0.5 run

The [initial results](../v0.5/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 23 workloads originally and 29 here. Repeated application wins changed from 10 to 14 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — `bitset_and`, `closure_hof_chain`, `fails_propagate`, `map_str_insert`, `str_join`, `str_push`.
- Previous leads that did not repeat — none.
- Gained repeated application wins — `balance` vs Blood, `balance` vs Rust, `fanout` vs Blood, `manifest` vs Blood.
- Lost repeated application wins — none.

## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

| Workload | Rival | First run | Repeat |
| --- | --- | --- | --- |
| `tokens` | Blood | -11.04% · 21/30 · pairs | -9.18% · 23/30 · pairs |
| `expenses` | Blood | -1.28% · 21/30 · margin + pairs | -0.86% · 19/30 · margin + pairs |
| `expenses` | Rust | -2.30% · 26/30 · margin | -2.63% · 29/30 · margin |
| `tcp` | Blood | -9.90% · 22/30 · pairs | -5.74% · 23/30 · win |
| `tcp` | Rust | -4.17% · 22/30 · pairs | -4.44% · 19/30 · pairs |
| `fanout` | Rust | +0.99% · 16/30 · margin + pairs | +3.40% · 16/30 · margin + pairs |
| `web_notes` | Blood | +1.02% · 11/24 · margin + pairs | +0.40% · 7/24 · margin + pairs |
| `web_notes` | Rust | +0.14% · 14/24 · margin + pairs | +0.92% · 4/24 · margin + pairs |
| `web_notes_4` | Blood | -0.11% · 12/24 · margin + pairs | +0.55% · 7/24 · margin + pairs |
| `web_notes_4` | Rust | +1.22% · 7/24 · margin + pairs | +1.46% · 6/24 · margin + pairs |
| `signed` | Rust | +1.67% · 4/24 · margin + pairs | +2.74% · 1/24 · margin + pairs |
| `smooth` | Blood | +1.46% · 6/24 · margin + pairs | +1.36% · 2/24 · margin + pairs |
| `smooth` | Rust | +2.09% · 1/24 · margin + pairs | +1.35% · 3/24 · margin + pairs |
| `window` | Blood | -0.81% · 18/24 · margin + pairs | -0.20% · 16/24 · margin + pairs |
| `window` | Rust | +0.19% · 15/24 · margin + pairs | -0.07% · 9/24 · margin + pairs |

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 2.330 | 2.289 | -1.7% | 100.539 | 58.233 | 106,552 | 35,272 |
| ledger | 2.765 | 2.729 | -1.3% | 101.656 | 56.857 | 106,616 | 35,352 |
| manifest | 2.084 | 1.860 | -10.7% | 112.897 | 65.991 | 107,672 | 53,832 |
| balance | 8.461 | 8.101 | -4.3% | 107.747 | 56.727 | 108,024 | 36,504 |
| tokens | 1.456 | 1.445 | -0.8% | 116.655 | 72.114 | 108,168 | 70,920 |
| expenses | 9.477 | 9.287 | -2.0% | 164.738 | 102.089 | 163,560 | 90,504 |
| http | 5.871 | 5.638 | -4.0% | 173.745 | 60.050 | 184,232 | 35,688 |
| http-patch | 6.017 | 5.845 | -2.9% | 176.473 | 60.051 | 184,392 | 73,288 |
| tcp | 2.090 | 2.033 | -2.7% | 117.629 | 54.221 | 127,080 | 53,288 |
| fanout | 5.780 | 5.451 | -5.7% | 123.646 | 55.617 | 127,128 | 70,888 |

The JSON scanner reuses exact key and separator spellings for small sibling objects. It still validates each value and falls back on a mismatch. Balance uses the read-only SQLite scan API with a 64 KiB private cache hint for ordinary file paths. TCP tasks can reuse one read notification on a ready stream after rechecking its deadline. Payloads, inputs and competitor implementations are unchanged.

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `fails_propagate` | 5.070 | 1.366 | -73.1% | yes |
| `vec_sort_u64` | 1.767 | 0.788 | -55.4% | no |
| `str_push` | 0.754 | 0.073 | -90.3% | yes |
| `str_join` | 12.960 | 12.391 | -4.4% | yes |
| `service_dispatch` | 6.452 | 6.079 | -5.8% | no |
| `map_count_words` | 6.041 | 5.733 | -5.1% | yes |
| `closure_hof_chain` | 0.792 | 0.504 | -36.4% | yes |
| `utf8_validate_16mb` | 1.576 | 1.361 | -13.6% | no |
| `nested_map_vec_mut` | 4.319 | 4.151 | -3.9% | yes |
| `map_str_insert` | 2.503 | 2.381 | -4.9% | yes |
| `interner_100k` | 0.757 | 0.691 | -8.7% | yes |
| `bitset_and` | 0.054 | 0.023 | -58.0% | yes |
| `arena_alloc_20k` | 0.424 | 0.395 | -6.9% | no |
| `vec_index_write` | 0.00148 | 0.0015 | +1.4% | yes |
| `map_u64_lookup` | 0.066 | 0.067 | +1.3% | yes |
| `hex_encode` | 0.095 | 0.097 | +1.5% | yes |
| `hex_decode` | 0.214 | 0.216 | +0.9% | yes |
| `vec_push_pop` | 0.622 | 0.625 | +0.5% | yes |
| `bytes_push` | 0.125 | 0.128 | +2.6% | yes |
| `bytes_eq` | 0.148 | 0.153 | +2.8% | no |
| `vec_sum_i64` | 0.286 | 0.290 | +1.5% | yes |
| `u64_to_str` | 11.541 | 11.546 | +0.0% | yes |
| `str_to_u64` | 0.607 | 0.613 | +1.1% | yes |
| `str_split_lines` | 0.283 | 0.291 | +2.8% | yes |
| `vec_push` | 0.260 | 0.271 | +4.2% | yes |
| `diff_10k` | 1.019 | 1.033 | +1.4% | yes |
| `vec_sort_str` | 0.892 | 0.911 | +2.1% | yes |
| `json_parse` | 1.183 | 1.208 | +2.2% | yes |
| `zstd_decompress` | 2.960 | 2.997 | +1.2% | no |
| `ast_enum_fold` | 2.823 | 2.894 | +2.5% | yes |
| `sha256_16mb` | 5.395 | 5.477 | +1.5% | yes |
| `alloc_churn_mixed` | 14.631 | 14.714 | +0.6% | yes |
| `f64_parse_and_fmt` | 5.888 | 5.988 | +1.7% | no |
| `blake3_16mb` | 7.116 | 7.237 | +1.7% | no |
| `bytes_find_any` | 9.831 | 10.049 | +2.2% | no |
| `map_insert_u64` | 10.189 | 10.423 | +2.3% | yes |
| `hashmap` | 3.572 | 3.859 | +8.0% | no |
| `particles` | 21.622 | 22.009 | +1.8% | yes |
| `wire_varint_codec` | 10.858 | 11.426 | +5.2% | no |
| `nbody` | 50.855 | 51.732 | +1.7% | no |
| `heapsort` | 50.599 | 51.534 | +1.8% | yes |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects six source offsets per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.349 | 3.554 | 5.779 | 3.681 | 50.444 | win | win | win | win |
| ledger | 2.789 | 3.343 | 3.352 | 3.253 | 72.692 | win | win | win | win |
| manifest | 1.942 | 2.352 | 2.603 | 9.313 | 46.294 | win | win | win | win |
| balance | 8.267 | 8.646 | 8.720 | 8.498 | 49.052 | win | win | inconclusive | win |
| tokens | 1.450 | 1.631 | 1.743 | 3.088 | 43.795 | inconclusive | win | win | win |
| expenses | 9.328 | 9.449 | 9.548 | 11.117 | 49.418 | inconclusive | inconclusive | win | win |
| http | 5.671 | 6.059 | 6.024 | 5.977 | 43.599 | win | win | win | win |
| http-patch | 5.788 | 6.221 | 6.341 | 6.188 | 43.449 | win | win | win | win |
| tcp | 1.988 | 2.207 | 2.075 | 1.971 | 42.858 | inconclusive | inconclusive | inconclusive | win |
| fanout | 5.403 | 6.343 | 5.350 | 3.921 | 48.211 | win | inconclusive | inconclusive | win |

Vela vs Blood and Rust · 14 won · 0 lost · 6 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.230 | 3.391 | 5.558 | 3.546 | 48.825 | win | win | win | win |
| ledger | 2.668 | 3.187 | 3.178 | 3.081 | 70.641 | win | win | win | win |
| manifest | 1.778 | 2.248 | 2.425 | 9.007 | 44.371 | win | win | win | win |
| balance | 7.934 | 8.354 | 8.325 | 8.116 | 46.763 | win | win | inconclusive | win |
| tokens | 1.439 | 1.585 | 1.678 | 2.987 | 41.639 | inconclusive | win | win | win |
| expenses | 9.246 | 9.326 | 9.496 | 11.133 | 49.160 | inconclusive | inconclusive | win | win |
| http | 5.604 | 6.071 | 5.946 | 6.004 | 43.341 | win | win | win | win |
| http-patch | 5.901 | 6.330 | 6.288 | 6.332 | 43.469 | win | win | win | win |
| tcp | 2.078 | 2.204 | 2.174 | 1.990 | 43.138 | win | inconclusive | inconclusive | win |
| fanout | 5.498 | 6.383 | 5.317 | 3.985 | 48.129 | win | inconclusive | inconclusive | win |

Vela vs Blood and Rust · 15 won · 0 lost · 5 inconclusive

Vela won 14 of 20 comparisons twice. The remaining 6 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `manifest`, `balance`, `http`, `http-patch`, `fanout`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `balance`, `tokens`, `http`, `http-patch`.

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 76.767 | 75.995 | 76.663 | inconclusive | inconclusive | 136.840 | 134.928 | 135.495 |
| [pool · 4 / 4](pool.json) | 98.925 | 99.038 | 97.733 | inconclusive | inconclusive | 91.634 | 89.809 | 89.911 |
| [web-repeat · 1 / 1](web-repeat.json) | 78.218 | 77.905 | 77.509 | inconclusive | inconclusive | 138.351 | 138.465 | 137.103 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 95.508 | 94.985 | 94.137 | inconclusive | inconclusive | 89.119 | 89.768 | 88.412 |

Vela won 0 of 4 comparisons twice. The remaining 4 comparisons had inconclusive or changing verdicts.


### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 1.564 | 2.646 | 298.428 | 147368 |
| web · 1 | Blood | 1.661 | 2.694 | 589.031 | 455736 |
| web · 1 | Rust | 2.037 | 3.054 | 378.520 | 1516936 |
| pool · 4 | Vela | 5.811 | 9.568 | 295.422 | 147368 |
| pool · 4 | Blood | 6.052 | 9.816 | 584.278 | 455736 |
| pool · 4 | Rust | 7.500 | 11.403 | 364.191 | 1516936 |
| web-repeat · 1 | Vela | 1.589 | 2.641 | 295.911 | 147368 |
| web-repeat · 1 | Blood | 1.692 | 2.747 | 607.967 | 455736 |
| web-repeat · 1 | Rust | 2.002 | 3.054 | 400.210 | 1516936 |
| pool-repeat · 4 | Vela | 5.944 | 9.809 | 299.528 | 147368 |
| pool-repeat · 4 | Blood | 6.250 | 10.130 | 579.011 | 455736 |
| pool-repeat · 4 | Rust | 7.727 | 11.630 | 366.756 | 1516936 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **29 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `sha256_16mb`.

- Against Blood the Vela median was lower on 31, equal on 0 and higher on 10.
- Against Rust the Vela median was lower on 31, equal on 0 and higher on 10.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **29 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `sha256_16mb`.

- Against Blood the Vela median was lower on 31, equal on 0 and higher on 10.
- Against Rust the Vela median was lower on 33, equal on 0 and higher on 8.

Vela had the lowest median in both runs on `vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

These five rows cost the most extra milliseconds per call relative to the faster rival in the repeat. Input sizes differ, so the list prioritizes time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `nbody` | 50.821 | Rust | 38.878 | 11.943 |
| `wire_varint_codec` | 11.205 | Blood | 8.192 | 3.013 |
| `f64_parse_and_fmt` | 5.945 | Blood | 3.093 | 2.852 |
| `blake3_16mb` | 7.121 | Blood | 4.838 | 2.283 |
| `hashmap` | 3.965 | Blood | 3.418 | 0.547 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.289 | 0.370 | 0.362 | 0.290 | 0.425 | 0.411 |
| `bytes_eq` | 0.155 | 0.150 | 0.154 | 0.150 | 0.146 | 0.151 |
| `str_split_lines` | 0.291 | 0.847 | 0.881 | 0.291 | 0.825 | 0.846 |
| `u64_to_str` | 11.766 | 20.072 | 26.999 | 11.325 | 19.388 | 26.082 |
| `str_to_u64` | 0.620 | 0.995 | 2.335 | 0.606 | 0.959 | 2.274 |
| `hex_encode` | 0.099 | 0.138 | 0.140 | 0.095 | 0.135 | 0.137 |
| `hex_decode` | 0.220 | 0.294 | 0.919 | 0.213 | 0.285 | 0.897 |
| `json_parse` | 1.233 | 1.960 | 6.919 | 1.184 | 1.881 | 6.627 |
| `blake3_16mb` | 7.353 | 4.985 | 7.311 | 7.121 | 4.838 | 7.145 |
| `arena_alloc_20k` | 0.402 | 0.351 | 0.362 | 0.387 | 0.332 | 0.349 |
| `interner_100k` | 0.710 | 0.843 | 2.706 | 0.673 | 0.809 | 2.600 |
| `bitset_and` | 0.023 | 0.058 | 0.050 | 0.022 | 0.054 | 0.047 |
| `map_u64_lookup` | 0.069 | 0.358 | 0.458 | 0.066 | 0.350 | 0.435 |
| `map_str_insert` | 2.430 | 2.508 | 4.136 | 2.332 | 2.447 | 4.004 |
| `diff_10k` | 1.062 | 2.294 | 2.012 | 1.004 | 2.248 | 1.945 |
| `str_push` | 0.074 | 0.650 | 0.405 | 0.072 | 0.629 | 0.392 |
| `map_count_words` | 5.854 | 7.240 | 8.874 | 5.612 | 7.076 | 8.157 |
| `vec_sort_str` | 0.929 | 2.166 | 2.116 | 0.892 | 2.101 | 2.086 |
| `str_join` | 12.619 | 13.215 | 16.266 | 12.162 | 12.728 | 15.834 |
| `vec_sort_u64` | 0.804 | 0.727 | 2.052 | 0.773 | 0.719 | 1.946 |
| `bytes_push` | 0.131 | 1.079 | 1.374 | 0.126 | 1.528 | 1.331 |
| `map_insert_u64` | 10.661 | 16.419 | 48.543 | 10.184 | 15.792 | 46.750 |
| `vec_index_write` | 0.0015 | 1.150 | 1.018 | 0.0015 | 1.104 | 0.990 |
| `vec_push_pop` | 0.637 | 2.671 | 4.553 | 0.614 | 2.550 | 4.333 |
| `vec_push` | 0.283 | 1.542 | 3.203 | 0.259 | 1.462 | 3.134 |
| `heapsort` | 52.891 | 57.978 | 56.904 | 50.178 | 56.256 | 54.831 |
| `nbody` | 52.642 | 70.140 | 40.307 | 50.821 | 67.640 | 38.878 |
| `particles` | 22.404 | 99.725 | 53.459 | 21.613 | 96.259 | 51.659 |
| `hashmap` | 3.752 | 3.357 | 3.394 | 3.965 | 3.418 | 3.439 |
| `ast_enum_fold` | 2.966 | 3.034 | 3.004 | 2.822 | 2.974 | 2.933 |
| `closure_hof_chain` | 0.510 | 0.766 | 0.766 | 0.497 | 0.745 | 0.744 |
| `fails_propagate` | 1.383 | 1.993 | 2.409 | 1.349 | 1.923 | 2.355 |
| `service_dispatch` | 6.191 | 6.171 | 6.163 | 5.968 | 5.963 | 5.970 |
| `alloc_churn_mixed` | 14.924 | 19.249 | 21.697 | 14.504 | 18.099 | 21.161 |
| `nested_map_vec_mut` | 4.200 | 4.933 | 5.004 | 4.102 | 4.720 | 4.776 |
| `bytes_find_any` | 10.236 | 34.201 | 9.914 | 9.862 | 32.807 | 9.581 |
| `utf8_validate_16mb` | 1.374 | 0.890 | 1.244 | 1.348 | 0.862 | 1.202 |
| `f64_parse_and_fmt` | 6.031 | 3.142 | 3.884 | 5.945 | 3.093 | 3.816 |
| `wire_varint_codec` | 11.647 | 8.497 | 9.668 | 11.205 | 8.192 | 9.233 |
| `zstd_decompress` | 3.040 | 2.528 | 3.063 | 2.953 | 2.447 | 2.936 |
| `sha256_16mb` | 5.557 | 6.609 | 6.505 | 5.397 | 6.367 | 6.328 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The wire encoder has a one-byte path. The hash table places keys and values in adjacent slots and preserves its hash and probe sequence. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters still cover byte equality, floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.278 | 0.322 | 0.322 | 0.326 | 10.109 | win | win |
| u64_to_str | 11.279 | 19.397 | 106.026 | 73.495 | 207.660 | win | win |
| vec_index_write | 0.00138 | 0.994 | 0.993 | 0.996 | 6.991 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.278 | 0.322 | 0.321 | 0.325 | 10.182 | win | win |
| u64_to_str | 11.286 | 19.402 | 103.372 | 73.544 | 207.295 | win | win |
| vec_index_write | 0.00138 | 0.997 | 0.995 | 0.997 | 6.973 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.153 | 2.053 | 2.051 | 1.989 | 16.849 | win | win |
| lcg | 0.064 | 4.103 | 4.095 | 3.966 | 7.975 | win | win |
| remainder | 3.345 | 4.114 | 4.106 | 3.917 | 3.984 | win | win |
| hailstone | 1.626 | 2.059 | 2.067 | 1.995 | 6.516 | win | win |
| strings | 0.661 | 1.129 | 3.003 | 2.258 | 1.556 | win | win |
| structs | 3.080 | 3.865 | 3.858 | 3.714 | 28.320 | win | win |
| heap | 0.760 | 2.092 | 2.093 | 2.032 | 29.363 | win | win |
| modules | 0.022 | 0.774 | 0.772 | 0.742 | 16.255 | win | win |
| signed | 1.344 | 1.587 | 1.322 | 1.544 | 8.930 | win | inconclusive |
| smooth | 2.086 | 2.056 | 2.043 | 1.492 | 7.359 | inconclusive | inconclusive |
| window | 2.105 | 2.122 | 2.101 | 2.037 | 14.832 | inconclusive | inconclusive |
| counts | 0.650 | 1.186 | 1.938 | 2.284 | 2.141 | win | win |
| packets | 0.299 | 1.160 | 1.159 | 1.118 | 18.259 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.149 | 1.988 | 1.986 | win | win |
| lcg | 0.061 | 3.823 | 3.871 | win | win |
| remainder | 3.189 | 3.729 | 3.737 | win | win |
| hailstone | 1.580 | 1.995 | 1.997 | win | win |
| strings | 0.648 | 1.129 | 2.952 | win | win |
| structs | 2.976 | 3.715 | 3.691 | win | win |
| heap | 0.737 | 2.018 | 2.035 | win | win |
| modules | 0.022 | 0.751 | 0.742 | win | win |
| signed | 1.309 | 1.536 | 1.274 | win | inconclusive |
| smooth | 2.004 | 1.977 | 1.977 | inconclusive | inconclusive |
| window | 2.037 | 2.041 | 2.039 | inconclusive | inconclusive |
| counts | 0.626 | 1.145 | 1.961 | win | win |
| packets | 0.289 | 1.124 | 1.124 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Vela won 21 of 26 comparisons twice. The remaining 5 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `signed`, `counts`, `packets`.
- Repeated wins against Rust on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `counts`, `packets`.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 6.663 | 8.139 | 2.50 |
| cold | tokscale | 41.029 | 145.626 | 19.12 |
| warm | vela | 6.601 | 8.092 | 2.48 |
| warm | tokscale | 39.864 | 17.666 | 17.73 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.

## Follow-up experiments

These are Vela-only checks of alternatives after the two measured runs. No change below entered the measured compiler. The timings are useful for choosing where to profile next. They carry no cross-language verdict.

- **SQLite imports.** The expense app binds the entire validated document once with `SQLITE_STATIC`. A separate test with `SQLITE_PREPARE_PERSISTENT` yielded median process CPU of 8.986 ms against 9.008 ms for the existing prepare call. It was faster on 19 of 32 alternating pairs. Each launch used a fresh database and verified every stored row. Keep the existing preparation policy and profile JSON extraction separately from storage.
- **UTF-8.** Removing the ASCII check and accumulating error flags lowered the mixed 16 MiB median from 1.348 to 1.235 ms in 11 interleaved trials, but a separate 16 MiB ASCII input went from 0.156 to 1.232 ms. Preserve the ASCII path.
- **Sorting.** Doubling the number of high-bit buckets cost 0.787 ms against 0.771 ms for the current medium sort in 15 interleaved trials. The stack scratch alternative changed the median by less than 1% at the cost of a much larger stack frame.
- **Wire codec.** This row took 5.2% longer on average across the two medians than in the initial snapshot. Separating two shifted XOR operations reduced the median by only 1.2% in 21 pairs. Expanding four steps of both varint loops increased the median from 10.95 to 13.18 ms in eight trials. Measure register pressure and branch costs before expanding these loops further.
