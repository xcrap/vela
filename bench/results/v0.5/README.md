# Vela 0.5 benchmarks

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**The strict performance gate failed.** Vela won 10 of 20 application comparisons twice. All 41 official Blood checksums matched in both runs. Vela had the lowest elapsed time on 23 workloads in the first run, 23 in the repeat and 23 in both.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 11 | 0 | 9 |
| Apps including HTTP and TCP | 2 | 10 | 0 | 10 |
| Notebook server | 1 | 0 | 0 | 4 |
| Notebook server | 2 | 0 | 0 | 4 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 21 | 0 | 5 |
| Vela kernels | 2 | 21 | 0 | 5 |

Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md).

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects six source offsets per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.333 | 3.447 | 5.604 | 3.570 | 49.107 | win | win | win | win |
| ledger | 2.796 | 3.256 | 3.204 | 3.087 | 70.788 | win | win | win | win |
| manifest | 2.087 | 2.258 | 2.538 | 9.079 | 44.526 | inconclusive | win | win | win |
| balance | 8.363 | 8.361 | 8.451 | 8.178 | 47.212 | inconclusive | inconclusive | inconclusive | win |
| tokens | 1.461 | 1.572 | 1.653 | 3.018 | 41.689 | inconclusive | win | win | win |
| expenses | 9.537 | 9.408 | 9.534 | 11.162 | 49.552 | inconclusive | inconclusive | win | win |
| http | 5.870 | 6.087 | 6.117 | 6.038 | 43.505 | win | win | inconclusive | win |
| http-patch | 6.087 | 6.444 | 6.337 | 6.444 | 43.629 | win | win | win | win |
| tcp | 2.086 | 2.214 | 2.098 | 1.996 | 43.230 | inconclusive | inconclusive | loss | win |
| fanout | 5.796 | 6.526 | 5.506 | 3.981 | 48.375 | win | inconclusive | loss | win |

Vela vs Blood and Rust · 11 won · 0 lost · 9 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.326 | 3.447 | 5.691 | 3.595 | 49.137 | win | win | win | win |
| ledger | 2.735 | 3.209 | 3.188 | 3.103 | 71.094 | win | win | win | win |
| manifest | 2.080 | 2.251 | 2.474 | 9.038 | 44.725 | inconclusive | win | win | win |
| balance | 8.559 | 8.539 | 8.617 | 8.354 | 47.613 | inconclusive | inconclusive | inconclusive | win |
| tokens | 1.451 | 1.624 | 1.633 | 2.999 | 41.904 | inconclusive | win | win | win |
| expenses | 9.418 | 9.390 | 9.534 | 11.125 | 49.476 | inconclusive | inconclusive | win | win |
| http | 5.872 | 6.163 | 6.090 | 6.064 | 43.411 | win | win | inconclusive | win |
| http-patch | 5.947 | 6.354 | 6.292 | 6.308 | 43.450 | win | win | win | win |
| tcp | 2.095 | 2.217 | 2.055 | 1.976 | 42.734 | inconclusive | inconclusive | loss | win |
| fanout | 5.764 | 6.498 | 5.510 | 3.964 | 48.197 | inconclusive | inconclusive | loss | win |

Vela vs Blood and Rust · 10 won · 0 lost · 10 inconclusive

Vela won 10 of 20 comparisons twice. The remaining 10 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `http`, `http-patch`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `tokens`, `http`, `http-patch`.

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 78.451 | 78.048 | 77.528 | inconclusive | inconclusive | 139.859 | 140.025 | 138.532 |
| [pool · 4 / 4](pool.json) | 103.486 | 100.114 | 101.931 | inconclusive | inconclusive | 83.074 | 85.702 | 85.141 |
| [web-repeat · 1 / 1](web-repeat.json) | 77.624 | 77.521 | 78.154 | inconclusive | inconclusive | 150.331 | 150.846 | 151.626 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 104.902 | 103.920 | 103.476 | inconclusive | inconclusive | 94.572 | 94.313 | 96.249 |

Vela won 0 of 4 comparisons twice. The remaining 4 comparisons had inconclusive or changing verdicts.


### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 1.566 | 2.643 | 288.721 | 146904 |
| web · 1 | Blood | 1.630 | 2.653 | 569.563 | 455352 |
| web · 1 | Rust | 1.987 | 2.957 | 368.433 | 1500024 |
| pool · 4 | Vela | 5.963 | 9.915 | 289.767 | 146904 |
| pool · 4 | Blood | 6.255 | 10.212 | 572.326 | 455352 |
| pool · 4 | Rust | 7.737 | 11.664 | 371.838 | 1500024 |
| web-repeat · 1 | Vela | 1.509 | 2.567 | 291.304 | 146904 |
| web-repeat · 1 | Blood | 1.613 | 2.692 | 572.988 | 455352 |
| web-repeat · 1 | Rust | 1.971 | 3.086 | 369.041 | 1500024 |
| pool-repeat · 4 | Vela | 5.946 | 9.875 | 292.157 | 146904 |
| pool-repeat · 4 | Blood | 6.251 | 10.152 | 570.651 | 455352 |
| pool-repeat · 4 | Rust | 7.774 | 11.665 | 370.035 | 1500024 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **23 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `map_u64_lookup`, `diff_10k`, `map_count_words`, `vec_sort_str`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `ast_enum_fold`, `alloc_churn_mixed`, `nested_map_vec_mut`, `sha256_16mb`.

