# Checked JSON and CPU loops on Linux x86-64

[Vela c1bdf923](https://github.com/xcrap/vela/commit/c1bdf92317e318713c7d40253abc1552af452863) beat Blood, Rust and simdjson twice on the three complete files. **CITM took 35% less time than Blood in both runs.** Vela beat both CPU rivals on **10 of 13 kernels** in both runs, including Hailstone and Window. Remainder, Signed and Smooth missed the repeat requirement, so the strict gate failed.

We used the standalone Vela 0.9.0-dev compiler on a shared AMD EPYC 9V74, with Blood 0.0.24, Rust 1.101.0 and simdjson 5.4.1. Workers rotated in balanced order and ran one at a time under the [benchmark lock](../../lock.py). Hardware instruction counters were unavailable.

## Complete parsing

Each program validates UTF-8 on **every pass**. Python supplies the expected 13 totals, including decoded key and string lengths, hashes and the wrapping sum of binary64 encodings. Each command must match every total. See [validation differences](../../../packages/vela-json/VALIDATION.md) for what the readers accept outside these inputs.

Each cell gives the medians in run order. The first three rows use wall time through process exit, divided by the pass count. GSoC and Canada use 20 passes and CITM uses 30. The nine small documents use child CPU time per extra pass. The last four rows measure a shorter CITM run, the same data without whitespace between tokens, and two arrays of 1,024 numbers on or immediately beside rounding boundaries.

| Document | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018.json | ms | 4.2084 / 4.5293 | 6.0206 / 5.7771 | 8.5266 / 6.9560 | 6.4927 / 6.4199 | win | win | win |
| canada.json | ms | 1.9850 / 1.9447 | 3.1887 / 2.8340 | 7.9246 / 7.4277 | 4.5626 / 4.0565 | win | win | win |
| citm_catalog.json | ms | 0.7544 / 0.7049 | 1.1652 / 1.0845 | 2.3980 / 2.3326 | 1.4975 / 1.4533 | win | win | win |
| small-empty.json | ns | 16.4 / 15.4 | 17.8 / 17.0 | 10.2 / 9.9 | 29.5 / 27.9 | noise | loss | win |
| small-decimal.json | ns | 26.6 / 26.8 | 32.1 / 29.1 | 29.1 / 28.5 | -11.2 / 47.2 | noise | noise | noise |
| small-exponent.json | ns | 32.1 / 32.2 | 38.2 / 41.3 | 43.3 / 42.1 | 11.9 / 48.6 | noise | noise | noise |
| small-point.json | ns | 65.4 / 62.1 | 77.4 / 73.1 | 101.5 / 100.4 | 97.0 / 97.6 | noise | win | win |
| small-eight.json | ns | 137.9 / 138.4 | 161.0 / 163.8 | 209.3 / 177.8 | 182.4 / 224.4 | noise | noise | noise |
| small-message.json | ns | 190.8 / 166.9 | 282.0 / 265.2 | 559.9 / 544.0 | 332.1 / 359.7 | win | win | noise |
| small-order.json | ns | 818.3 / 745.4 | 985.6 / 931.7 | 2350.0 / 2133.9 | 1422.5 / 1277.1 | win | win | win |
| small-800.json | ns | 1348.3 / 1431.5 | 1766.8 / 1826.4 | 2486.2 / 2201.6 | 1716.7 / 1703.6 | win | win | win |
| small-3200.json | ns | 4889.2 / 5352.9 | 7136.3 / 7281.9 | 8896.3 / 9386.0 | 7823.6 / 6379.9 | win | win | win |
| CITM (12 passes) | ms | 0.7114 / 1.0023 | 1.1276 / 1.6913 | 2.0761 / 2.6353 | 1.4074 / 1.8531 | win | win | win |
| compact.json | ms | 0.4227 / 0.4732 | 0.7581 / 0.9344 | 1.2121 / 1.6752 | 1.2360 / 1.7077 | win | win | win |
| sides.json | ms | 0.1005 / 0.1224 | 0.2825 / 0.3596 | 0.4606 / 0.5512 | 0.5344 / 0.6103 | win | win | win |
| ties.json | ms | 0.1175 / 0.1350 | 0.3062 / 0.3905 | 0.4881 / 0.6782 | 0.7002 / 0.8948 | win | win | win |

Each run uses 24 rotations. The [JSON verdict](../../homepage/streams/linux_verdict.py) requires a margin of at least 3% in both runs, a two-sided paired sign test below 5% in each and a gap exceeding the median absolute deviation of paired ratios. The same requirements apply to losses. Noise includes failed spread or sign checks and nonpositive samples. Close means the gap missed 3%. Split means the two remaining verdicts differed.

## Short-document control

The primary runner chooses a pass count per reader targeting 20 ms of work. It subtracts a single-pass process from the batch. One noisy subtraction can invalidate a verdict, and some differences on this machine were negative. The [control](../v0.9-linux-json-followup/short_control.py) instead uses the same fixed number of extra passes for every reader of each document. We kept both runs of each protocol.

| Document | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| small-empty.json | ns | 16.3 / 18.6 | 19.3 / 18.1 | 9.0 / 9.3 | 33.0 / 34.9 | noise | loss | win |
| small-decimal.json | ns | 28.6 / 27.9 | 33.6 / 37.7 | 31.4 / 30.6 | 54.9 / 57.3 | win | noise | win |
| small-exponent.json | ns | 33.9 / 32.2 | 44.3 / 42.6 | 41.9 / 44.2 | 59.0 / 62.7 | noise | win | win |
| small-point.json | ns | 71.1 / 71.7 | 78.8 / 79.6 | 100.2 / 103.0 | 117.7 / 104.7 | noise | win | win |
| small-eight.json | ns | 161.4 / 151.8 | 159.6 / 178.8 | 203.4 / 204.0 | 209.0 / 208.0 | noise | win | win |
| small-message.json | ns | 202.6 / 184.1 | 292.5 / 315.5 | 596.7 / 625.8 | 399.0 / 384.0 | win | win | win |
| small-order.json | ns | 901.2 / 841.3 | 1194.2 / 1046.2 | 2119.0 / 2562.2 | 1361.4 / 1369.1 | noise | win | win |
| small-800.json | ns | 1366.6 / 1493.9 | 1746.8 / 1916.3 | 2329.7 / 2582.2 | 1729.9 / 2019.7 | win | win | win |
| small-3200.json | ns | 5837.5 / 5618.8 | 7457.0 / 7402.1 | 10149.8 / 10764.2 | 7951.8 / 7801.8 | noise | win | win |

The message and 800-byte array beat Blood and Rust in both protocols. The two-byte empty array lost to Rust in both. The checked driver still validates text and calls the token and traversal routines for each pass. The decimal and exponent cases each missed at least one rival in the control.

## What changed

- [42587439](https://github.com/xcrap/vela/commit/4258743946dea639f1bf799741b92a898c09630f) records up to 32 completed objects per traversal. After an array element's opening brace and whitespace, a prefix selects a candidate. Reuse requires equality of every byte from the first quote through the closing brace and a nesting budget at least as large as before. Each hit adds the saved counter deltas. Only spans from 32 to 512 bytes qualify. This helps repeated records and costs an extra stack page. The full frame reserves 7,568 bytes, independent of depth.
- [4cd0b3f1](https://github.com/xcrap/vela/commit/4cd0b3f1703b0377fee1e93e2a8040db4a379c36) checks empty containers, scalar literals and compact numeric roots before allocating that frame. [549c3ea0](https://github.com/xcrap/vela/commit/549c3ea0e71d4fd9b5d6ac1bc663110f00f8f0db) and [1997edaf](https://github.com/xcrap/vela/commit/1997edaf132313995b4eb8f77a1617ec6e50ac5a) forward staged literal arguments and restored return addresses while retaining independent entry points.
- [2477558b](https://github.com/xcrap/vela/commit/2477558b89e8bbd6feb7dc4975871acb977f1eaf) advances affine streams in two interleaved sequences. Masked array accesses still occur in source order. The linker checks the range and overlap with the stack spill before entering this path. One ordinary iteration publishes the final register state.
- [dbc58ef4](https://github.com/xcrap/vela/commit/dbc58ef4c6248660f4e104a4b93e33622666cf5e) groups bounded parity updates. For suitable odd multipliers and increments, the bottom seven bits determine the operations through seven halvings. A 128-entry table generated from the loop coefficients gives the affine result and iteration count. Possible equality exceptions, large states and short tails take the scalar path.
- [3a72547d](https://github.com/xcrap/vela/commit/3a72547d108352db567c6c6b552176a02d152087) keeps an eligible terminal counter in an integer register through a floating-point loop. It leaves the dependency between successive values and the original rounding order intact. [c1bdf923](https://github.com/xcrap/vela/commit/c1bdf92317e318713c7d40253abc1552af452863) uses subtraction flags for rounding and proves when a masked divisor plus a positive offset cannot be zero.

## Kernel CPU times

The kernel harness uses 24 rotations of thread CPU time per run and its own family-wise significance threshold. Medians are milliseconds per call. All 819 edge cases and every measured result matched the independent reference in each run.

| Kernel | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| fib | 0.743 / 0.855 | 2.827 / 2.995 | 2.944 / 2.984 | win | win |
| lcg | 0.242 / 0.262 | 0.661 / 0.749 | 0.675 / 0.751 | win | win |
| remainder | 5.184 / 5.888 | 5.972 / 6.311 | 6.116 / 6.819 | win / inconclusive | win / inconclusive |
| hailstone | 0.913 / 0.951 | 2.182 / 2.291 | 2.086 / 2.328 | win | win |
| strings | 0.806 / 0.865 | 2.306 / 2.405 | 3.580 / 3.487 | win | win |
| structs | 4.364 / 4.320 | 5.928 / 5.624 | 5.504 / 5.846 | win | win |
| heap | 1.257 / 1.266 | 2.754 / 3.032 | 2.833 / 3.280 | win | win |
| modules | 0.067 / 0.070 | 0.599 / 0.652 | 0.639 / 0.633 | win | win |
| signed | 1.992 / 2.171 | 2.366 / 2.349 | 2.367 / 2.671 | inconclusive | inconclusive |
| smooth | 3.329 / 3.317 | 3.236 / 3.044 | 3.240 / 3.384 | inconclusive | inconclusive |
| window | 1.993 / 2.011 | 2.827 / 3.038 | 2.817 / 2.893 | win | win |
| counts | 2.103 / 2.513 | 4.071 / 4.513 | 3.681 / 3.503 | win | win |
| packets | 0.829 / 0.909 | 1.621 / 1.686 | 1.663 / 1.738 | win | win |

Signed had lower medians than both rivals but failed significance checks. Smooth's floating-point chain still depends on the rounded result of the last iteration. Blood had the lower median in both runs. Remainder still executes a hardware division. The second run did not separate the three programs reliably.

## Validation

Three generations reproduced identically. The standalone verification passed 844 tests and skipped four ARM64 execution checks. The HTTP/3 trailer and endurance suites required unavailable `aioquic` and `pylsqpack`. All 37 reference tests passed. A separate JSON and adjacent sweep passed 503 tests and skipped 62, with overlap between the sweeps. We also ran the 13 media tests and verified all six WebAssembly outputs.

The JSON cases include cuts at every byte of a repeated record pair, prefix collisions in every slot, a shallower and a deeper reuse, malformed input, forced SSE2 and deliberately incorrect output writes. Native and plain Vela answers are checked against Python. Loop tests cover wrapped arithmetic, overlapping slots, nested branches, alternate entries and every low-bit selector. A regression test caught a conditional negation that would otherwise have become unconditional when forwarding a sign flag.

## Raw runs and replay

| Measurements | First | Second |
| --- | --- | --- |
| Checked parsing | [raw](first-checked.json) | [raw](second-checked.json) |
| Profiles | [raw](first-profile.json) | [raw](second-profile.json) |
| Equal pass counts | [raw](first-fixed.json) | [raw](second-fixed.json) |
| Kernels | [raw](first-cpu.json) | [raw](second-cpu.json) |

The [exploratory reports](pilots/) include the unmodified PR head `5e4e9fee`, four 12-turn JSON trials and three CPU pilots. The JSON trials exercised argument forwarding, an initial object cache, the revised cache with a return shortcut and finally the short-root path. The CPU pilots cover rolling updates, parity and induction changes, then signed rounding and divisors. Their revision fields name the checked-out commits while edits were in progress. Only clean runs on `c1bdf923` contribute to the tables.

The [standalone CI run](https://github.com/xcrap/vela/actions/runs/53307304990) passed all six jobs on the measured code. It covers Linux x86-64, Linux ARM64 and Apple Silicon. The full Apple Silicon JSON differential suite is separate and was unavailable on this Linux host.

## All nine Linux suites

We repeated all nine native suites. Vela cleared both rivals in both runs for **16 of 27** strict CPU workloads. The gate requires every row. The three counts per rival show repeated wins, inconclusive outcomes and repeated losses. The elapsed row uses repeated lower medians, mixed or tied medians and repeated higher medians. The last column requires a lead over both rivals on the same row in both runs.

| Suite | Run 1 | Run 2 | vs Blood | vs Rust | Both |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kernels | [first](first-cpu.json) | [second](second-cpu.json) | 10 / 3 / 0 | 10 / 3 / 0 | 10/13 |
| Upstream CPU | [first](first-upstream.json) | [second](second-upstream.json) | 1 / 2 / 0 | 2 / 1 / 0 | 1/3 |
| Applications | [first](first-apps.json) | [second](second-apps.json) | 3 / 3 / 0 | 3 / 3 / 0 | 3/6 |
| Large Tokens | [first](first-tokens-large.json) | [second](second-tokens-large.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| TCP | [first](first-tcp.json) | [second](second-tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| TCP fanout | [first](first-fanout.json) | [second](second-fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| HTTP GET | [first](first-http.json) | [second](second-http.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| HTTP PATCH | [first](first-structured.json) | [second](second-structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| Upstream elapsed | [first](first-full.json) | [second](second-full.json) | 22 / 9 / 10 | 31 / 5 / 5 | 21/41 |

### Other CPU workloads

Medians are milliseconds in run order. Large Tokens beat Rust twice. Its median against Blood changed direction. The HTTP tests use the same Vela client transport with different response counters. The separate macOS server suite is outside this Linux snapshot.

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| vec_sum_i64 | 2.4324 / 2.1888 | 2.5276 / 2.2181 | 2.4794 / 2.2389 | inconclusive | inconclusive |
| u64_to_str | 59.2383 / 54.6141 | 65.6335 / 55.3900 | 136.6951 / 133.9772 | inconclusive | win |
| vec_index_write | 0.0061 / 0.0102 | 3.3734 / 3.1112 | 1.6104 / 1.4322 | win | win |
| textstat | 3.3867 / 3.8873 | 10.3240 / 10.2161 | 8.0496 / 8.0235 | win | win |
| ledger | 14.4015 / 7.4337 | 12.7655 / 8.1037 | 12.7872 / 7.8361 | inconclusive | inconclusive |
| manifest | 1.4853 / 1.6256 | 3.7577 / 3.7775 | 3.7147 / 3.4385 | win | win |
| balance | 40.6796 / 21.8082 | 47.1828 / 24.8433 | 41.1635 / 26.3945 | inconclusive | inconclusive |
| tokens | 0.6000 / 0.6336 | 1.5953 / 1.3410 | 1.7966 / 1.5727 | win | win |
| expenses | 27.3414 / 20.1525 | 26.1038 / 20.2375 | 29.3716 / 20.8075 | inconclusive | inconclusive |
| tokens-large | 18.5090 / 18.0460 | 18.1455 / 22.5350 | 22.3545 / 29.1080 | inconclusive | win |
| tcp | 1.2935 / 1.3790 | 3.5570 / 3.7760 | 3.6520 / 3.5460 | win | win |
| fanout | 11.8335 / 14.7325 | 17.9365 / 19.0720 | 17.9200 / 18.7705 | win | win |
| http | 12.3285 / 10.9025 | 18.2590 / 14.9110 | 16.8245 / 13.1845 | win / inconclusive | win |
| http-patch | 22.7170 / 19.6170 | 27.3360 / 20.2730 | 24.5735 / 20.6210 | inconclusive | inconclusive |

### Elapsed time across 41 workloads

All checksums matched across all three programs. Vela had lower medians than both rivals in both runs on 21 rows. It trailed both twice for string joining, enum folding, failure propagation, variable-length integer coding and Zstandard decompression. These elapsed medians in milliseconds exclude setup and startup and do not establish strict CPU wins. See the [port notes](../v0.9-linux-documents/README.md#how-to-read-the-other-comparisons) for the differences in the edit and compression workloads.

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| vec_sum_i64 | 2.1402 / 1.7196 | 2.9463 / 3.1011 | 2.4150 / 2.8229 | lead | lead |
| bytes_eq | 0.4965 / 0.7518 | 0.6502 / 1.2541 | 0.8038 / 0.9360 | lead | lead |
| str_split_lines | 0.8234 / 1.2185 | 1.2171 / 1.6475 | 1.4181 / 1.2659 | lead | lead |
| u64_to_str | 55.1179 / 65.6879 | 57.3705 / 71.3103 | 63.5864 / 69.0745 | lead | lead |
| str_to_u64 | 2.3077 / 1.8300 | 2.8418 / 2.6030 | 5.0051 / 5.2698 | lead | lead |
| hex_encode | 0.1305 / 0.5432 | 0.1517 / 0.2047 | 0.3151 / 0.4923 | lead / behind | lead / behind |
| hex_decode | 0.1584 / 0.4227 | 0.3224 / 0.5614 | 0.5350 / 0.8000 | lead | lead |
| json_parse | 3.3673 / 3.4925 | 5.2520 / 7.0562 | 41.0042 / 38.4355 | lead | lead |
| blake3_16mb | 4.7902 / 4.3197 | 8.2132 / 7.7555 | 4.9342 / 4.8020 | lead | lead |
| arena_alloc_20k | 0.4433 / 0.4127 | 0.4850 / 0.4497 | 0.5416 / 0.5623 | lead | lead |
| interner_100k | 0.9979 / 1.1525 | 2.5872 / 3.5847 | 14.0183 / 15.4902 | lead | lead |
| bitset_and | 0.0471 / 0.0935 | 0.0741 / 0.0904 | 0.0750 / 0.0996 | lead / behind | lead |
| map_u64_lookup | 0.8417 / 1.1374 | 0.9598 / 1.8198 | 1.3031 / 4.0890 | lead | lead |
| map_str_insert | 8.5207 / 10.6900 | 6.4578 / 9.3763 | 18.5761 / 33.2098 | behind | lead |
| diff_10k | 3.1502 / 4.1936 | 8.3958 / 8.5829 | 9.3753 / 10.5803 | lead | lead |
| str_push | 0.1416 / 0.1840 | 0.9918 / 1.1827 | 0.6342 / 0.8152 | lead | lead |
| map_count_words | 20.1063 / 18.7687 | 25.3301 / 18.0654 | 27.9714 / 19.2817 | lead / behind | lead |
| vec_sort_str | 6.1716 / 3.0199 | 5.2929 / 3.8860 | 7.8807 / 5.2676 | behind / lead | lead |
| str_join | 35.3987 / 34.3690 | 30.6752 / 25.8887 | 26.0059 / 23.2214 | behind | behind |
| vec_sort_u64 | 2.6494 / 2.5604 | 1.4727 / 1.5758 | 3.4573 / 4.5473 | behind | lead |
| bytes_push | 1.1047 / 0.9936 | 3.2392 / 2.2565 | 5.1387 / 4.1521 | lead | lead |
| map_insert_u64 | 48.9776 / 50.7791 | 48.5110 / 53.7294 | 149.3527 / 159.6745 | behind / lead | lead |
| vec_index_write | 0.1921 / 0.0133 | 2.0792 / 2.5167 | 1.7198 / 1.9077 | lead | lead |
| vec_push_pop | 4.3120 / 8.1739 | 5.3955 / 7.4375 | 21.3832 / 23.6993 | lead / behind | lead |
| vec_push | 2.0464 / 3.2273 | 3.3510 / 3.3154 | 15.3083 / 17.9155 | lead | lead |
| heapsort | 275.0725 / 284.0932 | 237.9385 / 266.7125 | 311.4547 / 412.3599 | behind | lead |
| nbody | 92.4770 / 76.3271 | 123.3241 / 114.3650 | 168.4727 / 172.4623 | lead | lead |
| particles | 114.5914 / 102.4240 | 132.8162 / 136.8152 | 675.5049 / 579.0569 | lead | lead |
| hashmap | 33.9345 / 38.9471 | 44.9331 / 35.8347 | 47.9127 / 35.8671 | lead / behind | lead / behind |
| ast_enum_fold | 22.5911 / 13.8885 | 7.6044 / 7.6740 | 10.2126 / 5.2372 | behind | behind |
| closure_hof_chain | 0.9895 / 0.9420 | 1.4875 / 1.8732 | 1.8608 / 2.0770 | lead | lead |
| fails_propagate | 24.2220 / 14.0750 | 9.2009 / 5.5526 | 11.5479 / 5.9517 | behind | behind |
| service_dispatch | 12.8522 / 9.9869 | 13.5685 / 9.5577 | 12.6240 / 10.1612 | lead / behind | behind / lead |
| alloc_churn_mixed | 31.2828 / 25.6118 | 43.4489 / 35.8983 | 39.6064 / 32.6591 | lead | lead |
| nested_map_vec_mut | 17.6477 / 11.5021 | 17.8159 / 13.4287 | 17.1524 / 14.4950 | lead | behind / lead |
| bytes_find_any | 18.5732 / 13.2318 | 17.4526 / 15.6408 | 22.0587 / 16.9302 | behind / lead | lead |
| utf8_validate_16mb | 1.1129 / 0.8227 | 1.3025 / 1.0989 | 1.2816 / 1.3191 | lead | lead |
| f64_parse_and_fmt | 11.9633 / 6.8963 | 7.7578 / 5.5279 | 12.5931 / 8.4493 | behind | lead |
| wire_varint_codec | 22.4105 / 25.9917 | 14.9448 / 17.0428 | 17.0269 / 18.1305 | behind | behind |
| zstd_decompress | 13.5581 / 7.5903 | 7.0138 / 5.4868 | 8.4555 / 7.1189 | behind | behind |
| sha256_16mb | 13.4273 / 15.8499 | 12.6689 / 15.2893 | 13.1406 / 16.5508 | behind | behind / lead |

### One logical CPU

The [additional repeat](repeat.json) uses the binaries from the first elapsed run. All three SHA-256 values matched. Each process reports a median over five passes. The table shows medians in milliseconds across all six program orders twice, with every process pinned to one logical CPU.

| Workload | Vela | Blood | Rust |
| --- | ---: | ---: | ---: |
| interner_100k | 0.9722 | 2.8415 | 17.8686 |
| map_str_insert | 7.8279 | 6.1571 | 17.5142 |
| map_count_words | 12.6164 | 16.0054 | 16.2695 |
| map_insert_u64 | 43.5295 | 49.9524 | 156.1887 |
| nested_map_vec_mut | 11.7287 | 11.4566 | 15.0954 |
| hashmap | 33.9668 | 29.5125 | 30.3807 |
| vec_sort_str | 1.6925 | 2.7694 | 3.8408 |
| vec_sort_u64 | 2.3959 | 1.5172 | 3.5674 |
| wire_varint_codec | 18.1468 | 16.9551 | 18.8520 |
| diff_10k | 3.2488 | 6.8169 | 8.4836 |
| ast_enum_fold | 17.5955 | 8.8406 | 6.0865 |
| fails_propagate | 14.1528 | 6.6172 | 6.1208 |
| alloc_churn_mixed | 24.2331 | 39.5080 | 30.4120 |
| arena_alloc_20k | 0.6262 | 0.5712 | 0.6518 |
| nbody | 69.2300 | 106.2403 | 146.5861 |
| hex_encode | 0.2224 | 0.1559 | 0.4152 |
| hex_decode | 0.2212 | 0.3191 | 0.5285 |
| str_push | 0.1694 | 1.0618 | 0.7841 |
| str_join | 26.7858 | 26.9231 | 23.8697 |
| bytes_push | 0.8251 | 2.5626 | 4.5656 |
| vec_push | 3.9213 | 5.7330 | 21.3873 |
| vec_push_pop | 6.5360 | 7.0911 | 24.6925 |
| json_parse | 2.6308 | 6.8248 | 34.5581 |
| zstd_decompress | 7.5979 | 5.5671 | 7.3019 |
| f64_parse_and_fmt | 8.4655 | 6.9586 | 9.1607 |

## Public workloads

The [public report](public/README.md) includes the command-line tools, stream sets, compression, decimals, images, WebAssembly sizes and JSON writing measurements. This separate 24-turn check of the public driver uses the ordinary Vela load-time UTF-8 check. The checked results at the top use fresh validation on every pass for all four readers.

| Document | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018.json | ms | 4.4788 / 5.3326 | 6.7783 / 6.4233 | 8.8023 / 7.9616 | 7.6659 / 7.6369 | win | win | win |
| canada.json | ms | 2.7360 / 2.2226 | 3.7797 / 3.4258 | 9.2941 / 8.5026 | 5.2994 / 4.7257 | win | win | win |
| citm_catalog.json | ms | 0.8350 / 0.7693 | 1.2660 / 1.3291 | 2.6942 / 2.5044 | 1.7378 / 1.7189 | win | win | win |

[First public run](first-public.json) · [Second public run](second-public.json)

## Replay the comparisons

From the repository root, run the commands below. The [Linux harness guide](../../homepage/streams/README.md#checked-linux-comparisons) describes the checked inputs. The public stream runner acquires [the shared lock](../../lock.py) internally on this revision.

```sh
r=bench/results/v0.9-linux-json-loops
for group in checked profile fixed public
do
    python3 -B bench/homepage/streams/linux_verdict.py "$r/first-$group.json" "$r/second-$group.json"
done
for suite in cpu upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$r/first-$suite.json" "$r/second-$suite.json"
done
python3 -B "$r/check.py"
python3 -B bench/homepage/media/run.py replay --json "$r/public/media/results.json"
```
