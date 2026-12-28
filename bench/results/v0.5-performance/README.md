# Vela 0.5 performance update

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**The strict performance gate failed.** Vela won 14 of 20 application comparisons twice. All 41 official Blood checksums matched in both runs. Vela had the lowest elapsed time on 31 workloads in the first run, 30 in the repeat and 30 in both.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 15 | 0 | 5 |
| Apps including HTTP and TCP | 2 | 14 | 0 | 6 |
| Notebook server | 1 | 0 | 0 | 4 |
| Notebook server | 2 | 0 | 0 | 4 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 21 | 0 | 5 |
| Vela kernels | 2 | 21 | 0 | 5 |

Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md).

## Adaptive UTF-8 validation

The [first performance run](../v0.5-performance-first/README.md) recorded 29 repeated elapsed-time leads and 14 repeated application wins. We then changed UTF-8 validation and ran all suites twice again. This report uses only the later measurements. All runs used the original checksum set. Experimental results, including unsuccessful SQLite, wire codec and sorting changes, are [recorded separately](../v0.5-performance-first/README.md#follow-up-experiments).

The [validator](../../../packages/vela/src/runtime/utf8.c) classifies adjacent bytes with SIMD lookup tables. It checks for a pending continuation when switching to ASCII. For mixed raw buffers it can check 4 KiB in one pass using overlapping loads, with a separate bounded tail. Raw UTF-8 permits NUL, while text rejects it. The [independent scalar check](../../../packages/vela/tests/utf8_reference.c) passed 36,740,332 comparisons on each of the native and baseline ARM64 builds. These were correctness checks.

| UTF-8 validation, 16 MiB | Vela ms | Blood ms | Rust ms |
| --- | ---: | ---: | ---: |
| Earlier run | 1.37362 | 0.89048 | 1.24381 |
| Earlier repeat | 1.34815 | 0.86215 | 1.20237 |
| Current run | 0.85706 | 0.86087 | 1.20252 |
| Current repeat | 0.85669 | 0.86267 | 1.20240 |

- Lower than Blood in both elapsed-time runs on 32 of 41 workloads.
- Lower than Rust in both elapsed-time runs on 32 of 41 workloads.
- Still missing a repeated lead over both rivals on `bytes_eq`, `blake3_16mb`, `arena_alloc_20k`, `vec_sort_u64`, `nbody`, `hashmap`, `service_dispatch`, `bytes_find_any`, `f64_parse_and_fmt`, `wire_varint_codec`, `zstd_decompress`.

### Close elapsed-time results

These rows were within 3% of the faster rival in at least one run. A negative percentage favors Vela. The official workload table uses elapsed time, so small leads contribute to the count of lowest medians but do not establish strict CPU wins.

| Workload | First run | Repeat |
| --- | ---: | ---: |
| `bytes_eq` | +1.403% | +0.259% |
| `map_str_insert` | -2.770% | -1.532% |
| `service_dispatch` | -0.055% | +0.135% |
| `bytes_find_any` | +3.393% | +2.638% |
| `utf8_validate_16mb` | -0.443% | -0.693% |

## What changed since the initial 0.5 run

The [initial results](../v0.5/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 23 workloads originally and 30 here. Repeated application wins changed from 10 to 14 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — `bitset_and`, `closure_hof_chain`, `fails_propagate`, `map_str_insert`, `str_join`, `str_push`, `utf8_validate_16mb`.
- Previous leads that did not repeat — none.
- Gained repeated application wins — `balance` vs Blood, `balance` vs Rust, `fanout` vs Blood, `manifest` vs Blood.
- Lost repeated application wins — none.

## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

| Workload | Rival | First run | Repeat |
| --- | --- | --- | --- |
| `tokens` | Blood | -9.22% · 22/30 · pairs | -9.65% · 21/30 · pairs |
| `expenses` | Blood | -0.99% · 22/30 · margin + pairs | -2.45% · 19/30 · margin + pairs |
| `expenses` | Rust | -2.79% · 25/30 · margin | -2.21% · 23/30 · margin + pairs |
| `tcp` | Blood | -9.59% · 22/30 · pairs | -8.13% · 20/30 · pairs |
| `tcp` | Rust | -5.74% · 23/30 · win | -10.70% · 20/29 · pairs |
| `fanout` | Rust | +3.77% · 9/30 · margin + pairs | +4.98% · 9/30 · margin + pairs |
| `web_notes` | Blood | +0.36% · 9/24 · margin + pairs | -0.34% · 14/24 · margin + pairs |
| `web_notes` | Rust | +0.22% · 9/24 · margin + pairs | +0.96% · 10/23 · margin + pairs |
| `web_notes_4` | Blood | -0.04% · 10/24 · margin + pairs | -0.15% · 15/24 · margin + pairs |
| `web_notes_4` | Rust | -0.07% · 10/24 · margin + pairs | +0.66% · 12/24 · margin + pairs |
| `signed` | Rust | +2.41% · 0/24 · margin + pairs | +2.64% · 0/24 · margin + pairs |
| `smooth` | Blood | +1.57% · 0/24 · margin + pairs | +1.42% · 1/24 · margin + pairs |
| `smooth` | Rust | +1.27% · 0/24 · margin + pairs | +1.26% · 1/24 · margin + pairs |
| `window` | Blood | +0.05% · 11/24 · margin + pairs | -0.53% · 16/24 · margin + pairs |
| `window` | Rust | +0.21% · 4/24 · margin + pairs | -0.15% · 15/24 · margin + pairs |

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 2.330 | 2.112 | -9.3% | 100.539 | 53.972 | 106,552 | 35,272 |
| ledger | 2.765 | 2.695 | -2.6% | 101.656 | 55.106 | 106,616 | 35,352 |
| manifest | 2.084 | 2.016 | -3.3% | 112.897 | 64.639 | 107,672 | 53,832 |
| balance | 8.461 | 8.118 | -4.0% | 107.747 | 56.699 | 108,024 | 36,504 |
| tokens | 1.456 | 1.521 | +4.5% | 116.655 | 72.518 | 108,168 | 70,920 |
| expenses | 9.477 | 9.629 | +1.6% | 164.738 | 102.313 | 163,560 | 90,504 |
| http | 5.871 | 5.721 | -2.6% | 173.745 | 55.442 | 184,232 | 35,688 |
| http-patch | 6.017 | 6.376 | +6.0% | 176.473 | 59.506 | 184,392 | 73,288 |
| tcp | 2.090 | 2.227 | +6.6% | 117.629 | 58.867 | 127,080 | 53,288 |
| fanout | 5.780 | 5.663 | -2.0% | 123.646 | 60.462 | 127,128 | 70,888 |

The JSON scanner reuses exact key and separator spellings for small sibling objects. It still validates each value and falls back on a mismatch. Balance uses the read-only SQLite scan API with a 64 KiB private cache hint for ordinary file paths. TCP tasks can reuse one read notification on a ready stream after rechecking its deadline. Payloads, inputs and competitor implementations are unchanged.

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `fails_propagate` | 5.070 | 1.355 | -73.3% | yes |
| `vec_sort_u64` | 1.767 | 0.784 | -55.6% | no |
| `utf8_validate_16mb` | 1.576 | 0.857 | -45.6% | yes |
| `str_push` | 0.754 | 0.072 | -90.4% | yes |
| `str_join` | 12.960 | 12.347 | -4.7% | yes |
| `service_dispatch` | 6.452 | 5.952 | -7.7% | no |
| `closure_hof_chain` | 0.792 | 0.497 | -37.3% | yes |
| `map_count_words` | 6.041 | 5.772 | -4.4% | yes |
| `nested_map_vec_mut` | 4.319 | 4.204 | -2.7% | yes |
| `map_str_insert` | 2.503 | 2.398 | -4.2% | yes |
| `hashmap` | 3.572 | 3.486 | -2.4% | no |
| `ast_enum_fold` | 2.823 | 2.736 | -3.1% | yes |
| `particles` | 21.622 | 21.561 | -0.3% | yes |
| `arena_alloc_20k` | 0.424 | 0.388 | -8.6% | no |
| `bitset_and` | 0.054 | 0.022 | -59.0% | yes |
| `interner_100k` | 0.757 | 0.727 | -3.9% | yes |
| `sha256_16mb` | 5.395 | 5.387 | -0.1% | yes |
| `zstd_decompress` | 2.960 | 2.954 | -0.2% | no |
| `diff_10k` | 1.019 | 1.017 | -0.2% | yes |
| `vec_sum_i64` | 0.286 | 0.284 | -0.7% | yes |
| `hex_decode` | 0.214 | 0.213 | -0.6% | yes |
| `vec_index_write` | 0.00148 | 0.0015 | +1.4% | yes |
| `hex_encode` | 0.095 | 0.096 | +0.1% | yes |
| `str_to_u64` | 0.607 | 0.607 | +0.0% | yes |
| `map_u64_lookup` | 0.066 | 0.067 | +1.0% | yes |
| `bytes_eq` | 0.148 | 0.150 | +1.5% | no |
| `vec_push` | 0.260 | 0.265 | +1.9% | yes |
| `str_split_lines` | 0.283 | 0.289 | +1.9% | yes |
| `bytes_push` | 0.125 | 0.131 | +4.8% | yes |
| `vec_sort_str` | 0.892 | 0.898 | +0.7% | yes |
| `vec_push_pop` | 0.622 | 0.628 | +1.0% | yes |
| `json_parse` | 1.183 | 1.199 | +1.4% | yes |
| `f64_parse_and_fmt` | 5.888 | 5.910 | +0.4% | no |
| `blake3_16mb` | 7.116 | 7.207 | +1.3% | no |
| `alloc_churn_mixed` | 14.631 | 14.726 | +0.6% | yes |
| `bytes_find_any` | 9.831 | 9.945 | +1.2% | no |
| `u64_to_str` | 11.541 | 11.665 | +1.1% | yes |
| `wire_varint_codec` | 10.858 | 11.057 | +1.8% | no |
| `map_insert_u64` | 10.189 | 10.424 | +2.3% | yes |
| `nbody` | 50.855 | 51.148 | +0.6% | no |
| `heapsort` | 50.599 | 53.829 | +6.4% | yes |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects six source offsets per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.109 | 3.357 | 5.523 | 3.514 | 49.014 | win | win | win | win |
| ledger | 2.643 | 3.161 | 3.159 | 3.037 | 70.359 | win | win | win | win |
| manifest | 2.005 | 2.399 | 2.588 | 9.380 | 46.645 | win | win | win | win |
| balance | 7.855 | 8.284 | 8.275 | 8.080 | 46.588 | win | win | inconclusive | win |
| tokens | 1.413 | 1.556 | 1.610 | 2.986 | 41.451 | inconclusive | win | win | win |
| expenses | 9.158 | 9.250 | 9.421 | 11.014 | 49.008 | inconclusive | inconclusive | win | win |
| http | 5.401 | 5.854 | 5.821 | 5.766 | 43.083 | win | win | win | win |
| http-patch | 5.578 | 6.021 | 5.994 | 6.013 | 43.355 | win | win | win | win |
| tcp | 1.929 | 2.133 | 2.046 | 1.887 | 42.663 | inconclusive | win | inconclusive | win |
| fanout | 5.588 | 6.476 | 5.385 | 3.914 | 47.849 | win | inconclusive | loss | win |

Vela vs Blood and Rust · 15 won · 0 lost · 5 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.116 | 3.398 | 5.612 | 3.562 | 48.752 | win | win | win | win |
| ledger | 2.747 | 3.180 | 3.188 | 3.079 | 70.451 | win | win | win | win |
| manifest | 2.027 | 2.580 | 2.762 | 9.655 | 47.848 | win | win | win | win |
| balance | 8.382 | 8.879 | 8.961 | 8.734 | 49.701 | win | win | win | win |
| tokens | 1.629 | 1.804 | 1.978 | 3.253 | 44.307 | inconclusive | win | win | win |
| expenses | 10.101 | 10.354 | 10.329 | 12.139 | 52.927 | inconclusive | inconclusive | win | win |
| http | 6.041 | 6.436 | 6.438 | 6.308 | 44.864 | win | win | win | win |
| http-patch | 7.173 | 7.774 | 7.649 | 7.534 | 47.928 | win | win | win | win |
| tcp | 2.526 | 2.749 | 2.828 | 2.592 | 46.829 | inconclusive | inconclusive | inconclusive | win |
| fanout | 5.739 | 6.636 | 5.466 | 4.027 | 49.403 | win | inconclusive | loss | win |

Vela vs Blood and Rust · 14 won · 0 lost · 6 inconclusive

Vela won 14 of 20 comparisons twice. The remaining 6 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `manifest`, `balance`, `http`, `http-patch`, `fanout`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `balance`, `tokens`, `http`, `http-patch`.

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 77.637 | 77.357 | 77.464 | inconclusive | inconclusive | 139.264 | 138.994 | 138.348 |
| [pool · 4 / 4](pool.json) | 94.292 | 94.327 | 94.355 | inconclusive | inconclusive | 89.680 | 88.334 | 88.548 |
| [web-repeat · 1 / 1](web-repeat.json) | 77.521 | 77.785 | 76.787 | inconclusive | inconclusive | 137.632 | 138.102 | 136.367 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 94.631 | 94.776 | 94.008 | inconclusive | inconclusive | 89.381 | 88.728 | 90.813 |

Vela won 0 of 4 comparisons twice. The remaining 4 comparisons had inconclusive or changing verdicts.


### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 1.507 | 2.571 | 292.067 | 147368 |
| web · 1 | Blood | 1.574 | 2.599 | 577.436 | 455736 |
| web · 1 | Rust | 1.964 | 3.008 | 376.550 | 1516936 |
| pool · 4 | Vela | 5.724 | 9.460 | 298.263 | 147368 |
| pool · 4 | Blood | 6.073 | 9.706 | 557.579 | 455736 |
| pool · 4 | Rust | 7.516 | 11.196 | 359.146 | 1516936 |
| web-repeat · 1 | Vela | 1.494 | 2.441 | 286.711 | 147368 |
| web-repeat · 1 | Blood | 1.570 | 2.501 | 558.961 | 455736 |
| web-repeat · 1 | Rust | 1.898 | 2.878 | 360.536 | 1516936 |
| pool-repeat · 4 | Vela | 5.798 | 9.606 | 293.495 | 147368 |
| pool-repeat · 4 | Blood | 6.137 | 9.990 | 563.276 | 455736 |
| pool-repeat · 4 | Rust | 7.609 | 11.437 | 361.128 | 1516936 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **31 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `service_dispatch`, `alloc_churn_mixed`, `nested_map_vec_mut`, `utf8_validate_16mb`, `sha256_16mb`.

- Against Blood the Vela median was lower on 33, equal on 0 and higher on 8.
- Against Rust the Vela median was lower on 34, equal on 0 and higher on 7.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **30 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `utf8_validate_16mb`, `sha256_16mb`.

- Against Blood the Vela median was lower on 33, equal on 0 and higher on 8.
- Against Rust the Vela median was lower on 32, equal on 0 and higher on 9.

Vela had the lowest median in both runs on `vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `utf8_validate_16mb`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

These five rows cost the most extra milliseconds per call relative to the faster rival in the repeat. Input sizes differ, so the list prioritizes time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `nbody` | 51.566 | Rust | 39.352 | 12.214 |
| `f64_parse_and_fmt` | 5.899 | Blood | 3.070 | 2.829 |
| `wire_varint_codec` | 10.950 | Blood | 8.154 | 2.796 |
| `blake3_16mb` | 7.310 | Blood | 4.931 | 2.378 |
| `zstd_decompress` | 2.954 | Blood | 2.445 | 0.510 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.289 | 0.347 | 0.333 | 0.278 | 0.366 | 0.354 |
| `bytes_eq` | 0.147 | 0.145 | 0.148 | 0.153 | 0.155 | 0.153 |
| `str_split_lines` | 0.288 | 0.828 | 0.844 | 0.289 | 0.920 | 0.888 |
| `u64_to_str` | 11.468 | 19.374 | 26.044 | 11.863 | 19.856 | 26.831 |
| `str_to_u64` | 0.605 | 0.952 | 2.271 | 0.609 | 0.952 | 2.275 |
| `hex_encode` | 0.096 | 0.134 | 0.136 | 0.096 | 0.134 | 0.138 |
| `hex_decode` | 0.213 | 0.285 | 0.897 | 0.213 | 0.285 | 0.902 |
| `json_parse` | 1.179 | 1.871 | 6.555 | 1.220 | 2.092 | 7.205 |
| `blake3_16mb` | 7.104 | 4.822 | 7.123 | 7.310 | 4.931 | 7.413 |
| `arena_alloc_20k` | 0.386 | 0.329 | 0.347 | 0.389 | 0.335 | 0.354 |
| `interner_100k` | 0.675 | 0.809 | 2.591 | 0.780 | 0.864 | 2.708 |
| `bitset_and` | 0.022 | 0.054 | 0.049 | 0.022 | 0.054 | 0.047 |
| `map_u64_lookup` | 0.066 | 0.352 | 0.432 | 0.068 | 0.363 | 0.448 |
| `map_str_insert` | 2.314 | 2.380 | 3.958 | 2.483 | 2.522 | 4.221 |
| `diff_10k` | 1.006 | 2.212 | 1.927 | 1.027 | 2.373 | 2.111 |
| `str_push` | 0.071 | 0.570 | 0.388 | 0.074 | 0.585 | 0.413 |
| `map_count_words` | 5.577 | 7.073 | 8.606 | 5.967 | 7.388 | 8.880 |
| `vec_sort_str` | 0.891 | 2.096 | 2.087 | 0.906 | 2.151 | 2.099 |
| `str_join` | 12.139 | 12.526 | 15.178 | 12.555 | 13.061 | 16.287 |
| `vec_sort_u64` | 0.771 | 0.707 | 1.955 | 0.797 | 0.732 | 2.022 |
| `bytes_push` | 0.126 | 1.035 | 1.325 | 0.136 | 1.554 | 1.409 |
| `map_insert_u64` | 10.096 | 15.761 | 46.619 | 10.752 | 16.681 | 49.350 |
| `vec_index_write` | 0.00148 | 1.110 | 0.991 | 0.00152 | 1.156 | 1.009 |
| `vec_push_pop` | 0.583 | 2.559 | 4.357 | 0.674 | 2.819 | 5.170 |
| `vec_push` | 0.261 | 1.446 | 3.065 | 0.268 | 1.711 | 3.405 |
| `heapsort` | 50.126 | 55.978 | 54.814 | 57.532 | 68.199 | 63.482 |
| `nbody` | 50.730 | 67.487 | 38.789 | 51.566 | 68.510 | 39.352 |
| `particles` | 21.566 | 95.955 | 51.511 | 21.557 | 95.927 | 51.568 |
| `hashmap` | 3.528 | 3.176 | 3.255 | 3.443 | 3.146 | 3.246 |
| `ast_enum_fold` | 2.697 | 2.937 | 2.870 | 2.776 | 2.940 | 2.867 |
| `closure_hof_chain` | 0.498 | 0.745 | 0.745 | 0.496 | 0.744 | 0.743 |
| `fails_propagate` | 1.354 | 1.922 | 2.346 | 1.356 | 1.945 | 2.390 |
| `service_dispatch` | 5.948 | 5.952 | 5.951 | 5.956 | 5.948 | 5.953 |
| `alloc_churn_mixed` | 14.911 | 18.179 | 21.532 | 14.541 | 17.939 | 21.074 |
| `nested_map_vec_mut` | 4.319 | 4.934 | 4.932 | 4.090 | 4.695 | 4.783 |
| `bytes_find_any` | 10.127 | 33.729 | 9.795 | 9.764 | 32.695 | 9.513 |
| `utf8_validate_16mb` | 0.857 | 0.861 | 1.203 | 0.857 | 0.863 | 1.202 |
| `f64_parse_and_fmt` | 5.922 | 3.066 | 3.789 | 5.899 | 3.070 | 3.793 |
| `wire_varint_codec` | 11.164 | 8.147 | 9.256 | 10.950 | 8.154 | 9.238 |
| `zstd_decompress` | 2.953 | 2.438 | 2.933 | 2.954 | 2.445 | 2.939 |
| `sha256_16mb` | 5.390 | 6.340 | 6.308 | 5.385 | 6.385 | 6.309 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The wire encoder has a one-byte path. The hash table places keys and values in adjacent slots and preserves its hash and probe sequence. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters still cover byte equality, floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.274 | 0.301 | 0.301 | 0.302 | 9.915 | win | win |
| u64_to_str | 11.239 | 19.358 | 106.147 | 73.462 | 206.649 | win | win |
| vec_index_write | 0.00141 | 0.993 | 0.993 | 0.993 | 6.940 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.276 | 0.306 | 0.306 | 0.307 | 9.925 | win | win |
| u64_to_str | 11.247 | 19.373 | 104.855 | 73.334 | 207.060 | win | win |
| vec_index_write | 0.00138 | 0.993 | 0.992 | 0.993 | 6.951 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.148 | 1.981 | 1.981 | 1.982 | 16.061 | win | win |
| lcg | 0.062 | 3.965 | 3.962 | 3.966 | 7.991 | win | win |
| remainder | 3.234 | 3.960 | 3.959 | 3.970 | 3.986 | win | win |
| hailstone | 1.574 | 1.991 | 1.992 | 1.995 | 6.542 | win | win |
| strings | 0.665 | 1.134 | 2.980 | 2.233 | 1.539 | win | win |
| structs | 2.973 | 3.717 | 3.714 | 3.716 | 28.315 | win | win |
| heap | 0.733 | 2.017 | 2.028 | 2.030 | 29.351 | win | win |
| modules | 0.021 | 0.748 | 0.740 | 0.741 | 16.033 | win | win |
| signed | 1.303 | 1.533 | 1.272 | 1.539 | 8.927 | win | inconclusive |
| smooth | 1.999 | 1.968 | 1.974 | 1.492 | 7.208 | inconclusive | inconclusive |
| window | 2.035 | 2.034 | 2.031 | 2.035 | 14.424 | inconclusive | inconclusive |
| counts | 0.619 | 1.153 | 1.853 | 2.283 | 2.136 | win | win |
| packets | 0.282 | 1.120 | 1.121 | 1.117 | 18.197 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.149 | 1.988 | 1.990 | win | win |
| lcg | 0.062 | 3.971 | 3.975 | win | win |
| remainder | 3.243 | 3.980 | 4.006 | win | win |
| hailstone | 1.577 | 1.996 | 2.005 | win | win |
| strings | 0.665 | 1.122 | 2.995 | win | win |
| structs | 2.988 | 3.727 | 3.724 | win | win |
| heap | 0.738 | 2.027 | 2.039 | win | win |
| modules | 0.022 | 0.752 | 0.742 | win | win |
| signed | 1.307 | 1.539 | 1.274 | win | inconclusive |
| smooth | 2.003 | 1.974 | 1.978 | inconclusive | inconclusive |
| window | 2.037 | 2.048 | 2.040 | inconclusive | inconclusive |
| counts | 0.632 | 1.155 | 1.896 | win | win |
| packets | 0.292 | 1.123 | 1.126 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Vela won 21 of 26 comparisons twice. The remaining 5 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `signed`, `counts`, `packets`.
- Repeated wins against Rust on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `counts`, `packets`.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 5.976 | 7.420 | 2.49 |
| cold | tokscale | 44.641 | 144.287 | 19.14 |
| warm | vela | 5.963 | 7.483 | 2.52 |
| warm | tokscale | 37.542 | 15.683 | 17.73 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.