- Against Blood the Vela median was lower on 25, equal on 0 and higher on 16.
- Against Rust the Vela median was lower on 27, equal on 0 and higher on 14.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **23 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `map_u64_lookup`, `diff_10k`, `map_count_words`, `vec_sort_str`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `ast_enum_fold`, `alloc_churn_mixed`, `nested_map_vec_mut`, `sha256_16mb`.

- Against Blood the Vela median was lower on 26, equal on 0 and higher on 15.
- Against Rust the Vela median was lower on 27, equal on 0 and higher on 14.

Vela had the lowest median in both runs on `vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `map_u64_lookup`, `diff_10k`, `map_count_words`, `vec_sort_str`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `ast_enum_fold`, `alloc_churn_mixed`, `nested_map_vec_mut`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

These five rows cost the most extra milliseconds per call relative to the faster rival in the repeat. Input sizes differ, so the list prioritizes time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `nbody` | 50.924 | Rust | 38.914 | 12.009 |
| `fails_propagate` | 5.069 | Blood | 1.926 | 3.143 |
| `f64_parse_and_fmt` | 5.902 | Blood | 3.075 | 2.826 |
| `wire_varint_codec` | 10.722 | Blood | 8.128 | 2.594 |
| `blake3_16mb` | 7.122 | Blood | 4.842 | 2.280 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.289 | 0.389 | 0.362 | 0.282 | 0.439 | 0.466 |
| `bytes_eq` | 0.148 | 0.146 | 0.148 | 0.148 | 0.146 | 0.148 |
| `str_split_lines` | 0.284 | 0.825 | 0.859 | 0.282 | 0.822 | 0.857 |
| `u64_to_str` | 11.515 | 19.391 | 26.126 | 11.566 | 19.391 | 26.089 |
| `str_to_u64` | 0.607 | 0.955 | 2.257 | 0.607 | 0.948 | 2.272 |
| `hex_encode` | 0.096 | 0.134 | 0.136 | 0.095 | 0.135 | 0.137 |
| `hex_decode` | 0.213 | 0.285 | 0.894 | 0.215 | 0.288 | 0.897 |
| `json_parse` | 1.179 | 1.866 | 6.647 | 1.187 | 1.846 | 6.623 |
| `blake3_16mb` | 7.110 | 4.837 | 7.149 | 7.122 | 4.842 | 7.147 |
| `arena_alloc_20k` | 0.425 | 0.333 | 0.349 | 0.423 | 0.333 | 0.349 |
| `interner_100k` | 0.757 | 0.804 | 2.558 | 0.757 | 0.813 | 2.593 |
| `bitset_and` | 0.054 | 0.054 | 0.047 | 0.053 | 0.054 | 0.047 |
| `map_u64_lookup` | 0.067 | 0.357 | 0.433 | 0.066 | 0.351 | 0.442 |
| `map_str_insert` | 2.504 | 2.392 | 3.977 | 2.502 | 2.390 | 3.990 |
| `diff_10k` | 1.023 | 2.210 | 1.924 | 1.015 | 2.223 | 1.913 |
| `str_push` | 0.757 | 0.571 | 0.389 | 0.751 | 0.628 | 0.388 |
| `map_count_words` | 6.045 | 7.155 | 8.456 | 6.037 | 7.142 | 8.626 |
| `vec_sort_str` | 0.888 | 2.108 | 2.108 | 0.897 | 2.119 | 2.095 |
| `str_join` | 12.933 | 12.564 | 15.825 | 12.986 | 12.656 | 15.782 |
| `vec_sort_u64` | 1.764 | 0.710 | 1.957 | 1.770 | 0.717 | 1.977 |
| `bytes_push` | 0.125 | 1.288 | 1.324 | 0.125 | 1.037 | 1.338 |
| `map_insert_u64` | 10.198 | 15.791 | 46.776 | 10.180 | 15.768 | 46.893 |
| `vec_index_write` | 0.00148 | 1.109 | 0.994 | 0.00148 | 1.109 | 0.995 |
| `vec_push_pop` | 0.626 | 2.578 | 4.256 | 0.618 | 2.553 | 4.247 |
| `vec_push` | 0.262 | 1.466 | 3.188 | 0.258 | 1.464 | 3.120 |
| `heapsort` | 50.529 | 55.591 | 54.967 | 50.668 | 55.841 | 54.967 |
| `nbody` | 50.786 | 66.756 | 38.866 | 50.924 | 66.780 | 38.914 |
| `particles` | 21.612 | 96.219 | 51.661 | 21.633 | 96.198 | 51.631 |
| `hashmap` | 3.616 | 3.118 | 3.191 | 3.529 | 3.154 | 3.279 |
| `ast_enum_fold` | 2.819 | 2.944 | 2.874 | 2.826 | 2.949 | 2.870 |
| `closure_hof_chain` | 0.788 | 0.750 | 0.744 | 0.797 | 0.744 | 0.744 |
| `fails_propagate` | 5.072 | 1.930 | 2.397 | 5.069 | 1.926 | 2.346 |
| `service_dispatch` | 6.462 | 5.968 | 5.970 | 6.442 | 5.958 | 5.954 |
| `alloc_churn_mixed` | 14.649 | 18.373 | 21.088 | 14.614 | 17.891 | 21.208 |
| `nested_map_vec_mut` | 4.258 | 4.706 | 4.838 | 4.380 | 5.014 | 4.903 |
| `bytes_find_any` | 9.819 | 32.769 | 9.514 | 9.843 | 32.820 | 9.614 |
| `utf8_validate_16mb` | 1.577 | 0.861 | 1.201 | 1.575 | 0.861 | 1.202 |
| `f64_parse_and_fmt` | 5.875 | 3.073 | 3.788 | 5.902 | 3.075 | 3.808 |
| `wire_varint_codec` | 10.993 | 8.190 | 9.243 | 10.722 | 8.128 | 9.275 |
| `zstd_decompress` | 2.967 | 2.468 | 2.953 | 2.954 | 2.447 | 2.929 |
| `sha256_16mb` | 5.390 | 6.362 | 6.318 | 5.401 | 6.371 | 6.320 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric vector sorting uses unsigned radix passes. Signed heapsort moves children up into the hole. String sorting operates on shared references and each join allocates one result. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. Recursive record returns can inline one frame. The wire encoder has a one-byte path. The hash table places keys and values in adjacent slots and preserves its hash and probe sequence. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The native adapters still cover byte equality, floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.277 | 0.321 | 0.322 | 0.327 | 10.082 | win | win |
| u64_to_str | 11.277 | 19.388 | 105.988 | 73.592 | 205.297 | win | win |
| vec_index_write | 0.00142 | 0.995 | 0.998 | 0.996 | 6.969 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.277 | 0.323 | 0.324 | 0.324 | 10.306 | win | win |
| u64_to_str | 11.285 | 19.398 | 106.750 | 73.630 | 207.385 | win | win |
| vec_index_write | 0.00141 | 0.996 | 0.995 | 0.999 | 7.007 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.149 | 1.985 | 1.990 | 1.980 | 15.850 | win | win |
| lcg | 0.062 | 3.981 | 3.972 | 3.961 | 8.550 | win | win |
| remainder | 3.243 | 3.975 | 3.977 | 3.962 | 4.014 | win | win |
| hailstone | 1.579 | 1.996 | 1.998 | 1.991 | 6.519 | win | win |
| strings | 0.665 | 1.107 | 2.960 | 2.300 | 1.553 | win | win |
| structs | 2.986 | 3.731 | 3.727 | 3.712 | 28.243 | win | win |
| heap | 0.736 | 2.029 | 2.029 | 2.025 | 29.285 | win | win |
| modules | 0.022 | 0.750 | 0.746 | 0.740 | 16.247 | win | win |
| signed | 1.307 | 1.538 | 1.276 | 1.538 | 8.911 | win | inconclusive |
| smooth | 2.009 | 1.972 | 1.977 | 1.486 | 7.219 | inconclusive | inconclusive |
| window | 2.036 | 2.039 | 2.039 | 2.032 | 14.458 | inconclusive | inconclusive |
| counts | 0.629 | 1.151 | 1.920 | 2.288 | 2.140 | win | win |
| packets | 0.282 | 1.123 | 1.123 | 1.113 | 18.172 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.149 | 1.985 | 1.985 | win | win |
| lcg | 0.062 | 3.911 | 3.924 | win | win |
| remainder | 3.235 | 3.794 | 3.793 | win | win |
| hailstone | 1.576 | 1.996 | 1.995 | win | win |
| strings | 0.669 | 1.097 | 2.872 | win | win |
| structs | 2.983 | 3.727 | 3.725 | win | win |
| heap | 0.734 | 2.022 | 2.026 | win | win |
| modules | 0.022 | 0.750 | 0.746 | win | win |
| signed | 1.306 | 1.537 | 1.278 | win | inconclusive |
| smooth | 2.005 | 1.971 | 1.979 | inconclusive | inconclusive |
| window | 2.035 | 2.034 | 2.032 | inconclusive | inconclusive |
| counts | 0.625 | 1.155 | 1.901 | win | win |
| packets | 0.278 | 1.122 | 1.123 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Vela won 21 of 26 comparisons twice. The remaining 5 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `signed`, `counts`, `packets`.
- Repeated wins against Rust on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `counts`, `packets`.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 7.197 | 8.745 | 2.52 |
| cold | tokscale | 40.109 | 146.596 | 19.11 |
| warm | vela | 6.765 | 8.332 | 2.53 |
| warm | tokscale | 40.883 | 17.589 | 17.73 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.
