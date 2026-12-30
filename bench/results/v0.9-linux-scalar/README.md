# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at 3720c16](https://github.com/xcrap/vela/commit/3720c168814bf828e8af9d0bc6c5404f255b4900) built all nine suites. The five Vela tool hashes match across every report. Measurements ran serially on a shared Intel Xeon Platinum 8573C with Rust 1.101.0 and Blood 0.0.24.

> This snapshot predates a compiler fix. A variable multiplier in `base + index * factor` could be mistaken for a literal. [184c178](https://github.com/xcrap/vela/commit/184c1789c03f6bcb4a4120d0f0c8a74667754ef0) corrects the error. See the [subsequent run](../v0.9-linux-periods/README.md) for measurements with that fix. The samples below are unchanged.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 6 wins, 7 inconclusive and 14 losses against Rust and 6 wins, 6 inconclusive and 15 losses against Blood. It beat both rivals on `fib`, `lcg`, `vec_index_write`, `tcp`.

The separate 41-workload comparison recorded 8 lower, 0 equal and 33 higher medians against Rust and 7 lower, 0 equal and 34 higher medians against Blood. Vela had lower medians than both rivals for `bytes_eq`, `blake3_16mb`, `vec_index_write`, `particles`, `utf8_validate_16mb`, `sha256_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A lead over both requires the two comparisons to favor Vela on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 3 / 2 / 8 | 3 / 2 / 8 | 2/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 0 / 3 / 3 | 0 / 2 / 4 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 0 / 1 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 8 / 0 / 33 | 7 / 0 / 34 | 6/41 |

## Changes since the previous run

The Vela optimizer promotes frequently used loop variables into integer registers and simplifies complete record field updates. Where both inputs are already available, a scaled addition can use a multiply-add instruction.

The x86-64 linker keeps additional scalar values in integer registers for short loops. A checked conditional negation can use a conditional move, and unsigned division can produce a quotient and remainder together. A chain of scalar floating-point operations can keep intermediate values in SSE registers. Each operation still rounds separately.

The allocator skips clearing untouched storage. It records a high-water mark to distinguish reused bytes after collection, and skips 64 KiB regions without live object headers while sweeping. The new metadata costs 14 KiB plus eight bytes. Dictionary updates reuse the last successful lookup after checking key identity or matching the complete short key.

The self-hosted JSON event parser uses an explicit stack of up to 128 open containers and writes scalar events directly to the result buffer. It scans the integer part of a number in place.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-services/README.md) provides context. A ratio above 1 means the current Vela median was lower. The runs were collected separately on a shared host, so those ratios are descriptive. All changes in timing, including regressions, appear below.

Vela had lower medians on 32 of 68 rows and higher medians on 36. The previous run recorded four strict wins against both rivals and three elapsed leads against both.

| Workload | Metric | Previous Vela | Current Vela | Rust | Blood | Previous / current |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Mixed allocations | Elapsed ms | 179.19 | 261.66 | 62.12 | 56.05 | 0.68× |
| Particles | Elapsed ms | 125.93 | 126.21 | 168.30 | 146.27 | 1.00× |
| Records | CPU ms | 10.37 | 4.88 | 4.80 | 4.88 | 2.13× |
| Signed arithmetic | CPU ms | 10.20 | 4.14 | 2.95 | 3.03 | 2.46× |
| Hailstone | CPU ms | 11.90 | 6.98 | 4.24 | 3.12 | 1.71× |
| Remainder | CPU ms | 10.00 | 9.37 | 8.53 | 9.22 | 1.07× |
| Module calls | CPU ms | 9.33 | 4.41 | 1.28 | 1.24 | 2.11× |
| Smoothing | CPU ms | 11.62 | 5.77 | 3.97 | 3.58 | 2.01× |
| Word sum | CPU ms | 1.67 | 2.18 | 1.76 | 1.94 | 0.77× |
| N-body | Elapsed ms | 1202.51 | 1240.91 | 217.02 | 126.27 | 0.97× |
| Vector push and pop | Elapsed ms | 47.55 | 44.52 | 20.39 | 8.02 | 1.07× |
| JSON parsing | Elapsed ms | 20.82 | 27.78 | 37.86 | 6.87 | 0.75× |
| UTF-8 | Elapsed ms | 1.48 | 1.99 | 2.04 | 2.60 | 0.75× |
| Tokens | CPU ms | 2.45 | 2.72 | 2.36 | 2.12 | 0.90× |
| Large Tokens | CPU ms | 69.56 | 65.67 | 17.30 | 18.30 | 1.06× |
| Ledger | CPU ms | 15.67 | 14.74 | 7.55 | 7.97 | 1.06× |

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-scalar/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.7912 | 0.5781 | 1.37× | 3.2452 | 3.3679 | win | win |
| lcg | 0.3360 | 0.2045 | 1.64× | 0.8024 | 0.7770 | win | win |
| remainder | 9.9998 | 9.3736 | 1.07× | 8.5276 | 9.2248 | loss | inconclusive |
| hailstone | 11.9039 | 6.9784 | 1.71× | 4.2406 | 3.1239 | loss | loss |
| strings | 3.0319 | 2.9019 | 1.04× | 4.0106 | 2.5569 | win | loss |
| structs | 10.3716 | 4.8800 | 2.13× | 4.7992 | 4.8816 | inconclusive | inconclusive |
| heap | 10.8249 | 10.5015 | 1.03× | 3.5098 | 3.6816 | loss | loss |
| modules | 9.3263 | 4.4109 | 2.11× | 1.2774 | 1.2443 | loss | loss |
| signed | 10.1950 | 4.1402 | 2.46× | 2.9541 | 3.0342 | loss | loss |
| smooth | 11.6212 | 5.7718 | 2.01× | 3.9725 | 3.5799 | loss | loss |
| window | 13.1630 | 11.6575 | 1.13× | 3.3423 | 3.2587 | loss | loss |
| counts | 5.0551 | 3.5353 | 1.43× | 3.3041 | 4.8685 | inconclusive | win |
| packets | 14.8565 | 12.3852 | 1.20× | 2.0057 | 1.9287 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.6745 | 2.1841 | 0.77× | 1.7587 | 1.9430 | inconclusive | inconclusive |
| u64_to_str | 85.2796 | 80.3013 | 1.06× | 161.1238 | 74.0816 | win | loss |
| vec_index_write | 0.0307 | 0.0257 | 1.19× | 1.6285 | 3.7579 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 69.8695 | 71.2766 | 0.98× | 11.6604 | 12.0150 | loss | loss |
| ledger | 15.6701 | 14.7400 | 1.06× | 7.5518 | 7.9667 | loss | loss |
| manifest | 20.0397 | 20.1801 | 0.99× | 3.5585 | 4.4120 | loss | loss |
| balance | 20.9775 | 22.4690 | 0.93× | 25.8684 | 25.3833 | inconclusive | inconclusive |
| tokens | 2.4463 | 2.7248 | 0.90× | 2.3550 | 2.1157 | inconclusive | loss |
| expenses | 22.0434 | 24.6055 | 0.90× | 25.2111 | 21.5867 | inconclusive | inconclusive |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 69.5610 | 65.6730 | 1.06× | 17.2970 | 18.3015 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.1170 | 1.3515 | 0.83× | 4.4380 | 3.3940 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 8.8695 | 9.6470 | 0.92× | 8.7190 | 11.1110 | loss | win |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 36.3930 | 43.9655 | 0.83× | 35.4425 | 29.5280 | inconclusive | inconclusive |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 47.6115 | 46.2020 | 1.03× | 34.3845 | 34.0850 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.7844 | 4.2160 | 0.42× | 2.8632 | 2.7538 | behind | behind |
| bytes_eq | 0.9775 | 0.9291 | 1.05× | 1.3519 | 1.7425 | lead | lead |
| str_split_lines | 1.7104 | 3.2908 | 0.52× | 3.2561 | 1.6796 | behind | behind |
| u64_to_str | 71.9930 | 114.5904 | 0.63× | 98.3506 | 125.5806 | behind | lead |
| str_to_u64 | 6.2923 | 10.2586 | 0.61× | 5.5873 | 4.1791 | behind | behind |
| hex_encode | 2.8037 | 3.0697 | 0.91× | 0.9730 | 0.8152 | behind | behind |
| hex_decode | 1.2385 | 5.0420 | 0.25× | 1.7545 | 1.7711 | behind | behind |
| json_parse | 20.8241 | 27.7795 | 0.75× | 37.8616 | 6.8740 | lead | behind |
| blake3_16mb | 3.8222 | 3.5073 | 1.09× | 5.7284 | 7.5534 | lead | lead |
| arena_alloc_20k | 1.4316 | 1.5223 | 0.94× | 0.6493 | 0.5108 | behind | behind |
| interner_100k | 65.6757 | 67.0216 | 0.98× | 11.6253 | 1.8770 | behind | behind |
| bitset_and | 3.4811 | 3.0677 | 1.13× | 0.2404 | 0.2284 | behind | behind |
| map_u64_lookup | 1.3476 | 1.3537 | 1.00× | 1.3536 | 0.9936 | behind | behind |
| map_str_insert | 69.0686 | 63.0750 | 1.10× | 14.7971 | 4.6207 | behind | behind |
| diff_10k | 15.2278 | 14.2518 | 1.07× | 7.3535 | 5.2305 | behind | behind |
| str_push | 7.1185 | 6.8307 | 1.04× | 0.7718 | 1.2092 | behind | behind |
| map_count_words | 85.6495 | 60.1206 | 1.42× | 16.9439 | 16.1321 | behind | behind |
| vec_sort_str | 14.6968 | 15.9491 | 0.92× | 4.9135 | 3.8462 | behind | behind |
| str_join | 115.7148 | 107.6915 | 1.07× | 21.6601 | 25.7410 | behind | behind |
| vec_sort_u64 | 13.6852 | 15.3928 | 0.89× | 4.4681 | 1.9669 | behind | behind |
| bytes_push | 14.2578 | 17.6530 | 0.81× | 6.6690 | 2.6298 | behind | behind |
| map_insert_u64 | 68.0664 | 88.7544 | 0.77× | 152.6108 | 41.2925 | lead | behind |
| vec_index_write | 0.0220 | 0.0192 | 1.15× | 1.3914 | 1.3055 | lead | lead |
| vec_push_pop | 47.5517 | 44.5200 | 1.07× | 20.3891 | 8.0151 | behind | behind |
| vec_push | 33.5221 | 37.2175 | 0.90× | 16.3940 | 4.1283 | behind | behind |
| heapsort | 492.5549 | 462.6448 | 1.06× | 144.0305 | 344.7352 | behind | behind |
| nbody | 1202.5116 | 1240.9090 | 0.97× | 217.0228 | 126.2665 | behind | behind |
| particles | 125.9349 | 126.2086 | 1.00× | 168.3033 | 146.2707 | lead | lead |
| hashmap | 42.5753 | 42.2559 | 1.01× | 23.2203 | 21.6240 | behind | behind |
| ast_enum_fold | 11.8353 | 12.0814 | 0.98× | 6.4014 | 6.3824 | behind | behind |
| closure_hof_chain | 4.3367 | 4.0301 | 1.08× | 1.6977 | 1.7166 | behind | behind |
| fails_propagate | 21.5319 | 21.4881 | 1.00× | 5.9818 | 4.8516 | behind | behind |
| service_dispatch | 17.0354 | 18.8508 | 0.90× | 10.8887 | 10.3107 | behind | behind |
| alloc_churn_mixed | 179.1860 | 261.6585 | 0.68× | 62.1221 | 56.0484 | behind | behind |
| nested_map_vec_mut | 36.3029 | 69.7370 | 0.52× | 17.1351 | 21.0036 | behind | behind |
| bytes_find_any | 21.8557 | 40.4692 | 0.54× | 30.8971 | 18.7392 | behind | behind |
| utf8_validate_16mb | 1.4823 | 1.9874 | 0.75× | 2.0444 | 2.6017 | lead | lead |
| f64_parse_and_fmt | 9.0336 | 17.3749 | 0.52× | 9.0105 | 7.3364 | behind | behind |
| wire_varint_codec | 159.7696 | 172.4738 | 0.93× | 33.8469 | 28.8013 | behind | behind |
| zstd_decompress | 11.3520 | 29.1444 | 0.39× | 18.5682 | 7.1180 | behind | behind |
| sha256_16mb | 14.5046 | 23.7853 | 0.61× | 28.1752 | 32.1672 | lead | lead |
