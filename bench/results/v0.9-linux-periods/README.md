# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at e0d57df](https://github.com/xcrap/vela/commit/e0d57dfa62d032d06efeed1524242dd6fd733117) built all nine suites. The five Vela tool hashes match across every report. Measurements ran serially on a shared Intel Xeon Platinum 8573C with Rust 1.101.0 and Blood 0.0.24.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 10 wins, 7 inconclusive and 10 losses against Rust and 8 wins, 8 inconclusive and 11 losses against Blood. It beat both rivals on `fib`, `lcg`, `strings`, `modules`, `counts`, `vec_index_write`, `tcp`.

The separate 41-workload comparison recorded 7 lower, 0 equal and 34 higher medians against Rust and 7 lower, 0 equal and 34 higher medians against Blood. Vela had lower medians than both rivals for `vec_index_write`, `particles`, `bytes_find_any`, `utf8_validate_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A lead over both requires the two comparisons to favor Vela on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 3 / 4 | 5 / 4 / 4 | 5/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 2 / 3 | 0 / 2 / 4 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 7 / 0 / 34 | 7 / 0 / 34 | 4/41 |

## Changes since the previous run

The compiler now checks that a multiplier is a literal before folding it into a scaled addition. [184c178](https://github.com/xcrap/vela/commit/184c1789c03f6bcb4a4120d0f0c8a74667754ef0) fixed incorrect code for variable multipliers in the previous snapshot and added regression cases.

The x86-64 backend shortens signed arithmetic and selected branches. It uses SSE2 for short substring probes and a faster path to compare short dictionary keys.

In `modules` the term depends on `(seed + i * 7919) & 32767`. The [period planner](../../../packages/vela/native/x86period.vel) proves a period of 32,768 iterations. It computes the contribution of one complete period, multiplies it by the number of cycles in wrapping arithmetic and runs the final partial or complete cycle normally. For exactly 2,000,000 iterations this executes 32,768 + 1,152 loop bodies. Timed rounds vary the count by up to 63. This measures elimination of repeated work. The original loop remains for short ranges, unproven dependencies and observable side effects.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-scalar/README.md) provides context. A ratio above 1 means the current Vela median was lower. The runs were collected separately on a shared host, so those ratios are descriptive. All changes in timing, including regressions, appear below.

Vela had lower medians on 29 of 68 rows and higher medians on 39. The previous run recorded four strict wins against both rivals and six elapsed leads against both.

| Workload | Metric | Previous Vela | Current Vela | Rust | Blood | Previous / current |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Strings | CPU ms | 2.90 | 1.31 | 4.38 | 3.03 | 2.22× |
| Mixed allocations | Elapsed ms | 261.66 | 240.09 | 44.03 | 56.51 | 1.09× |
| Particles | Elapsed ms | 126.21 | 148.75 | 176.42 | 161.24 | 0.85× |
| Records | CPU ms | 4.88 | 5.87 | 5.31 | 5.61 | 0.83× |
| Signed arithmetic | CPU ms | 4.14 | 3.99 | 3.75 | 3.85 | 1.04× |
| Hailstone | CPU ms | 6.98 | 3.29 | 5.26 | 3.51 | 2.12× |
| Remainder | CPU ms | 9.37 | 12.45 | 9.80 | 10.53 | 0.75× |
| Module calls | CPU ms | 4.41 | 0.08 | 1.56 | 1.43 | 52.16× |
| Smoothing | CPU ms | 5.77 | 7.18 | 4.04 | 4.05 | 0.80× |
| Word sum | CPU ms | 2.18 | 2.15 | 1.98 | 2.22 | 1.02× |
| N-body | Elapsed ms | 1240.91 | 1221.03 | 168.55 | 125.76 | 1.02× |
| Vector push and pop | Elapsed ms | 44.52 | 57.56 | 33.03 | 10.39 | 0.77× |
| JSON parsing | Elapsed ms | 27.78 | 19.67 | 22.62 | 4.61 | 1.41× |
| UTF-8 | Elapsed ms | 1.99 | 1.46 | 1.97 | 3.42 | 1.36× |
| Tokens | CPU ms | 2.72 | 2.40 | 2.28 | 2.05 | 1.14× |
| Large Tokens | CPU ms | 65.67 | 86.82 | 20.73 | 18.54 | 0.76× |
| Ledger | CPU ms | 14.74 | 15.70 | 7.67 | 6.98 | 0.94× |

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-periods/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.5781 | 0.8210 | 0.70× | 3.8176 | 4.0238 | win | win |
| lcg | 0.2045 | 0.2583 | 0.79× | 1.0209 | 1.0312 | win | win |
| remainder | 9.3736 | 12.4463 | 0.75× | 9.8025 | 10.5283 | inconclusive | inconclusive |
| hailstone | 6.9784 | 3.2853 | 2.12× | 5.2623 | 3.5051 | win | inconclusive |
| strings | 2.9019 | 1.3075 | 2.22× | 4.3812 | 3.0257 | win | win |
| structs | 4.8800 | 5.8669 | 0.83× | 5.3128 | 5.6108 | inconclusive | inconclusive |
| heap | 10.5015 | 13.2458 | 0.79× | 3.8877 | 4.1658 | loss | loss |
| modules | 4.4109 | 0.0846 | 52.16× | 1.5604 | 1.4289 | win | win |
| signed | 4.1402 | 3.9892 | 1.04× | 3.7543 | 3.8471 | inconclusive | inconclusive |
| smooth | 5.7718 | 7.1795 | 0.80× | 4.0355 | 4.0452 | loss | loss |
| window | 11.6575 | 14.1644 | 0.82× | 4.2048 | 3.9199 | loss | loss |
| counts | 3.5353 | 2.2896 | 1.54× | 3.7477 | 5.2887 | win | win |
| packets | 12.3852 | 18.0132 | 0.69× | 2.3317 | 2.1400 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 2.1841 | 2.1486 | 1.02× | 1.9802 | 2.2243 | inconclusive | inconclusive |
| u64_to_str | 80.3013 | 87.7413 | 0.92× | 152.1048 | 79.5143 | win | inconclusive |
| vec_index_write | 0.0257 | 0.0457 | 0.56× | 1.5810 | 3.5310 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 71.2766 | 78.2654 | 0.91× | 13.3731 | 13.6793 | loss | loss |
| ledger | 14.7400 | 15.6968 | 0.94× | 7.6687 | 6.9790 | loss | loss |
| manifest | 20.1801 | 20.8630 | 0.97× | 3.4950 | 3.7800 | loss | loss |
| balance | 22.4690 | 22.5965 | 0.99× | 25.3519 | 24.1362 | win | inconclusive |
| tokens | 2.7248 | 2.3999 | 1.14× | 2.2786 | 2.0461 | inconclusive | loss |
| expenses | 24.6055 | 23.0773 | 1.07× | 19.7510 | 19.9908 | inconclusive | inconclusive |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 65.6730 | 86.8210 | 0.76× | 20.7265 | 18.5410 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.3515 | 1.1670 | 1.16× | 4.5250 | 3.9625 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 9.6470 | 13.0065 | 0.74× | 11.4835 | 15.7080 | inconclusive | win |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 43.9655 | 92.1900 | 0.48× | 63.1680 | 54.3910 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 46.2020 | 54.3590 | 0.85× | 39.1960 | 40.3220 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 4.2160 | 1.9706 | 2.14× | 1.5229 | 1.7950 | behind | behind |
| bytes_eq | 0.9291 | 0.9282 | 1.00× | 0.7997 | 0.8136 | behind | behind |
| str_split_lines | 3.2908 | 1.6883 | 1.95× | 1.5718 | 1.6251 | behind | behind |
| u64_to_str | 114.5904 | 72.4829 | 1.58× | 64.7097 | 65.4918 | behind | behind |
| str_to_u64 | 10.2586 | 6.0692 | 1.69× | 5.4006 | 2.2597 | behind | behind |
| hex_encode | 3.0697 | 2.7275 | 1.13× | 0.7009 | 0.4957 | behind | behind |
| hex_decode | 5.0420 | 1.4022 | 3.60× | 0.9775 | 0.5352 | behind | behind |
| json_parse | 27.7795 | 19.6667 | 1.41× | 22.6237 | 4.6098 | lead | behind |
| blake3_16mb | 3.5073 | 5.0670 | 0.69× | 4.1026 | 6.9750 | behind | lead |
| arena_alloc_20k | 1.5223 | 1.6276 | 0.94× | 0.7326 | 0.6536 | behind | behind |
| interner_100k | 67.0216 | 76.6423 | 0.87× | 14.2328 | 2.1217 | behind | behind |
| bitset_and | 3.0677 | 3.2051 | 0.96× | 0.2958 | 0.2217 | behind | behind |
| map_u64_lookup | 1.3537 | 1.4661 | 0.92× | 1.5400 | 1.4050 | lead | behind |
| map_str_insert | 63.0750 | 90.8330 | 0.69× | 19.6676 | 5.9340 | behind | behind |
| diff_10k | 14.2518 | 20.8988 | 0.68× | 7.7440 | 5.8009 | behind | behind |
| str_push | 6.8307 | 8.9479 | 0.76× | 0.8631 | 1.3943 | behind | behind |
| map_count_words | 60.1206 | 38.4825 | 1.56× | 20.8569 | 20.4522 | behind | behind |
| vec_sort_str | 15.9491 | 19.7701 | 0.81× | 6.5666 | 3.8964 | behind | behind |
| str_join | 107.6915 | 132.2952 | 0.81× | 24.3797 | 28.5321 | behind | behind |
| vec_sort_u64 | 15.3928 | 21.4005 | 0.72× | 6.2503 | 2.2907 | behind | behind |
| bytes_push | 17.6530 | 16.7838 | 1.05× | 5.5598 | 3.0197 | behind | behind |
| map_insert_u64 | 88.7544 | 115.5071 | 0.77× | 169.9296 | 44.8321 | lead | behind |
| vec_index_write | 0.0192 | 0.0198 | 0.97× | 2.1637 | 2.8996 | lead | lead |
| vec_push_pop | 44.5200 | 57.5565 | 0.77× | 33.0315 | 10.3853 | behind | behind |
| vec_push | 37.2175 | 34.3577 | 1.08× | 18.1003 | 3.5025 | behind | behind |
| heapsort | 462.6448 | 516.7279 | 0.90× | 166.8193 | 228.9954 | behind | behind |
| nbody | 1240.9090 | 1221.0266 | 1.02× | 168.5516 | 125.7606 | behind | behind |
| particles | 126.2086 | 148.7509 | 0.85× | 176.4200 | 161.2424 | lead | lead |
| hashmap | 42.2559 | 60.4299 | 0.70× | 23.5920 | 21.6489 | behind | behind |
| ast_enum_fold | 12.0814 | 12.3450 | 0.98× | 6.5855 | 6.8334 | behind | behind |
| closure_hof_chain | 4.0301 | 4.6858 | 0.86× | 1.6578 | 1.7415 | behind | behind |
| fails_propagate | 21.4881 | 39.9425 | 0.54× | 12.7439 | 5.3457 | behind | behind |
| service_dispatch | 18.8508 | 17.0177 | 1.11× | 9.9104 | 9.9447 | behind | behind |
| alloc_churn_mixed | 261.6585 | 240.0933 | 1.09× | 44.0261 | 56.5077 | behind | behind |
| nested_map_vec_mut | 69.7370 | 59.9901 | 1.16× | 10.7261 | 16.5279 | behind | behind |
| bytes_find_any | 40.4692 | 25.6013 | 1.58× | 25.8336 | 32.2670 | lead | lead |
| utf8_validate_16mb | 1.9874 | 1.4598 | 1.36× | 1.9688 | 3.4236 | lead | lead |
| f64_parse_and_fmt | 17.3749 | 10.1567 | 1.71× | 9.4099 | 13.7446 | behind | lead |
| wire_varint_codec | 172.4738 | 255.4895 | 0.68× | 23.5932 | 30.5521 | behind | behind |
| zstd_decompress | 29.1444 | 23.8805 | 1.22× | 11.7329 | 12.8780 | behind | behind |
| sha256_16mb | 23.7853 | 21.0647 | 1.13× | 19.2363 | 22.1014 | behind | lead |
