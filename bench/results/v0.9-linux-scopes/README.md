# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at a175d03](https://github.com/xcrap/vela/commit/a175d03626c0f52be39d5468742db07edc0f1c5f) built all nine suites. The five Vela tool hashes match across every report. Measurements ran serially on a shared Intel Xeon Platinum 8573C with Rust 1.101.0 and Blood 0.0.24.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 12 wins, 10 inconclusive and 5 losses against Rust and 12 wins, 11 inconclusive and 4 losses against Blood. It beat both rivals on `fib`, `lcg`, `hailstone`, `strings`, `modules`, `counts`, `vec_index_write`, `balance`, `tokens`, `tcp`.

The separate 41-workload comparison recorded 11 lower, 0 equal and 30 higher medians against Rust and 7 lower, 0 equal and 34 higher medians against Blood. Vela had lower medians than both rivals for `str_split_lines`, `map_u64_lookup`, `vec_index_write`, `utf8_validate_16mb`, `sha256_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A lead over both requires the two comparisons to favor Vela on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 5 / 2 | 7 / 5 / 1 | 6/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 3 / 1 / 2 | 2 / 2 / 2 | 2/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 11 / 0 / 30 | 7 / 0 / 34 | 5/41 |

## Five rounds of optimization

1. The allocator keeps a cached large hole available when a smaller allocation can use an exact-size bin or the tail. String dictionaries allocate ordered entries in growing batches of at most 64. On x86-64, scalar frame transfers use direct addressing and floating-point chains omit redundant register copies.

2. The x86-64 linker shortens the address setup for checked indexed reads. It recognizes the managed two-block vector layout and attempts a single tail reservation. Word-map reads, writes and interning use a native probe, with ordinary allocation and growth on a miss.

3. Counted word-vector appends of a seed XOR an index times a constant can compute successive products with wrapping additions. The final scalar push remains. Floating-point expressions can read frame operands directly. Short string writes and interning share the bounded dictionary probe.

4. The linker packs eight byte appends when the mask and offset prove the result fits. It also emits direct ordered map reads and a checked scalar division path that still sends both signs of zero to the original helper.

5. Sequential appends with a full-byte mask can store 16 bytes at once. The floating-point emitter forwards a saved operand across a checked indexed read while preserving the original store, bounds failure and stack state. A string write that missed the entry hint can continue at the full probe.

The [paired trials](paired/README.md) compare before and after builds on the same core with alternating order. They use the full inputs and check the output of each invocation. Across ten pairs per workload, median process CPU time fell 23.1% for N-body, 44.7% for mixed allocations, 39.0% for integer map inserts and 55.6% for byte pushes. The newer build used less CPU in all ten pairs for each of these four workloads. In the separate elapsed comparison, Rust and Blood both finished N-body and mixed allocations faster than Vela.

## How to read the comparisons

In `modules` the term depends on `(seed + i * 7919) & 32767`. The [period planner](../../../packages/vela/native/x86period.vel) proves a period of 32,768 iterations. It computes the contribution of one complete period, multiplies it by the number of cycles in wrapping arithmetic and runs the final partial or complete cycle normally. For exactly 2,000,000 iterations this executes 32,768 + 1,152 loop bodies. Timed rounds vary the count by up to 63. This measures elimination of repeated work. The original loop remains for short ranges, unproven dependencies and observable side effects.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-five-rounds/README.md) provides context. A ratio above 1 means the current Vela median was lower. The ratios describe these two runs only. All changes in timing, including regressions, appear below.

Vela had lower medians on 58 of 68 rows and higher medians on 10. The previous run recorded nine strict wins against both rivals and three elapsed leads against both. Shared host load affects these comparisons. Only the separate paired runs controlled which Vela build went first.

| Workload | Metric | Previous Vela | Current Vela | Rust | Blood | Previous / current |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Heap | CPU ms | 3.86 | 3.28 | 3.22 | 3.17 | 1.18× |
| Window | CPU ms | 4.62 | 4.27 | 3.20 | 3.23 | 1.08× |
| Packets | CPU ms | 2.47 | 1.85 | 1.71 | 1.67 | 1.34× |
| Strings | CPU ms | 1.01 | 0.86 | 3.58 | 2.41 | 1.18× |
| Mixed allocations | Elapsed ms | 222.11 | 136.23 | 34.49 | 40.12 | 1.63× |
| Particles | Elapsed ms | 137.81 | 146.70 | 132.88 | 159.78 | 0.94× |
| Records | CPU ms | 4.97 | 4.61 | 4.65 | 4.72 | 1.08× |
| Signed arithmetic | CPU ms | 2.96 | 2.75 | 2.93 | 2.97 | 1.07× |
| Hailstone | CPU ms | 3.08 | 2.47 | 3.98 | 2.99 | 1.25× |
| Remainder | CPU ms | 10.27 | 8.37 | 7.43 | 7.62 | 1.23× |
| Module calls | CPU ms | 0.08 | 0.07 | 1.13 | 1.15 | 1.07× |
| Smoothing | CPU ms | 3.96 | 3.57 | 3.45 | 3.49 | 1.11× |
| Word sum | CPU ms | 1.65 | 1.60 | 1.49 | 1.48 | 1.03× |
| N-body | Elapsed ms | 1085.32 | 755.52 | 150.57 | 107.97 | 1.44× |
| Vector push and pop | Elapsed ms | 38.83 | 29.58 | 25.29 | 11.57 | 1.31× |
| JSON parsing | Elapsed ms | 13.44 | 15.41 | 23.99 | 4.77 | 0.87× |
| UTF-8 | Elapsed ms | 2.01 | 1.67 | 1.69 | 1.71 | 1.20× |
| Tokens | CPU ms | 0.82 | 0.81 | 2.38 | 2.24 | 1.01× |
| Large Tokens | CPU ms | 18.10 | 16.60 | 15.65 | 14.68 | 1.09× |
| Ledger | CPU ms | 5.61 | 5.37 | 6.29 | 6.15 | 1.04× |

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-scopes/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.6908 | 0.5759 | 1.20× | 3.0734 | 3.1884 | win | win |
| lcg | 0.2284 | 0.1919 | 1.19× | 0.7478 | 0.7362 | win | win |
| remainder | 10.2745 | 8.3708 | 1.23× | 7.4296 | 7.6235 | loss | inconclusive |
| hailstone | 3.0806 | 2.4658 | 1.25× | 3.9771 | 2.9871 | win | win |
| strings | 1.0150 | 0.8574 | 1.18× | 3.5764 | 2.4109 | win | win |
| structs | 4.9671 | 4.6097 | 1.08× | 4.6545 | 4.7239 | inconclusive | inconclusive |
| heap | 3.8649 | 3.2829 | 1.18× | 3.2206 | 3.1671 | inconclusive | inconclusive |
| modules | 0.0762 | 0.0712 | 1.07× | 1.1277 | 1.1460 | win | win |
| signed | 2.9572 | 2.7528 | 1.07× | 2.9255 | 2.9716 | inconclusive | win |
| smooth | 3.9560 | 3.5743 | 1.11× | 3.4539 | 3.4857 | inconclusive | inconclusive |
| window | 4.6221 | 4.2680 | 1.08× | 3.2041 | 3.2257 | loss | loss |
| counts | 2.3862 | 1.9612 | 1.22× | 3.2015 | 4.2064 | win | win |
| packets | 2.4665 | 1.8473 | 1.34× | 1.7106 | 1.6730 | inconclusive | inconclusive |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.6537 | 1.5999 | 1.03× | 1.4859 | 1.4824 | inconclusive | inconclusive |
| u64_to_str | 73.3970 | 65.5835 | 1.12× | 132.6414 | 65.1462 | win | inconclusive |
| vec_index_write | 0.0238 | 0.0160 | 1.49× | 1.3485 | 3.1668 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 38.5911 | 35.9775 | 1.07× | 10.3760 | 9.9292 | loss | loss |
| ledger | 5.6064 | 5.3657 | 1.04× | 6.2943 | 6.1529 | win | inconclusive |
| manifest | 15.1891 | 16.2040 | 0.94× | 4.0917 | 4.9411 | loss | loss |
| balance | 24.7475 | 20.5178 | 1.21× | 24.0834 | 23.9902 | win | win |
| tokens | 0.8236 | 0.8127 | 1.01× | 2.3824 | 2.2386 | win | win |
| expenses | 22.4118 | 25.6966 | 0.87× | 25.4922 | 22.0614 | inconclusive | inconclusive |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 18.1000 | 16.6040 | 1.09× | 15.6455 | 14.6815 | inconclusive | inconclusive |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.2175 | 1.0575 | 1.15× | 3.1780 | 2.8805 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 9.6820 | 9.2375 | 1.05× | 8.9815 | 13.1045 | inconclusive | win |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 23.9435 | 22.6940 | 1.06× | 16.3715 | 16.3670 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 34.6360 | 32.3360 | 1.07× | 27.8940 | 31.6710 | inconclusive | inconclusive |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.9305 | 1.7412 | 1.11× | 1.7651 | 1.6804 | lead | behind |
| bytes_eq | 1.0658 | 1.2151 | 0.88× | 0.7869 | 0.8540 | behind | behind |
| str_split_lines | 2.5004 | 1.4887 | 1.68× | 1.6749 | 1.5422 | lead | lead |
| u64_to_str | 79.0585 | 73.2232 | 1.08× | 71.6641 | 72.9479 | behind | behind |
| str_to_u64 | 5.9972 | 5.8835 | 1.02× | 5.9560 | 2.4915 | lead | behind |
| hex_encode | 2.7256 | 2.9592 | 0.92× | 0.6486 | 0.5552 | behind | behind |
| hex_decode | 1.6601 | 1.6608 | 1.00× | 0.9865 | 0.5716 | behind | behind |
| json_parse | 13.4367 | 15.4065 | 0.87× | 23.9892 | 4.7675 | lead | behind |
| blake3_16mb | 4.1909 | 3.8600 | 1.09× | 3.5496 | 5.2526 | behind | lead |
| arena_alloc_20k | 1.5247 | 1.3547 | 1.13× | 0.6265 | 0.5082 | behind | behind |
| interner_100k | 69.1726 | 6.8570 | 10.09× | 10.7071 | 1.7544 | lead | behind |
| bitset_and | 1.8562 | 1.5693 | 1.18× | 0.1918 | 0.2177 | behind | behind |
| map_u64_lookup | 1.4427 | 0.7100 | 2.03× | 1.3041 | 0.8987 | lead | lead |
| map_str_insert | 84.9799 | 13.7705 | 6.17× | 14.4838 | 5.1414 | lead | behind |
| diff_10k | 17.2278 | 12.6805 | 1.36× | 6.8743 | 5.9840 | behind | behind |
| str_push | 7.2076 | 7.3917 | 0.98× | 0.8071 | 1.3232 | behind | behind |
| map_count_words | 30.5838 | 28.6109 | 1.07× | 17.7801 | 16.5610 | behind | behind |
| vec_sort_str | 13.7510 | 13.2471 | 1.04× | 5.9957 | 3.8560 | behind | behind |
| str_join | 93.0179 | 108.6187 | 0.86× | 22.6786 | 25.8241 | behind | behind |
| vec_sort_u64 | 14.1863 | 16.1274 | 0.88× | 4.1805 | 1.7348 | behind | behind |
| bytes_push | 15.2968 | 4.1379 | 3.70× | 3.9301 | 2.5825 | behind | behind |
| map_insert_u64 | 116.6650 | 61.2938 | 1.90× | 144.4736 | 39.5966 | lead | behind |
| vec_index_write | 0.0400 | 0.0193 | 2.07× | 1.3350 | 1.3573 | lead | lead |
| vec_push_pop | 38.8302 | 29.5777 | 1.31× | 25.2857 | 11.5697 | behind | behind |
| vec_push | 23.8402 | 23.3552 | 1.02× | 20.1722 | 3.6271 | behind | behind |
| heapsort | 469.3863 | 388.9014 | 1.21× | 162.7599 | 220.3007 | behind | behind |
| nbody | 1085.3164 | 755.5207 | 1.44× | 150.5740 | 107.9721 | behind | behind |
| particles | 137.8051 | 146.7024 | 0.94× | 132.8756 | 159.7842 | behind | lead |
| hashmap | 41.0016 | 40.9508 | 1.00× | 23.8408 | 21.9034 | behind | behind |
| ast_enum_fold | 11.9409 | 11.2372 | 1.06× | 6.5288 | 6.2379 | behind | behind |
| closure_hof_chain | 4.2099 | 3.5638 | 1.18× | 1.8386 | 1.7510 | behind | behind |
| fails_propagate | 15.8760 | 14.0022 | 1.13× | 5.6608 | 4.5519 | behind | behind |
| service_dispatch | 17.2723 | 16.7261 | 1.03× | 9.8907 | 9.8598 | behind | behind |
| alloc_churn_mixed | 222.1125 | 136.2308 | 1.63× | 34.4874 | 40.1177 | behind | behind |
| nested_map_vec_mut | 38.7698 | 34.8223 | 1.11× | 8.6276 | 12.4266 | behind | behind |
| bytes_find_any | 31.9607 | 24.3822 | 1.31× | 23.5036 | 19.4238 | behind | behind |
| utf8_validate_16mb | 2.0050 | 1.6716 | 1.20× | 1.6877 | 1.7143 | lead | lead |
| f64_parse_and_fmt | 10.2246 | 8.8899 | 1.15× | 8.7238 | 6.8164 | behind | behind |
| wire_varint_codec | 134.1877 | 133.3100 | 1.01× | 21.2016 | 17.8078 | behind | behind |
| zstd_decompress | 11.2562 | 9.8491 | 1.14× | 7.3137 | 7.0572 | behind | behind |
| sha256_16mb | 17.9697 | 13.6928 | 1.31× | 15.9318 | 15.2593 | lead | lead |
