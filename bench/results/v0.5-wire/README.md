# Vela 0.5 wire codec and performance results

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**The strict performance gate failed.** Vela won 13 of 20 application comparisons twice. All 41 official Blood checksums matched in both runs. Vela had the lowest elapsed time on 34 workloads in the first run, 37 in the repeat and 34 in both.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 14 | 0 | 6 |
| Apps including HTTP and TCP | 2 | 13 | 0 | 7 |
| Notebook server | 1 | 0 | 0 | 4 |
| Notebook server | 2 | 0 | 0 | 4 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 21 | 0 | 5 |
| Vela kernels | 2 | 21 | 0 | 5 |

Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md).

Vela’s median CPU time was lower than both competitors on all ten CLI and network apps in each run. Seven of the twenty app comparisons missed the repeatable 3% win criterion or the corrected sign test. The persistent notebook server is separate. All four of its comparisons were inconclusive in both runs.

## Wire codec regression

Across two runs, the mean of Vela’s two elapsed-time medians went from 10.858 ms in the [original snapshot](../v0.5/README.md) to 11.057 ms in the [last update](../v0.5-performance/README.md) (+1.8%). It is now **6.925 ms**, a 37.4% reduction from the last update. The original size is 250,000 records. Allocation, encoding and decoding are all timed.

| Wire codec | Vela ms | Blood ms | Rust ms | Vela vs faster rival |
| --- | ---: | ---: | ---: | ---: |
| Original 1 | 10.993 | 8.190 | 9.243 | +34.2% |
| Original 2 | 10.722 | 8.128 | 9.275 | +31.9% |
| Previous 1 | 11.164 | 8.147 | 9.256 | +37.0% |
| Previous 2 | 10.950 | 8.154 | 9.238 | +34.3% |
| Current 1 | 6.982 | 8.327 | 9.501 | -16.2% |
| Current 2 | 6.868 | 8.198 | 9.291 | -16.2% |

