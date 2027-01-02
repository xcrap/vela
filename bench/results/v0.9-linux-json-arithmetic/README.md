# Signed arithmetic, exact scaling and short JSON on Linux x86-64

**Signed and Remainder beat both rivals twice.** Vela used about 53% less CPU time than Blood on Remainder. Smooth cleared Rust twice and remained inconclusive against Blood. In complete parsing, GSoC, Canada and CITM beat all three readers twice. The short-document results were mixed.

We tested [`9a503249`](https://github.com/xcrap/vela/commit/9a5032496389c36d2e83164dafec367dd0b77fbc) with standalone Vela 0.9.0-dev, Blood 0.0.24, Rust 1.101.0 and simdjson 5.4.1 on a shared AMD EPYC 9V74. All timing runs used the [same lock](../../lock.py). Readers rotated in balanced order. Hardware instruction counters were unavailable.

## Kernel CPU times

The kernel harness checks 819 edge cases and every measured result against the independent C implementation. Each cell gives two medians in milliseconds per call. Each run uses 24 rotations. A strict win requires at least 3% less thread CPU time and the [kernel significance test](../../run.py) in both runs.

| Kernel | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| fib | 0.760 / 0.823 | 3.001 / 2.976 | 3.060 / 2.973 | win | win |
| lcg | 0.264 / 0.275 | 0.767 / 0.816 | 0.774 / 0.772 | win | win |
| remainder | 3.010 / 3.008 | 6.419 / 6.486 | 6.615 / 6.547 | win | win |
| hailstone | 0.937 / 1.004 | 2.302 / 2.340 | 2.317 / 2.247 | win | win |
| strings | 0.788 / 0.816 | 2.461 / 2.561 | 3.635 / 3.741 | win | win |
| structs | 4.131 / 4.621 | 5.849 / 5.669 | 5.592 / 5.661 | win | win |
| heap | 1.234 / 1.258 | 2.928 / 2.915 | 3.043 / 3.206 | win | win |
| modules | 0.070 / 0.071 | 0.620 / 0.625 | 0.652 / 0.603 | win | win |
| signed | 1.948 / 1.789 | 2.386 / 2.429 | 2.503 / 2.330 | win | win |
| smooth | 2.852 / 2.777 | 3.265 / 3.271 | 3.452 / 3.249 | inconclusive | win |
| window | 2.139 / 1.989 | 2.971 / 2.888 | 2.955 / 3.037 | win | win |
| counts | 2.477 / 2.591 | 4.150 / 4.472 | 4.126 / 3.928 | win | win |
| packets | 0.897 / 0.877 | 1.654 / 1.666 | 1.647 / 1.704 | win / inconclusive | win / inconclusive |

The strict gate failed. **11 of 13 kernels** cleared both rivals twice. Smooth took 13% and 15% less median time than Blood, but Vela ran faster in only 17 and 16 of the 24 paired samples. Each update still waits for the preceding rounded value. Packets cleared both comparisons once. In the second run it led each rival in 17 pairs, short of the significance threshold despite a large median gap.

## What changed

- [`396fffab`](https://github.com/xcrap/vela/commit/396fffabf82edd530c84ea28602d17eaf9a73f27) moves division off the chain of remainders for a multiply-add reduced by a masked counter plus a positive constant. The first step handles an unrestricted seed with ordinary wrapping arithmetic and division. Between that step and the final scalar iteration, a guard proves the numerator times the divisor fits in 64 bits. The compiler can then form a rounded-up reciprocal independently of the preceding remainder and distribute it across the multiply-add. A short, inverted or unproven range uses the ordinary loop.
- [`91ddd524`](https://github.com/xcrap/vela/commit/91ddd524f0c1eaf85897a921a56be63cd5beff6d) computes both candidates for signed rounding in parallel. The sign of the wrapped subtraction selects the result, including on signed overflow. Eligible counters stay in registers. Staging copies can disappear only when the compiler proves the old value is dead. The exit path restores the observable registers and comparison flags.
- [`7321a15e`](https://github.com/xcrap/vela/commit/7321a15e38aa17e51e38422e6fff15ea8c5853fb) forwards arguments and checks whole ASCII buffers up to 16 bytes inline. Short loads stop at the last byte and use the known length header for the leading bytes. The UTF-8 implementation handles non-ASCII input, partial ranges and tagged views. An independent jump into the middle of the sequence retains the original entry point.
- [`b873f4d8`](https://github.com/xcrap/vela/commit/b873f4d8e4cad541bf29a36a40c7e7ea2ed9102a) uses a fused multiply-add only when scaling by a positive power of two below one leaves a normal, exact product. Hardware and OS support are checked. The original SSE2 operations handle unsupported CPUs, exceptional values, possible underflow and observable intermediate products. The final addition rounds once either way.

## Complete parsing

Every reader validates UTF-8 on **every pass**. Python supplies the expected 13 totals, including decoded lengths, hashes and the wrapping sum of binary64 encodings. Each command must match every total. See [validation differences](../../../packages/vela-json/VALIDATION.md) for what the readers accept outside these inputs.

The first three rows use elapsed time through process exit divided by the pass count. GSoC and Canada use 20 passes and CITM uses 30. The nine small documents use child CPU time per extra pass. The last four rows measure a shorter CITM run, the same data without whitespace between tokens, and two arrays of 1,024 numbers on or immediately beside rounding boundaries.

| Document | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018.json | ms | 3.9802 / 5.7446 | 5.6887 / 6.8691 | 7.1160 / 8.7699 | 6.3393 / 8.0670 | win | win | win |
| canada.json | ms | 2.1285 / 2.5357 | 2.7053 / 3.2796 | 7.1614 / 9.0581 | 3.9449 / 5.1752 | win | win | win |
| citm_catalog.json | ms | 0.7568 / 0.9263 | 1.2920 / 1.5334 | 2.3585 / 3.0489 | 1.4227 / 1.8933 | win | win | win |
| small-empty.json | ns | 13.9 / 7.5 | 18.6 / 22.1 | 9.1 / 12.1 | 32.8 / -278.7 | noise | noise | noise |
| small-decimal.json | ns | 23.6 / 31.5 | 32.2 / 44.9 | 26.1 / 34.0 | 44.6 / 58.0 | win | noise | win |
| small-exponent.json | ns | 28.1 / 34.8 | 38.2 / 49.5 | 37.6 / 43.4 | 48.3 / -111.5 | win | win | noise |
| small-point.json | ns | 68.5 / 80.5 | 71.1 / 71.7 | 90.2 / 109.9 | 97.4 / 92.0 | noise | noise | noise |
| small-eight.json | ns | 126.8 / 198.1 | 149.0 / 211.9 | 164.7 / 263.4 | 124.5 / 188.2 | noise | win | noise |
| small-message.json | ns | 176.3 / 251.5 | 255.7 / 331.8 | 552.5 / 660.9 | 332.1 / 616.8 | noise | noise | win |
| small-order.json | ns | 759.0 / 1000.7 | 887.2 / 1318.1 | 2088.1 / 2913.8 | 1136.6 / 1851.0 | noise | win | win |
| small-800.json | ns | 1480.6 / 1688.9 | 1814.5 / 2358.6 | 1899.4 / 2979.8 | 1426.0 / 2083.6 | noise | noise | noise |
| small-3200.json | ns | 5864.4 / 7478.3 | 6848.0 / 8098.1 | 8467.5 / 9967.9 | 7133.3 / 8232.2 | noise | win | noise |
| CITM (12 passes) | ms | 0.7878 / 0.9137 | 1.2537 / 1.6099 | 2.3676 / 2.9363 | 1.6129 / 2.0137 | win | win | win |
| compact.json | ms | 0.4659 / 0.4558 | 0.8188 / 0.9713 | 1.3008 / 1.4713 | 1.3605 / 1.9654 | win | win | win |
| sides.json | ms | 0.1117 / 0.1271 | 0.3499 / 0.3399 | 0.5436 / 0.5444 | 0.6587 / 0.6404 | win | win | win |
| ties.json | ms | 0.1266 / 0.1517 | 0.3288 / 0.4317 | 0.5346 / 0.6651 | 0.7525 / 0.9680 | win | win | win |

The [JSON verdict](../../homepage/streams/linux_verdict.py) requires a margin of at least 3% in both 24-turn runs, a two-sided paired sign test below 5% in each and a gap exceeding the median absolute deviation of paired ratios. The same requirements apply to losses. Noise includes failed spread or sign checks and nonpositive samples. Close means the gap missed 3%. Split means the two remaining verdicts differed.

## Short-document control

The primary runner chooses a pass count per reader targeting 20 ms of work. It subtracts a single-pass process from the batch. Process startup variation can make a measured difference negative. The [control](../v0.9-linux-json-followup/short_control.py) uses the same fixed number of extra passes for every reader of each document.

| Document | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| small-empty.json | ns | 16.3 / 14.7 | 18.6 / 19.4 | 9.8 / 9.4 | 32.8 / 28.8 | noise | loss | win |
| small-decimal.json | ns | 27.4 / 25.0 | 34.8 / 35.1 | 30.7 / 35.5 | 60.9 / 55.4 | noise | noise | win |
| small-exponent.json | ns | 33.6 / 35.4 | 46.0 / 42.4 | 48.5 / 43.5 | 64.0 / 61.6 | noise | win | win |
| small-point.json | ns | 78.3 / 76.5 | 95.5 / 87.1 | 125.7 / 110.3 | 112.1 / 106.8 | noise | win | win |
| small-eight.json | ns | 165.5 / 151.1 | 176.9 / 160.7 | 218.2 / 204.9 | 220.4 / 228.0 | noise | win | win |
| small-message.json | ns | 196.8 / 193.2 | 305.7 / 289.8 | 691.8 / 688.8 | 398.3 / 358.6 | win | win | win |
| small-order.json | ns | 921.9 / 821.1 | 1108.4 / 1059.6 | 2276.8 / 2241.5 | 1537.6 / 1299.1 | noise | win | win |
| small-800.json | ns | 1704.1 / 1913.3 | 1877.3 / 1892.7 | 2548.2 / 2636.1 | 2064.3 / 1900.7 | noise | win | noise |
| small-3200.json | ns | 7130.5 / 6967.6 | 7986.5 / 7861.2 | 8842.4 / 10098.0 | 7412.4 / 7421.8 | noise | win | noise |

The exponent document cleared both Blood and Rust in the calibrated runs. With equal counts the message did so, and the empty array lost to Rust. No short document cleared both rivals under both protocols. For the empty array, the equal-count medians were 16.3 and 14.7 ns against Rust’s 9.8 and 9.4 ns. The calibrated empty-array samples included negative differences. Those are measurement noise and cannot support a speed claim. The short ASCII check still leaves call setup, root parsing and publishing the counters on every pass.

## Validation

Three compiler generations reproduced identically. Standalone verification passed 856 tests and skipped four ARM64 execution checks. The HTTP/3 trailer and endurance suites required unavailable `aioquic` and `pylsqpack`. All 37 reference tests passed. The JSON and adjacent sweep counted 533 passes and 62 skips, with overlap across suites. The Darwin-only `span_check.py` probe also stopped before execution because it needs the Apple ARM64 toolchain. The full Apple Silicon JSON differential sweep remains unverified.

All six jobs in [Standalone Vela](https://github.com/xcrap/vela/actions/runs/53325375056) passed on the compiler commit `21cc8ddb`, including Linux x86-64, Linux ARM64 and Apple Silicon. The workflow does not run the full Mac JSON sweep or the later fixture change.

Before timing, the row tests failed while loading a single document over 80 MB and the complete set of cuts. Both exceed the Linux 16 MiB whole-file limit. [`9a503249`](https://github.com/xcrap/vela/commit/9a5032496389c36d2e83164dafec367dd0b77fbc) reads the fixtures with `fs.readAt`, checks the byte count and validates the text. All eight row tests passed with the full inputs and unchanged expected answers. This test-only commit follows the compiler build at [`21cc8ddb`](https://github.com/xcrap/vela/commit/21cc8ddb97e2759ecb8a40e2f2ab02137e32178e).

Tests include malformed text, non-ASCII bytes, every truncated prefix, owned and borrowed views, alternate entries, aliases, wrapping seeds, exponent boundaries and disabled CPU features. Planted errors include corrupting the multiply-add and returning false on a valid ASCII input.

## Raw runs

| Measurements | First | Second |
| --- | --- | --- |
| Checked parsing | [raw](first-checked.json) | [raw](second-checked.json) |
| Profiles | [raw](first-profile.json) | [raw](second-profile.json) |
| Equal pass counts | [raw](first-fixed.json) | [raw](second-fixed.json) |
| Kernels | [raw](first-cpu.json) | [raw](second-cpu.json) |

The [pilots](pilots/) include the combined baseline at [`839d8660`](https://github.com/xcrap/vela/commit/839d8660393a5474c120476f4d61e16ff61f22e3), four 12-turn JSON trials, six kernel trials and a separate Smooth diagnostic. That diagnostic used the same compiler listing and C driver restricted to Smooth, rotating all three languages for each of three candidate linkers in forward and reverse order. The recorded linker hashes identify the builds. The simpler inline fallback stayed because neither an out-of-line fallback nor a shared literal showed a clear advantage. Only the two full confirmation runs determine the verdicts.

## All nine Linux suites

Vela beat both rivals twice on **16 of 27 strict CPU workloads**. Outside the kernels, vector index writes, Textstat, Manifest, Tokens and TCP cleared both. Large Tokens remained inconclusive. The two comparison columns count wins, inconclusive outcomes and losses in that order. For the final elapsed row they count leads, ties or mixed outcomes, and trails. A verdict that changed between runs contributes to the middle count. The last column requires a lead over both rivals in both runs.

| Suite | Run 1 | Run 2 | vs Blood | vs Rust | Both |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kernels | [first](first-cpu.json) | [second](second-cpu.json) | 11 / 2 / 0 | 12 / 1 / 0 | 11/13 |
| Upstream CPU | [first](first-upstream.json) | [second](second-upstream.json) | 1 / 2 / 0 | 2 / 1 / 0 | 1/3 |
| Applications | [first](first-apps.json) | [second](second-apps.json) | 3 / 3 / 0 | 3 / 3 / 0 | 3/6 |
| Large Tokens | [first](first-tokens-large.json) | [second](second-tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| TCP | [first](first-tcp.json) | [second](second-tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| TCP fanout | [first](first-fanout.json) | [second](second-fanout.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| HTTP GET | [first](first-http.json) | [second](second-http.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| HTTP PATCH | [first](first-structured.json) | [second](second-structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| Upstream elapsed | [first](first-full.json) | [second](second-full.json) | 22 / 7 / 12 | 33 / 2 / 6 | 22/41 |

### Other CPU workloads

Each pair of medians is in milliseconds per call.

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| vec_sum_i64 | 2.1651 / 2.5057 | 2.2816 / 2.5962 | 2.1441 / 2.3487 | inconclusive | inconclusive |
| u64_to_str | 55.1321 / 50.4037 | 59.5261 / 56.6146 | 129.4783 / 134.9911 | inconclusive / win | win |
| vec_index_write | 0.0061 / 0.0130 | 3.1149 / 2.8920 | 1.5259 / 1.5903 | win | win |
| textstat | 4.1017 / 6.2416 | 10.9383 / 17.0245 | 8.9305 / 11.6702 | win | win |
| ledger | 8.1748 / 7.6314 | 9.0005 / 7.6260 | 7.5157 / 7.7501 | inconclusive | inconclusive |
| manifest | 1.6633 / 1.5956 | 4.0559 / 3.5315 | 3.1508 / 3.5214 | win | win |
| balance | 29.5733 / 29.9058 | 31.5939 / 34.1029 | 33.2570 / 36.4802 | inconclusive | inconclusive |
| tokens | 1.2059 / 0.8438 | 3.6209 / 1.7757 | 4.2726 / 1.9377 | win | win |
| expenses | 19.2942 / 19.2202 | 18.5520 / 18.3089 | 20.9062 / 18.7016 | inconclusive | inconclusive |
| tokens-large | 16.8845 / 15.9095 | 21.3215 / 14.2800 | 21.5195 / 19.1870 | inconclusive | inconclusive |
| tcp | 0.9265 / 1.2530 | 2.4120 / 3.2630 | 2.3875 / 3.6725 | win | win |
| fanout | 7.2430 / 9.7145 | 8.2910 / 12.7555 | 6.3175 / 10.3060 | win | inconclusive |
| http | 12.1185 / 10.3255 | 16.9320 / 12.6545 | 15.3465 / 12.8525 | win | win / inconclusive |
| http-patch | 24.2045 / 20.7675 | 27.3730 / 24.3665 | 27.2575 / 24.5800 | inconclusive | inconclusive |

### Elapsed time across 41 workloads

The [elapsed comparison](../../upstream/full/) uses descriptive medians, in milliseconds. Vela led both rivals in 26 rows in the first run, 25 in the second and **22 of 41** in both. String joining, enum folding, error propagation, varint coding, Zstandard decompression and SHA-256 trailed both twice. Arena allocation and hash maps changed direction. The individual rows show both results when they differ.

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| vec_sum_i64 | 1.8430 / 2.6441 | 3.3884 / 2.8673 | 3.3779 / 3.2690 | lead | lead |
| bytes_eq | 0.7547 / 0.7947 | 0.8704 / 1.0242 | 1.7091 / 0.8321 | lead | lead |
| str_split_lines | 0.9898 / 1.4298 | 1.4545 / 1.4085 | 1.5257 / 1.7828 | lead / behind | lead |
| u64_to_str | 56.0286 / 55.7887 | 58.2509 / 66.3919 | 59.7825 / 64.6328 | lead | lead |
| str_to_u64 | 1.8790 / 1.8385 | 1.8531 / 2.6475 | 3.9441 / 4.6278 | behind / lead | lead |
| hex_encode | 0.2174 / 0.1799 | 0.1675 / 0.2317 | 0.3110 / 0.2951 | behind / lead | lead |
| hex_decode | 0.2282 / 0.2056 | 0.2882 / 0.3040 | 0.5854 / 0.9048 | lead | lead |
| json_parse | 3.8757 / 2.2401 | 7.9058 / 6.7299 | 35.9631 / 36.2668 | lead | lead |
| blake3_16mb | 5.7517 / 5.3489 | 8.0174 / 7.4540 | 6.2716 / 6.8869 | lead | lead |
| arena_alloc_20k | 0.4834 / 0.6482 | 0.5576 / 0.6208 | 0.6364 / 0.6091 | lead / behind | lead / behind |
| interner_100k | 0.8374 / 1.9171 | 3.0685 / 2.8333 | 14.2228 / 20.2194 | lead | lead |
| bitset_and | 0.0504 / 0.0700 | 0.0794 / 0.0731 | 0.0937 / 0.1619 | lead | lead |
| map_u64_lookup | 0.9950 / 0.7741 | 1.1571 / 1.4087 | 1.1685 / 4.4416 | lead | lead |
| map_str_insert | 9.9498 / 9.3931 | 8.0450 / 8.3906 | 29.5258 / 38.3411 | behind | lead |
| diff_10k | 2.6028 / 3.4899 | 6.0648 / 9.9612 | 6.7264 / 12.7895 | lead | lead |
| str_push | 0.1566 / 0.1422 | 0.9851 / 1.0875 | 0.7849 / 0.7972 | lead | lead |
| map_count_words | 13.8381 / 14.6137 | 17.5352 / 18.4084 | 16.9485 / 21.1017 | lead | lead |
| vec_sort_str | 5.8755 / 3.1131 | 4.7199 / 5.7000 | 7.1646 / 6.6941 | behind / lead | lead |
| str_join | 28.6227 / 36.0296 | 24.1373 / 31.8795 | 24.1047 / 26.7024 | behind | behind |
| vec_sort_u64 | 2.6615 / 2.8382 | 1.7390 / 1.5479 | 3.3382 / 4.3261 | behind | lead |
| bytes_push | 1.4408 / 1.0907 | 2.6572 / 3.0290 | 4.2776 / 4.0831 | lead | lead |
| map_insert_u64 | 52.5572 / 55.3130 | 43.8869 / 44.8520 | 156.6940 / 165.6534 | behind | lead |
| vec_index_write | 0.0138 / 0.0126 | 1.8523 / 1.3821 | 1.7100 / 1.4331 | lead | lead |
| vec_push_pop | 5.6590 / 6.3185 | 6.3648 / 5.5568 | 22.8717 / 19.2875 | lead / behind | lead |
| vec_push | 2.8173 / 3.5100 | 3.0614 / 4.1051 | 16.3182 / 20.0784 | lead | lead |
| heapsort | 289.4623 / 235.1778 | 244.3723 / 231.6160 | 424.3494 / 415.4837 | behind | lead |
| nbody | 70.7671 / 79.9568 | 111.1697 / 120.8511 | 135.9854 / 149.9468 | lead | lead |
| particles | 100.1725 / 109.9446 | 127.3058 / 129.4201 | 564.1654 / 569.9047 | lead | lead |
| hashmap | 30.9752 / 39.1031 | 32.5641 / 38.0333 | 32.4756 / 34.5760 | lead / behind | lead / behind |
| ast_enum_fold | 13.5798 / 17.1631 | 5.0240 / 7.8365 | 5.5888 / 10.8775 | behind | behind |
| closure_hof_chain | 0.7267 / 0.9106 | 1.4181 / 1.4478 | 1.3495 / 1.6533 | lead | lead |
| fails_propagate | 13.2580 / 16.5977 | 5.8371 / 10.7677 | 5.5531 / 6.9099 | behind | behind |
| service_dispatch | 8.8001 / 11.2355 | 8.7295 / 10.0904 | 9.1959 / 11.6231 | behind | lead |
| alloc_churn_mixed | 26.9682 / 32.4846 | 41.2094 / 51.0930 | 32.2023 / 40.3477 | lead | lead |
| nested_map_vec_mut | 10.1970 / 24.0908 | 10.6607 / 31.4298 | 13.8694 / 39.3686 | lead | lead |
| bytes_find_any | 13.2469 / 13.4813 | 13.7669 / 15.4308 | 19.5527 / 19.0105 | lead | lead |
| utf8_validate_16mb | 0.8625 / 0.6885 | 1.4542 / 1.0482 | 1.5152 / 1.0642 | lead | lead |
| f64_parse_and_fmt | 7.7141 / 7.2138 | 6.0251 / 5.5522 | 9.0737 / 7.8404 | behind | lead |
| wire_varint_codec | 19.7878 / 22.9258 | 16.0405 / 14.2214 | 19.6586 / 16.6537 | behind | behind |
| zstd_decompress | 7.3909 / 7.0978 | 6.0557 / 5.1649 | 7.3168 / 5.8349 | behind | behind |
| sha256_16mb | 12.3986 / 12.2780 | 11.5459 / 11.9908 | 11.3603 / 11.1579 | behind | behind |

### One logical CPU

The [additional repeat](repeat.json) uses the binaries from the first elapsed run. All three SHA-256 values matched. Each process reports a median over five passes. The table shows medians in milliseconds across all six program orders twice, with every process pinned to one logical CPU.

| Workload | Vela | Blood | Rust |
| --- | ---: | ---: | ---: |
| interner_100k | 1.3736 | 2.4281 | 20.0883 |
| map_str_insert | 7.0729 | 5.9902 | 20.2461 |
| map_count_words | 11.8277 | 15.7971 | 14.8686 |
| map_insert_u64 | 44.8697 | 49.3304 | 158.3939 |
| nested_map_vec_mut | 14.4376 | 13.0266 | 19.0460 |
| hashmap | 40.5836 | 40.4672 | 40.0866 |
| vec_sort_str | 2.8527 | 3.6831 | 5.1456 |
| vec_sort_u64 | 2.7499 | 1.7581 | 3.7473 |
| wire_varint_codec | 17.5857 | 15.4078 | 18.2362 |
| diff_10k | 3.1505 | 6.6743 | 7.4225 |
| ast_enum_fold | 13.0282 | 6.6357 | 4.7652 |
| fails_propagate | 13.4336 | 5.7681 | 5.5792 |
| alloc_churn_mixed | 25.1621 | 34.4698 | 31.8900 |
| arena_alloc_20k | 0.5334 | 0.5200 | 0.5698 |
| nbody | 71.1777 | 101.1466 | 147.1150 |
| hex_encode | 0.2294 | 0.2297 | 0.3855 |
| hex_decode | 0.2238 | 0.3450 | 0.5917 |
| str_push | 0.1456 | 0.8309 | 0.6399 |
| str_join | 27.8207 | 26.1754 | 23.0690 |
| bytes_push | 0.8217 | 2.9062 | 3.7778 |
| vec_push | 3.5191 | 3.6601 | 20.9297 |
| vec_push_pop | 5.7734 | 6.6661 | 20.1380 |
| json_parse | 2.4324 | 7.3750 | 38.0214 |
| zstd_decompress | 9.3462 | 7.2955 | 10.9930 |
| f64_parse_and_fmt | 9.0043 | 7.7576 | 9.4024 |

## Public workloads

The [public report](public/README.md) includes the command-line tools, stream sets, compression, decimals, images, WebAssembly sizes and JSON writing measurements. This separate 24-turn check of the public driver uses the ordinary Vela load-time UTF-8 check. Only the complete parsing table at the top requires a fresh check on every pass by all four readers.

| Document | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018.json | ms | 4.4120 / 3.9895 | 6.1713 / 5.3271 | 8.1457 / 6.9603 | 6.9047 / 5.9143 | win | win | win |
| canada.json | ms | 2.3561 / 1.9878 | 2.9718 / 2.8450 | 8.8587 / 7.9417 | 4.7351 / 4.5227 | win | win | win |
| citm_catalog.json | ms | 0.7056 / 0.7217 | 1.2543 / 1.2194 | 2.4496 / 2.3955 | 1.4701 / 1.5008 | win | win | win |

[First public run](first-public.json) · [Second public run](second-public.json)

## Replay the comparisons

From the repository root, run the commands below. The [Linux harness guide](../../homepage/streams/README.md#checked-linux-comparisons) describes the checked inputs. The public stream runner acquires [the shared lock](../../lock.py) internally on this revision.

```sh
r=bench/results/v0.9-linux-json-arithmetic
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
