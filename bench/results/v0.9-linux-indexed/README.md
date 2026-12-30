# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at ae10793](https://github.com/xcrap/vela/commit/ae107933157929006c12e0e031d45d3beef7a318) built all nine suites. The five Vela tool hashes match across every report. Measurements ran serially on a shared Intel Xeon Platinum 8573C with Rust 1.101.0 and Blood 0.0.24.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 9 wins, 9 inconclusive and 9 losses against Rust and 8 wins, 6 inconclusive and 13 losses against Blood. It beat both rivals on `fib`, `lcg`, `hailstone`, `strings`, `modules`, `counts`, `vec_index_write`, `tcp`.

The separate 41-workload comparison recorded 5 lower, 0 equal and 36 higher medians against Rust and 4 lower, 0 equal and 37 higher medians against Blood. Vela had lower medians than both rivals for `vec_index_write`, `utf8_validate_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A lead over both requires the two comparisons to favor Vela on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 4 / 3 | 6 / 3 / 4 | 6/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 0 / 3 / 3 | 0 / 1 / 5 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 5 / 0 / 36 | 4 / 0 / 37 | 2/41 |

## Kernel results

Vela won six of the 13 kernels against both compilers. The three targeted kernels all recorded lower medians than in the previous run. For `heap`, Vela measured 3.79 ms, Rust 3.76 ms and Blood 3.91 ms. Both comparisons were inconclusive. In `window` and `packets`, Vela still lost to both compilers. Packets had a wide spread, with the middle half of Vela samples between 3.50 and 11.80 ms.

The kernel suite used the same workload sources, compiler options for the other languages, and correctness checks as the previous run. These are separate runs on a shared machine, so the change in medians alone cannot isolate the effect of the new compiler.

## Changes since the previous run

The self-hosted compiler shares a checked byte address when a read and write use the same promoted buffer and index. In the `heap` kernel this removes the second bounds check. An explicit mask proves that the stored value fits in one byte. The original check still reports an invalid index.

The x86-64 linker can keep a checked indexed loop in registers. A failed check transfers the register state, flags and stack to the original failure path. For a read followed by a write to the same word, as in `window`, Vela can reuse the address after ruling out changes to the base, index or length.

For a byte stream derived from a wrapping affine recurrence, the x86-64 linker composes the recurrence to calculate four consecutive bytes per group, retaining a full-width state at each group boundary. In `packets` it still writes every byte. The last one to four bytes use the ordinary checked loop. Views and unproven ranges keep the original code. The byte sum uses SSE2 for complete groups of eight after any 64-byte blocks and adds the remaining bytes individually.

In `modules` the term depends on `(seed + i * 7919) & 32767`. The [period planner](../../../packages/vela/native/x86period.vel) proves a period of 32,768 iterations. It computes the contribution of one complete period, multiplies it by the number of cycles in wrapping arithmetic and runs the final partial or complete cycle normally. For exactly 2,000,000 iterations this executes 32,768 + 1,152 loop bodies. Timed rounds vary the count by up to 63. This measures elimination of repeated work. The original loop remains for short ranges, unproven dependencies and observable side effects.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-periods/README.md) provides context. A ratio above 1 means the current Vela median was lower. The ratios describe these two runs only. All changes in timing, including regressions, appear below.

Vela had lower medians on 54 of 68 rows and higher medians on 14. The previous run recorded seven strict wins against both rivals and four elapsed leads against both.

| Workload | Metric | Previous Vela | Current Vela | Rust | Blood | Previous / current |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Heap | CPU ms | 13.25 | 3.79 | 3.76 | 3.91 | 3.50× |
| Window | CPU ms | 14.16 | 4.94 | 3.58 | 3.63 | 2.86× |
| Packets | CPU ms | 18.01 | 5.40 | 2.13 | 2.05 | 3.33× |
| Strings | CPU ms | 1.31 | 0.98 | 4.03 | 2.75 | 1.33× |
| Mixed allocations | Elapsed ms | 240.09 | 208.31 | 42.18 | 47.02 | 1.15× |
| Particles | Elapsed ms | 148.75 | 179.39 | 146.01 | 167.03 | 0.83× |
| Records | CPU ms | 5.87 | 5.32 | 5.16 | 5.20 | 1.10× |
| Signed arithmetic | CPU ms | 3.99 | 3.16 | 3.53 | 3.34 | 1.26× |
| Hailstone | CPU ms | 3.29 | 2.94 | 4.82 | 3.41 | 1.12× |
| Remainder | CPU ms | 12.45 | 9.97 | 8.55 | 9.08 | 1.25× |
| Module calls | CPU ms | 0.08 | 0.07 | 1.22 | 1.36 | 1.19× |
| Smoothing | CPU ms | 7.18 | 6.53 | 3.86 | 4.02 | 1.10× |
| Word sum | CPU ms | 2.15 | 1.48 | 1.42 | 1.41 | 1.45× |
| N-body | Elapsed ms | 1221.03 | 1208.50 | 171.73 | 122.98 | 1.01× |
| Vector push and pop | Elapsed ms | 57.56 | 66.26 | 25.11 | 15.15 | 0.87× |
| JSON parsing | Elapsed ms | 19.67 | 15.21 | 20.36 | 4.22 | 1.29× |
| UTF-8 | Elapsed ms | 1.46 | 1.79 | 2.11 | 3.14 | 0.82× |
| Tokens | CPU ms | 2.40 | 2.26 | 2.17 | 1.87 | 1.06× |
| Large Tokens | CPU ms | 86.82 | 81.31 | 20.71 | 18.32 | 1.07× |
| Ledger | CPU ms | 15.70 | 13.26 | 6.30 | 6.34 | 1.18× |

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-indexed/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.8210 | 0.6609 | 1.24× | 3.5404 | 3.5422 | win | win |
| lcg | 0.2583 | 0.2292 | 1.13× | 0.8412 | 0.8934 | win | win |
| remainder | 12.4463 | 9.9694 | 1.25× | 8.5502 | 9.0836 | inconclusive | loss |
| hailstone | 3.2853 | 2.9381 | 1.12× | 4.8197 | 3.4147 | win | win |
| strings | 1.3075 | 0.9832 | 1.33× | 4.0311 | 2.7497 | win | win |
| structs | 5.8669 | 5.3152 | 1.10× | 5.1572 | 5.2047 | inconclusive | inconclusive |
| heap | 13.2458 | 3.7863 | 3.50× | 3.7581 | 3.9103 | inconclusive | inconclusive |
| modules | 0.0846 | 0.0710 | 1.19× | 1.2215 | 1.3614 | win | win |
| signed | 3.9892 | 3.1550 | 1.26× | 3.5298 | 3.3387 | inconclusive | inconclusive |
| smooth | 7.1795 | 6.5345 | 1.10× | 3.8601 | 4.0225 | loss | loss |
| window | 14.1644 | 4.9449 | 2.86× | 3.5781 | 3.6308 | loss | loss |
| counts | 2.2896 | 2.2209 | 1.03× | 4.7015 | 4.7731 | win | win |
| packets | 18.0132 | 5.4030 | 3.33× | 2.1312 | 2.0523 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 2.1486 | 1.4834 | 1.45× | 1.4198 | 1.4099 | inconclusive | inconclusive |
| u64_to_str | 87.7413 | 73.8792 | 1.19× | 139.5585 | 65.6660 | win | loss |
| vec_index_write | 0.0457 | 0.0194 | 2.36× | 1.3622 | 3.1925 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 78.2654 | 58.3642 | 1.34× | 10.0309 | 10.2369 | loss | loss |
| ledger | 15.6968 | 13.2566 | 1.18× | 6.2962 | 6.3437 | loss | loss |
| manifest | 20.8630 | 18.6386 | 1.12× | 3.3323 | 3.6304 | loss | loss |
| balance | 22.5965 | 21.5100 | 1.05× | 23.5129 | 22.1477 | inconclusive | inconclusive |
| tokens | 2.3999 | 2.2581 | 1.06× | 2.1721 | 1.8720 | inconclusive | loss |
| expenses | 23.0773 | 20.6541 | 1.12× | 19.5454 | 18.0446 | inconclusive | loss |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 86.8210 | 81.3120 | 1.07× | 20.7085 | 18.3235 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.1670 | 1.1370 | 1.03× | 3.6605 | 3.6820 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 13.0065 | 12.1820 | 1.07× | 11.3670 | 15.2490 | inconclusive | inconclusive |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 92.1900 | 45.5545 | 2.02× | 30.4735 | 30.7340 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 54.3590 | 58.0220 | 0.94× | 41.1390 | 41.8715 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.9706 | 1.8301 | 1.08× | 1.6499 | 1.8531 | behind | lead |
| bytes_eq | 0.9282 | 0.7977 | 1.16× | 0.7684 | 0.7699 | behind | behind |
| str_split_lines | 1.6883 | 1.7164 | 0.98× | 1.5374 | 1.6675 | behind | behind |
| u64_to_str | 72.4829 | 71.9936 | 1.01× | 63.6582 | 66.1595 | behind | behind |
| str_to_u64 | 6.0692 | 6.3153 | 0.96× | 4.8121 | 2.3949 | behind | behind |
| hex_encode | 2.7275 | 3.4806 | 0.78× | 0.6467 | 0.4991 | behind | behind |
| hex_decode | 1.4022 | 1.4687 | 0.95× | 0.8833 | 0.5142 | behind | behind |
| json_parse | 19.6667 | 15.2083 | 1.29× | 20.3626 | 4.2234 | lead | behind |
| blake3_16mb | 5.0670 | 3.7458 | 1.35× | 3.4025 | 5.6107 | behind | lead |
| arena_alloc_20k | 1.6276 | 1.4661 | 1.11× | 0.6335 | 0.4989 | behind | behind |
| interner_100k | 76.6423 | 58.8438 | 1.30× | 10.8833 | 1.8738 | behind | behind |
| bitset_and | 3.2051 | 1.7489 | 1.83× | 0.1617 | 0.1901 | behind | behind |
| map_u64_lookup | 1.4661 | 1.3680 | 1.07× | 1.2875 | 0.9872 | behind | behind |
| map_str_insert | 90.8330 | 63.9110 | 1.42× | 14.7510 | 4.3953 | behind | behind |
| diff_10k | 20.8988 | 14.4974 | 1.44× | 6.7309 | 5.5148 | behind | behind |
| str_push | 8.9479 | 6.7041 | 1.33× | 0.7260 | 1.2726 | behind | behind |
| map_count_words | 38.4825 | 31.6849 | 1.21× | 15.7646 | 14.3895 | behind | behind |
| vec_sort_str | 19.7701 | 14.3733 | 1.38× | 4.0972 | 3.6625 | behind | behind |
| str_join | 132.2952 | 108.8864 | 1.21× | 19.7941 | 23.6754 | behind | behind |
| vec_sort_u64 | 21.4005 | 12.1074 | 1.77× | 4.1844 | 2.0013 | behind | behind |
| bytes_push | 16.7838 | 12.5144 | 1.34× | 4.1166 | 2.3428 | behind | behind |
| map_insert_u64 | 115.5071 | 103.9306 | 1.11× | 131.4396 | 40.1280 | lead | behind |
| vec_index_write | 0.0198 | 0.0305 | 0.65× | 1.5404 | 1.3916 | lead | lead |
| vec_push_pop | 57.5565 | 66.2647 | 0.87× | 25.1120 | 15.1485 | behind | behind |
| vec_push | 34.3577 | 34.0734 | 1.01× | 17.9382 | 3.9927 | behind | behind |
| heapsort | 516.7279 | 490.5145 | 1.05× | 199.2436 | 222.7414 | behind | behind |
| nbody | 1221.0266 | 1208.4993 | 1.01× | 171.7280 | 122.9797 | behind | behind |
| particles | 148.7509 | 179.3922 | 0.83× | 146.0083 | 167.0280 | behind | behind |
| hashmap | 60.4299 | 53.7264 | 1.12× | 26.7008 | 28.3606 | behind | behind |
| ast_enum_fold | 12.3450 | 14.7250 | 0.84× | 8.3892 | 7.9117 | behind | behind |
| closure_hof_chain | 4.6858 | 5.2784 | 0.89× | 2.2824 | 2.4865 | behind | behind |
| fails_propagate | 39.9425 | 25.7705 | 1.55× | 7.5193 | 6.0368 | behind | behind |
| service_dispatch | 17.0177 | 21.6596 | 0.79× | 11.9525 | 13.4859 | behind | behind |
| alloc_churn_mixed | 240.0933 | 208.3115 | 1.15× | 42.1777 | 47.0246 | behind | behind |
| nested_map_vec_mut | 59.9901 | 50.2280 | 1.19× | 10.5457 | 14.1755 | behind | behind |
| bytes_find_any | 25.6013 | 27.7565 | 0.92× | 27.6046 | 24.2644 | behind | behind |
| utf8_validate_16mb | 1.4598 | 1.7874 | 0.82× | 2.1078 | 3.1361 | lead | lead |
| f64_parse_and_fmt | 10.1567 | 11.4563 | 0.89× | 12.0707 | 8.1689 | lead | behind |
| wire_varint_codec | 255.4895 | 172.0762 | 1.48× | 26.6311 | 22.6106 | behind | behind |
| zstd_decompress | 23.8805 | 17.7501 | 1.35× | 8.8883 | 8.0952 | behind | behind |
| sha256_16mb | 21.0647 | 16.6140 | 1.27× | 16.1607 | 16.1609 | behind | behind |