The [encoder and decoder](../../upstream/full/vela/wire.vel) use the [checked byte API](../../../docs/bytes.md#unsigned-variable-length-integers). The runtime packs and unpacks multiple seven-bit groups in a machine word. It preserves neighboring bytes on wide writes and falls back to a checked loop for long values or short tails. The [independent record comparison](../../upstream/full/test_wire.py) checks every output byte, including the interior of each payload. The [runtime tests](../../../packages/vela/tests/wire.py) cover invalid ranges, overflows, truncation and alias rejection. The sanitizer build passed 400,481 comparisons against an independent scalar implementation. Both macOS and Linux ARM64 passed a further check across all 64 unsigned bit widths, 20 starting offsets, truncated values, checked copies and an unaligned read.

## Other changes

- The compiler forwards packed floating-point values between stores and loads when it can prove they refer to the same words. N-body avoids 20 intermediate loads per step and preserves the arithmetic order.
- The arena reuses a mix shared by consecutive records. The sort checksum groups four steps while preserving all comparisons between neighbors. The byte equality adapter checks 256 bytes per block and uses `memcmp` for the tail. Hash probes use adjacent key and value slots with a zero sentinel. Service dispatch selects its policy and constants before the loop. Byte search filters candidates with two probes and verifies every match.
- Decimal conversions use real decimal text, with an integer significand and optional exponent when the formatter supports it. Text spelling can differ between libraries. The fast parser checks an interval for rounding and falls back to the standard parser when uncertain. The [port notes](../../upstream/full/README.md#float-conversion-and-independent-checks) include both formatter tests. This workload includes native library performance.

The formatter in these measurements was **fmt 12.2.1**. Both runs used the same compiler and adapter sources.

- Lower than Blood in both elapsed-time runs on 35 of 41 workloads.
- Lower than Rust in both elapsed-time runs on 36 of 41 workloads.
- Still missing a repeated lead over both rivals on `blake3_16mb`, `nbody`, `hashmap`, `ast_enum_fold`, `service_dispatch`, `utf8_validate_16mb`, `zstd_decompress`.

### Close elapsed-time results

These rows were within 3% of the faster rival in at least one run. A negative percentage favors Vela. The official workload table uses elapsed time, so small leads contribute to the count of lowest medians but do not establish strict CPU wins.

| Workload | First run | Repeat |
| --- | ---: | ---: |
| `bytes_eq` | -2.601% | -3.303% |
| `arena_alloc_20k` | -0.308% | -4.752% |
| `map_str_insert` | -2.208% | -3.063% |
| `ast_enum_fold` | +5.941% | -1.319% |
| `service_dispatch` | +0.615% | -0.073% |
| `utf8_validate_16mb` | +1.988% | +0.056% |

## What changed since the previous 0.5 run

The [previous results](../v0.5-performance/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 30 workloads previously and 34 here. Repeated application wins changed from 14 to 13 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — `arena_alloc_20k`, `bytes_eq`, `bytes_find_any`, `f64_parse_and_fmt`, `vec_sort_u64`, `wire_varint_codec`.
- Previous leads that did not repeat — `ast_enum_fold`, `utf8_validate_16mb`.
- Gained repeated application wins — none.
- Lost repeated application wins — `fanout` vs Blood.

### Previously unfinished workloads

A lead requires lower elapsed-time medians than both rivals in both sessions of the current comparison. Each difference below is relative to that run’s faster rival. Negative values favor Vela. This table includes every workload where the previous comparison lacked a repeated lead.

| Workload | First run | Repeat | Led both times |
| --- | ---: | ---: | --- |
| `bytes_eq` | -2.60% | -3.30% | yes |
| `blake3_16mb` | +46.64% | +46.96% | no |
| `arena_alloc_20k` | -0.31% | -4.75% | yes |
| `vec_sort_u64` | -15.21% | -13.59% | yes |
| `nbody` | +24.26% | +22.80% | no |
| `hashmap` | +12.71% | -8.54% | no |
| `service_dispatch` | +0.61% | -0.07% | no |
| `bytes_find_any` | -9.05% | -10.65% | yes |
| `f64_parse_and_fmt` | -9.11% | -8.49% | yes |
| `wire_varint_codec` | -16.15% | -16.23% | yes |
| `zstd_decompress` | +22.74% | +20.85% | no |

Vela gained a repeated lead on six of the eleven previously unfinished rows. Two of the previous 30 repeated leads did not carry over.

## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

| Workload | Rival | First run | Repeat |
| --- | --- | --- | --- |
| `tokens` | Blood | -8.26% · 24/30 · win | -14.28% · 23/30 · pairs |
| `expenses` | Blood | -1.49% · 23/30 · margin + pairs | -1.89% · 25/30 · margin |
| `expenses` | Rust | -2.97% · 28/30 · margin | -2.58% · 25/30 · margin |
| `tcp` | Blood | -7.12% · 22/30 · pairs | -8.28% · 22/30 · pairs |
| `tcp` | Rust | -7.06% · 21/30 · pairs | -5.92% · 21/30 · pairs |
| `fanout` | Blood | -1.08% · 20/30 · margin + pairs | -22.34% · 21/30 · pairs |
| `fanout` | Rust | -2.61% · 23/30 · margin | -19.64% · 19/30 · pairs |
| `web_notes` | Blood | +0.30% · 12/24 · margin + pairs | +0.68% · 12/24 · margin + pairs |
| `web_notes` | Rust | +0.21% · 9/24 · margin + pairs | -0.10% · 12/24 · margin + pairs |
| `web_notes_4` | Blood | +2.33% · 7/24 · margin + pairs | +4.54% · 9/24 · margin + pairs |
| `web_notes_4` | Rust | -0.13% · 13/24 · margin + pairs | +5.69% · 8/24 · margin + pairs |
| `signed` | Rust | +2.02% · 1/24 · margin + pairs | +2.72% · 0/24 · margin + pairs |
| `smooth` | Blood | +1.46% · 2/24 · margin + pairs | +1.81% · 0/24 · margin + pairs |
| `smooth` | Rust | +2.58% · 0/24 · margin + pairs | +2.70% · 0/24 · margin + pairs |
| `window` | Blood | +0.12% · 11/24 · margin + pairs | -0.02% · 18/24 · margin + pairs |
| `window` | Rust | -0.08% · 14/24 · margin + pairs | +0.09% · 10/24 · margin + pairs |

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 2.112 | 2.364 | +11.9% | 53.972 | 57.282 | 35,272 | 35,272 |
| ledger | 2.695 | 2.930 | +8.7% | 55.106 | 58.187 | 35,352 | 35,352 |
| manifest | 2.016 | 2.016 | +0.0% | 64.639 | 69.047 | 53,832 | 53,832 |
| balance | 8.118 | 8.688 | +7.0% | 56.699 | 57.996 | 36,504 | 36,504 |
| tokens | 1.521 | 1.510 | -0.7% | 72.518 | 83.987 | 70,920 | 70,968 |
| expenses | 9.629 | 9.697 | +0.7% | 102.313 | 102.644 | 90,504 | 90,504 |
| http | 5.721 | 5.931 | +3.7% | 55.442 | 57.997 | 35,688 | 35,688 |
| http-patch | 6.376 | 6.207 | -2.7% | 59.506 | 60.135 | 73,288 | 73,288 |
| tcp | 2.227 | 2.331 | +4.7% | 58.867 | 60.823 | 53,288 | 53,288 |
| fanout | 5.663 | 4.681 | -17.3% | 60.462 | 60.550 | 70,888 | 70,888 |

The JSON row scanner checks short unsigned digits with a single bounded load when the delimiter is visible. The Tokens export app parses ordinary cost fields directly from validated JSON offsets. Decimal values with exponents or longer fractions still go through the general exact conversion. Tests cover half-up rounding, large inputs and malformed data. The separate offline discovery test below uses an isolated synthetic home. Competitor implementations and timed inputs are unchanged.

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `wire_varint_codec` | 11.057 | 6.925 | -37.4% | yes |
| `f64_parse_and_fmt` | 5.910 | 2.845 | -51.9% | yes |
| `nbody` | 51.148 | 49.019 | -4.2% | no |
| `bytes_find_any` | 9.945 | 8.720 | -12.3% | yes |
| `vec_sort_u64` | 0.784 | 0.618 | -21.1% | yes |
| `arena_alloc_20k` | 0.388 | 0.327 | -15.7% | yes |
| `map_count_words` | 5.772 | 5.724 | -0.8% | yes |
| `interner_100k` | 0.727 | 0.704 | -3.3% | yes |
| `u64_to_str` | 11.665 | 11.646 | -0.2% | yes |
| `map_insert_u64` | 10.424 | 10.407 | -0.2% | yes |
| `str_join` | 12.347 | 12.339 | -0.1% | yes |
| `bytes_eq` | 0.150 | 0.146 | -2.9% | yes |
| `vec_push` | 0.265 | 0.261 | -1.6% | yes |
| `str_split_lines` | 0.289 | 0.285 | -1.4% | yes |
| `bytes_push` | 0.131 | 0.127 | -2.9% | yes |
| `map_u64_lookup` | 0.067 | 0.067 | -0.1% | yes |
| `vec_index_write` | 0.0015 | 0.0015 | -0.0% | yes |
| `bitset_and` | 0.022 | 0.022 | +2.0% | yes |
| `str_push` | 0.072 | 0.073 | +0.8% | yes |
| `hex_encode` | 0.096 | 0.097 | +1.5% | yes |
| `hex_decode` | 0.213 | 0.219 | +2.7% | yes |
| `vec_sum_i64` | 0.284 | 0.290 | +2.1% | yes |
| `closure_hof_chain` | 0.497 | 0.503 | +1.3% | yes |
| `str_to_u64` | 0.607 | 0.614 | +1.2% | yes |
| `utf8_validate_16mb` | 0.857 | 0.870 | +1.6% | no |
| `json_parse` | 1.199 | 1.213 | +1.2% | yes |
| `vec_sort_str` | 0.898 | 0.913 | +1.6% | yes |
| `fails_propagate` | 1.355 | 1.380 | +1.8% | yes |
| `map_str_insert` | 2.398 | 2.441 | +1.8% | yes |
| `sha256_16mb` | 5.387 | 5.439 | +1.0% | yes |
| `blake3_16mb` | 7.207 | 7.266 | +0.8% | no |
| `zstd_decompress` | 2.954 | 3.018 | +2.2% | no |
| `nested_map_vec_mut` | 4.204 | 4.271 | +1.6% | yes |
| `vec_push_pop` | 0.628 | 0.695 | +10.7% | yes |
| `diff_10k` | 1.017 | 1.087 | +7.0% | yes |
| `service_dispatch` | 5.952 | 6.075 | +2.1% | no |
| `hashmap` | 3.486 | 3.625 | +4.0% | no |
| `ast_enum_fold` | 2.736 | 3.016 | +10.2% | no |
| `alloc_churn_mixed` | 14.726 | 15.021 | +2.0% | yes |
| `particles` | 21.561 | 22.316 | +3.5% | yes |
| `heapsort` | 53.829 | 55.328 | +2.8% | yes |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects six source offsets per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.452 | 3.833 | 6.139 | 4.038 | 51.687 | win | win | win | win |
| ledger | 3.067 | 3.656 | 3.567 | 3.436 | 73.865 | win | win | win | win |
| manifest | 2.072 | 2.489 | 2.688 | 9.525 | 46.829 | win | win | win | win |
| balance | 8.687 | 9.161 | 9.213 | 8.879 | 50.892 | win | win | inconclusive | win |
| tokens | 1.616 | 1.762 | 1.978 | 3.256 | 44.422 | win | win | win | win |
| expenses | 9.863 | 10.011 | 10.164 | 11.877 | 51.870 | inconclusive | inconclusive | win | win |
| http | 6.084 | 6.484 | 6.545 | 6.476 | 45.639 | win | win | win | win |
| http-patch | 6.434 | 6.907 | 6.839 | 6.766 | 45.699 | win | win | win | win |
| tcp | 2.335 | 2.514 | 2.513 | 2.316 | 45.531 | inconclusive | inconclusive | inconclusive | win |
| fanout | 5.197 | 5.254 | 5.337 | 4.146 | 50.459 | inconclusive | inconclusive | inconclusive | win |

Vela vs Blood and Rust · 14 won · 0 lost · 6 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.276 | 3.564 | 5.694 | 3.719 | 49.885 | win | win | win | win |
| ledger | 2.792 | 3.324 | 3.328 | 3.171 | 71.740 | win | win | win | win |
| manifest | 1.960 | 2.480 | 2.705 | 9.409 | 46.164 | win | win | win | win |
| balance | 8.690 | 9.171 | 9.173 | 8.868 | 50.492 | win | win | inconclusive | win |
| tokens | 1.405 | 1.639 | 1.732 | 3.037 | 43.450 | inconclusive | win | win | win |
| expenses | 9.532 | 9.716 | 9.784 | 11.406 | 50.453 | inconclusive | inconclusive | win | win |
| http | 5.778 | 6.237 | 6.181 | 6.225 | 44.349 | win | win | win | win |
| http-patch | 5.979 | 6.375 | 6.335 | 6.348 | 44.461 | win | win | win | win |
| tcp | 2.328 | 2.538 | 2.474 | 2.253 | 45.170 | inconclusive | inconclusive | inconclusive | win |
| fanout | 4.165 | 5.364 | 5.184 | 3.946 | 49.156 | inconclusive | inconclusive | inconclusive | win |

Vela vs Blood and Rust · 13 won · 0 lost · 7 inconclusive

Vela won 13 of 20 comparisons twice. The remaining 7 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `manifest`, `balance`, `http`, `http-patch`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `balance`, `tokens`, `http`, `http-patch`.

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 84.226 | 83.973 | 84.049 | inconclusive | inconclusive | 148.764 | 147.011 | 150.077 |
| [pool · 4 / 4](pool.json) | 124.463 | 121.634 | 124.621 | inconclusive | inconclusive | 70.594 | 72.893 | 75.221 |
| [web-repeat · 1 / 1](web-repeat.json) | 79.607 | 79.068 | 79.688 | inconclusive | inconclusive | 141.467 | 141.152 | 141.424 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 103.476 | 98.981 | 97.909 | inconclusive | inconclusive | 86.802 | 85.910 | 85.951 |

Vela won 0 of 4 comparisons twice. The remaining 4 comparisons had inconclusive or changing verdicts.


### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 1.926 | 3.235 | 307.954 | 147592 |
| web · 1 | Blood | 2.012 | 3.277 | 597.992 | 455896 |
| web · 1 | Rust | 2.432 | 3.748 | 387.429 | 1517096 |
| pool · 4 | Vela | 7.816 | 12.442 | 312.323 | 147592 |
| pool · 4 | Blood | 7.972 | 12.649 | 619.900 | 455896 |
| pool · 4 | Rust | 9.578 | 14.377 | 398.780 | 1517096 |
| web-repeat · 1 | Vela | 1.814 | 2.995 | 300.794 | 147592 |
| web-repeat · 1 | Blood | 1.810 | 2.928 | 583.487 | 455896 |
| web-repeat · 1 | Rust | 2.189 | 3.405 | 379.252 | 1517096 |
| pool-repeat · 4 | Vela | 6.263 | 10.138 | 307.113 | 147592 |
| pool-repeat · 4 | Blood | 6.636 | 10.632 | 593.597 | 455896 |
| pool-repeat · 4 | Rust | 8.036 | 11.961 | 373.930 | 1517096 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **34 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 35, equal on 0 and higher on 6.
- Against Rust the Vela median was lower on 36, equal on 0 and higher on 5.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **37 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `service_dispatch`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 38, equal on 0 and higher on 3.
- Against Rust the Vela median was lower on 39, equal on 0 and higher on 2.

Vela had the lowest median in both runs on `vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

These five rows cost the most extra milliseconds per call relative to the faster rival in the repeat. Input sizes differ, so the list prioritizes time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `nbody` | 48.089 | Rust | 39.161 | 8.928 |
| `blake3_16mb` | 7.143 | Blood | 4.861 | 2.282 |
| `zstd_decompress` | 2.966 | Blood | 2.454 | 0.512 |
| `utf8_validate_16mb` | 0.862 | Blood | 0.861 | 0.000478 |
| `service_dispatch` | 5.972 | Rust | 5.976 | -0.00433 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.295 | 0.422 | 0.422 | 0.285 | 0.444 | 0.402 |
| `bytes_eq` | 0.149 | 0.163 | 0.153 | 0.143 | 0.150 | 0.148 |
| `str_split_lines` | 0.290 | 0.885 | 0.886 | 0.279 | 0.820 | 0.858 |
| `u64_to_str` | 11.806 | 19.945 | 26.837 | 11.486 | 19.415 | 26.096 |
| `str_to_u64` | 0.618 | 0.977 | 2.336 | 0.610 | 0.960 | 2.291 |
| `hex_encode` | 0.099 | 0.137 | 0.139 | 0.095 | 0.137 | 0.137 |
| `hex_decode` | 0.222 | 0.291 | 0.910 | 0.216 | 0.287 | 0.897 |
| `json_parse` | 1.239 | 1.988 | 7.360 | 1.188 | 1.875 | 6.776 |
| `blake3_16mb` | 7.388 | 5.038 | 7.398 | 7.143 | 4.861 | 7.164 |
| `arena_alloc_20k` | 0.337 | 0.338 | 0.357 | 0.317 | 0.332 | 0.348 |
| `interner_100k` | 0.724 | 0.837 | 2.712 | 0.684 | 0.810 | 2.578 |
| `bitset_and` | 0.023 | 0.056 | 0.051 | 0.022 | 0.054 | 0.050 |
| `map_u64_lookup` | 0.068 | 0.364 | 0.440 | 0.066 | 0.352 | 0.438 |
| `map_str_insert` | 2.550 | 2.608 | 4.292 | 2.332 | 2.405 | 4.011 |
| `diff_10k` | 1.104 | 2.316 | 2.052 | 1.071 | 2.229 | 1.935 |
| `str_push` | 0.074 | 0.635 | 0.401 | 0.072 | 0.568 | 0.388 |
| `map_count_words` | 5.813 | 7.359 | 8.784 | 5.634 | 7.061 | 8.429 |
| `vec_sort_str` | 0.927 | 2.152 | 2.112 | 0.898 | 2.104 | 2.097 |
| `str_join` | 12.492 | 13.017 | 16.228 | 12.187 | 12.688 | 15.838 |
| `vec_sort_u64` | 0.625 | 0.737 | 2.066 | 0.611 | 0.708 | 1.963 |
| `bytes_push` | 0.129 | 1.220 | 1.351 | 0.125 | 1.292 | 1.332 |
| `map_insert_u64` | 10.606 | 16.313 | 48.312 | 10.208 | 15.840 | 46.831 |
| `vec_index_write` | 0.00152 | 1.147 | 1.027 | 0.00148 | 1.112 | 0.992 |
| `vec_push_pop` | 0.755 | 2.751 | 4.577 | 0.636 | 2.596 | 4.374 |
| `vec_push` | 0.262 | 1.570 | 3.227 | 0.259 | 1.467 | 3.177 |
| `heapsort` | 60.091 | 64.204 | 62.180 | 50.566 | 56.347 | 55.741 |
| `nbody` | 49.948 | 69.498 | 40.196 | 48.089 | 67.601 | 39.161 |
| `particles` | 22.885 | 101.964 | 54.227 | 21.747 | 96.842 | 51.828 |
| `hashmap` | 4.291 | 3.807 | 4.103 | 2.959 | 3.247 | 3.236 |
| `ast_enum_fold` | 3.177 | 2.999 | 3.000 | 2.855 | 2.956 | 2.894 |
| `closure_hof_chain` | 0.510 | 0.764 | 0.772 | 0.497 | 0.744 | 0.744 |
| `fails_propagate` | 1.397 | 2.053 | 2.485 | 1.363 | 1.924 | 2.364 |
| `service_dispatch` | 6.179 | 6.161 | 6.141 | 5.972 | 5.984 | 5.976 |
| `alloc_churn_mixed` | 15.436 | 18.586 | 22.027 | 14.606 | 17.856 | 21.221 |
| `nested_map_vec_mut` | 4.409 | 5.031 | 5.118 | 4.133 | 4.723 | 4.809 |
| `bytes_find_any` | 8.872 | 33.385 | 9.755 | 8.569 | 32.788 | 9.589 |
| `utf8_validate_16mb` | 0.879 | 0.862 | 1.220 | 0.862 | 0.861 | 1.205 |
| `f64_parse_and_fmt` | 2.862 | 3.149 | 3.876 | 2.827 | 3.090 | 3.813 |
| `wire_varint_codec` | 6.982 | 8.327 | 9.501 | 6.868 | 8.198 | 9.291 |
| `zstd_decompress` | 3.070 | 2.501 | 3.018 | 2.966 | 2.454 | 2.946 |
| `sha256_16mb` | 5.477 | 6.433 | 6.399 | 5.401 | 6.377 | 6.330 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The hash table places keys and values in adjacent slots and preserves its hash and probe sequence. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters still cover byte equality, floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.284 | 0.343 | 0.353 | 0.351 | 10.441 | win | win |
| u64_to_str | 11.641 | 19.846 | 107.873 | 74.991 | 209.709 | win | win |
| vec_index_write | 0.00141 | 1.010 | 1.014 | 1.023 | 7.658 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.283 | 0.334 | 0.335 | 0.341 | 10.222 | win | win |
| u64_to_str | 11.387 | 19.518 | 106.717 | 73.830 | 208.572 | win | win |
| vec_index_write | 0.00139 | 0.998 | 1.001 | 1.003 | 7.358 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.152 | 2.035 | 2.050 | 1.997 | 17.899 | win | win |
| lcg | 0.064 | 4.074 | 4.051 | 3.990 | 8.001 | win | win |
| remainder | 3.312 | 4.072 | 4.067 | 3.991 | 4.024 | win | win |
| hailstone | 1.616 | 2.041 | 2.041 | 2.007 | 6.603 | win | win |
| strings | 0.516 | 1.150 | 3.002 | 2.273 | 1.609 | win | win |
| structs | 3.051 | 3.822 | 3.809 | 3.749 | 28.471 | win | win |
| heap | 0.752 | 2.066 | 2.062 | 2.044 | 29.556 | win | win |
| modules | 0.022 | 0.768 | 0.761 | 0.747 | 16.250 | win | win |
| signed | 1.336 | 1.577 | 1.309 | 1.552 | 9.021 | win | inconclusive |
| smooth | 2.051 | 2.021 | 1.999 | 1.503 | 7.724 | inconclusive | inconclusive |
| window | 2.084 | 2.082 | 2.086 | 2.051 | 14.292 | inconclusive | inconclusive |
| counts | 0.653 | 1.177 | 1.941 | 2.285 | 2.147 | win | win |
| packets | 0.289 | 1.150 | 1.151 | 1.122 | 18.373 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.149 | 1.992 | 1.992 | win | win |
| lcg | 0.062 | 3.988 | 3.982 | win | win |
| remainder | 3.255 | 3.989 | 3.993 | win | win |
| hailstone | 1.587 | 2.003 | 2.005 | win | win |
| strings | 0.662 | 1.118 | 2.930 | win | win |
| structs | 2.999 | 3.739 | 3.743 | win | win |
| heap | 0.739 | 2.035 | 2.033 | win | win |
| modules | 0.022 | 0.754 | 0.750 | win | win |
| signed | 1.314 | 1.542 | 1.279 | win | inconclusive |
| smooth | 2.015 | 1.979 | 1.962 | inconclusive | inconclusive |
| window | 2.044 | 2.044 | 2.042 | inconclusive | inconclusive |
| counts | 0.623 | 1.154 | 1.907 | win | win |
| packets | 0.283 | 1.127 | 1.125 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Vela won 21 of 26 comparisons twice. The remaining 5 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `signed`, `counts`, `packets`.
- Repeated wins against Rust on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `counts`, `packets`.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 6.108 | 7.611 | 2.51 |
| cold | tokscale | 43.012 | 145.248 | 19.21 |
| warm | vela | 6.785 | 8.265 | 2.50 |
| warm | tokscale | 38.567 | 17.555 | 17.73 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.
