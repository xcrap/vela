# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at 127e551](https://github.com/xcrap/vela/commit/127e551ee379df005e512781a0ef2e4d6c0a01b8) built all nine suites. The five Vela tool hashes match across every report. Measurements ran serially on a shared Intel Xeon Platinum 8573C with Rust 1.101.0 and Blood 0.0.24.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 11 wins, 6 inconclusive and 10 losses against Rust and 9 wins, 9 inconclusive and 9 losses against Blood. It beat both rivals on `fib`, `lcg`, `hailstone`, `strings`, `modules`, `counts`, `vec_index_write`, `balance`, `tcp`.

The separate 41-workload comparison recorded 7 lower, 0 equal and 34 higher medians against Rust and 5 lower, 0 equal and 36 higher medians against Blood. Vela had lower medians than both rivals for `blake3_16mb`, `vec_index_write`, `sha256_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A lead over both requires the two comparisons to favor Vela on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 7 / 3 / 3 | 6 / 5 / 2 | 6/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 1 / 4 | 1 / 2 / 3 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 7 / 0 / 34 | 5 / 0 / 36 | 3/41 |

## Same-machine comparison with ae10793

This separate experiment alternated builds on the same host for 120 measured pairs per row. Each pair used the same input and checked both answers. The previous and final builds used identical kernel assembly as input to their native linkers. The table shows median CPU time per call or process in milliseconds.

| Workload | ae10793 | 127e551 | Pairs faster | Median reduction | Paired verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| Smooth | 5.941 | 3.726 | 117/120 | 37.3% | win |
| Packets | 4.488 | 3.867 | 93/120 | 13.8% | win |
| Ledger | 15.591 | 15.165 | 67/120 | 2.7% | inconclusive |
| Counter loop | 4.312 | 3.033 | 84/120 | 29.7% | win |

Smooth and Packets improved. The Ledger comparison was inconclusive. The last row isolates a signed counter loop without file reads, parsing or application startup work beyond launching the probe. It is separate from the 27 CPU workloads and the 41 elapsed results.

In the separate three-language kernel run, Smooth measured 3.65 ms for Vela, 3.56 ms for Rust and 3.54 ms for Blood. Both comparisons were inconclusive. Packets remained slower than both. Its Vela median was 7.62 ms, with a middle 50% range of 4.59–9.30 ms, compared with 3.87 ms in the alternating Vela comparison. The runs used different batches and execution orders. A paired gain between Vela versions cannot establish a win against another language.

The [paired measurements](paired/README.md) include all samples, the earlier candidate with a discarded decimal scanner change and instructions to repeat the final comparison.

## Changes since the previous run

On Linux x86-64 the [float emitter](../../../packages/vela/native/x86float.vel) can keep one scalar in an SSE register from one loop iteration to the next. The order and rounding of operations are unchanged. The ordinary translation remains available for jumps into the middle of the loop.

The [small-array path](../../../packages/vela/native/x86arena.vel) reserves space for up to three words at the end of the managed arena. It initializes the header and clears the payload and padding. Reusable holes, a pending split or insufficient space take the usual path. A compare followed by a conditional increment can reuse the processor flags while keeping the original entry for other callers.

The self-hosted compiler shares a checked byte address when a read and write use the same promoted buffer and index. In the `heap` kernel this removes the second bounds check. An explicit mask proves that the stored value fits in one byte. The original check still reports an invalid index.

The x86-64 linker can keep a checked indexed loop in registers. A failed check transfers the register state, flags and stack to the original failure path. For a read followed by a write to the same word, as in `window`, Vela can reuse the address after ruling out changes to the base, index or length.

For a byte stream derived from a wrapping affine recurrence, the x86-64 linker composes the recurrence to calculate four consecutive bytes per group, retaining a full-width state at each group boundary. In `packets` it still writes every byte. The last one to four bytes use the ordinary checked loop. Views and unproven ranges keep the original code. The byte sum uses SSE2 for complete groups of eight after any 64-byte blocks and adds the remaining bytes individually.

In `modules` the term depends on `(seed + i * 7919) & 32767`. The [period planner](../../../packages/vela/native/x86period.vel) proves a period of 32,768 iterations. It computes the contribution of one complete period, multiplies it by the number of cycles in wrapping arithmetic and runs the final partial or complete cycle normally. For exactly 2,000,000 iterations this executes 32,768 + 1,152 loop bodies. Timed rounds vary the count by up to 63. This measures elimination of repeated work. The original loop remains for short ranges, unproven dependencies and observable side effects.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-indexed/README.md) provides context. A ratio above 1 means the current Vela median was lower. The ratios describe these two runs only. All changes in timing, including regressions, appear below.

Vela had lower medians on 25 of 68 rows and higher medians on 43. The previous run recorded eight strict wins against both rivals and two elapsed leads against both.

| Workload | Metric | Previous Vela | Current Vela | Rust | Blood | Previous / current |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Heap | CPU ms | 3.79 | 3.42 | 3.46 | 3.40 | 1.11× |
| Window | CPU ms | 4.94 | 4.29 | 3.43 | 3.30 | 1.15× |
| Packets | CPU ms | 5.40 | 7.62 | 1.80 | 1.78 | 0.71× |
| Strings | CPU ms | 0.98 | 0.90 | 3.83 | 2.50 | 1.09× |
| Mixed allocations | Elapsed ms | 208.31 | 256.68 | 48.63 | 50.05 | 0.81× |
| Particles | Elapsed ms | 179.39 | 182.66 | 157.75 | 167.24 | 0.98× |
| Records | CPU ms | 5.32 | 4.84 | 4.71 | 4.80 | 1.10× |
| Signed arithmetic | CPU ms | 3.16 | 2.74 | 2.98 | 3.02 | 1.15× |
| Hailstone | CPU ms | 2.94 | 2.69 | 4.16 | 3.29 | 1.09× |
| Remainder | CPU ms | 9.97 | 8.74 | 8.13 | 8.19 | 1.14× |
| Module calls | CPU ms | 0.07 | 0.07 | 1.14 | 1.23 | 1.01× |
| Smoothing | CPU ms | 6.53 | 3.65 | 3.56 | 3.54 | 1.79× |
| Word sum | CPU ms | 1.48 | 1.51 | 1.45 | 1.49 | 0.98× |
| N-body | Elapsed ms | 1208.50 | 1144.74 | 150.09 | 111.80 | 1.06× |
| Vector push and pop | Elapsed ms | 66.26 | 52.48 | 26.88 | 12.29 | 1.26× |
| JSON parsing | Elapsed ms | 15.21 | 17.77 | 25.86 | 5.30 | 0.86× |
| UTF-8 | Elapsed ms | 1.79 | 3.09 | 3.08 | 4.77 | 0.58× |
| Tokens | CPU ms | 2.26 | 2.47 | 2.34 | 2.16 | 0.92× |
| Large Tokens | CPU ms | 81.31 | 74.04 | 17.77 | 16.13 | 1.10× |
| Ledger | CPU ms | 13.26 | 13.30 | 6.86 | 6.76 | 1.00× |

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-native-loops/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.6609 | 0.6216 | 1.06× | 3.2253 | 3.2365 | win | win |
| lcg | 0.2292 | 0.2037 | 1.13× | 0.8032 | 0.8119 | win | win |
| remainder | 9.9694 | 8.7377 | 1.14× | 8.1323 | 8.1929 | loss | inconclusive |
| hailstone | 2.9381 | 2.6868 | 1.09× | 4.1594 | 3.2902 | win | win |
| strings | 0.9832 | 0.9008 | 1.09× | 3.8341 | 2.5049 | win | win |
| structs | 5.3152 | 4.8409 | 1.10× | 4.7080 | 4.8024 | inconclusive | inconclusive |
| heap | 3.7863 | 3.4159 | 1.11× | 3.4606 | 3.3971 | inconclusive | inconclusive |
| modules | 0.0710 | 0.0702 | 1.01× | 1.1353 | 1.2322 | win | win |
| signed | 3.1550 | 2.7436 | 1.15× | 2.9836 | 3.0173 | win | inconclusive |
| smooth | 6.5345 | 3.6519 | 1.79× | 3.5626 | 3.5445 | inconclusive | inconclusive |
| window | 4.9449 | 4.2907 | 1.15× | 3.4274 | 3.3041 | loss | loss |
| counts | 2.2209 | 2.0584 | 1.08× | 3.1933 | 4.6302 | win | win |
| packets | 5.4030 | 7.6181 | 0.71× | 1.8046 | 1.7800 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.4834 | 1.5077 | 0.98× | 1.4490 | 1.4912 | inconclusive | inconclusive |
| u64_to_str | 73.8792 | 69.8266 | 1.06× | 134.8260 | 64.6603 | win | loss |
| vec_index_write | 0.0194 | 0.0243 | 0.80× | 1.3760 | 3.1620 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 58.3642 | 62.0272 | 0.94× | 10.1640 | 10.9272 | loss | loss |
| ledger | 13.2566 | 13.3043 | 1.00× | 6.8585 | 6.7620 | loss | loss |
| manifest | 18.6386 | 21.7080 | 0.86× | 3.9339 | 4.9812 | loss | loss |
| balance | 21.5100 | 21.8438 | 0.98× | 24.0581 | 24.0149 | win | win |
| tokens | 2.2581 | 2.4671 | 0.92× | 2.3403 | 2.1626 | inconclusive | inconclusive |
| expenses | 20.6541 | 24.3383 | 0.85× | 21.1467 | 21.4099 | loss | inconclusive |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 81.3120 | 74.0405 | 1.10× | 17.7720 | 16.1345 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.1370 | 1.2075 | 0.94× | 3.5825 | 3.1235 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 12.1820 | 10.8060 | 1.13× | 9.8450 | 12.4170 | inconclusive | inconclusive |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 45.5545 | 37.0060 | 1.23× | 26.9610 | 25.6960 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 58.0220 | 59.2505 | 0.98× | 47.8225 | 46.6165 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.8301 | 3.1138 | 0.59× | 2.6840 | 2.3925 | behind | behind |
| bytes_eq | 0.7977 | 1.1208 | 0.71× | 1.0887 | 1.2846 | behind | lead |
| str_split_lines | 1.7164 | 2.0303 | 0.85× | 1.6304 | 1.9630 | behind | behind |
| u64_to_str | 71.9936 | 77.6169 | 0.93× | 75.2699 | 69.3255 | behind | behind |
| str_to_u64 | 6.3153 | 6.4500 | 0.98× | 5.5526 | 3.1203 | behind | behind |
| hex_encode | 3.4806 | 3.3589 | 1.04× | 0.7305 | 0.4755 | behind | behind |
| hex_decode | 1.4687 | 1.5906 | 0.92× | 1.0409 | 0.5763 | behind | behind |
| json_parse | 15.2083 | 17.7728 | 0.86× | 25.8581 | 5.2993 | lead | behind |
| blake3_16mb | 3.7458 | 4.8509 | 0.77× | 5.9555 | 9.1150 | lead | lead |
| arena_alloc_20k | 1.4661 | 1.9255 | 0.76× | 0.6322 | 0.6276 | behind | behind |
| interner_100k | 58.8438 | 68.9996 | 0.85× | 11.6606 | 2.2658 | behind | behind |
| bitset_and | 1.7489 | 2.5574 | 0.68× | 0.2742 | 0.2496 | behind | behind |
| map_u64_lookup | 1.3680 | 1.3154 | 1.04× | 1.2463 | 1.1357 | behind | behind |
| map_str_insert | 63.9110 | 75.4545 | 0.85× | 15.0489 | 4.9209 | behind | behind |
| diff_10k | 14.4974 | 15.6425 | 0.93× | 7.5469 | 5.1187 | behind | behind |
| str_push | 6.7041 | 7.1799 | 0.93× | 1.0257 | 1.2647 | behind | behind |
| map_count_words | 31.6849 | 33.6012 | 0.94× | 17.6630 | 14.5240 | behind | behind |
| vec_sort_str | 14.3733 | 15.1318 | 0.95× | 4.8685 | 3.9236 | behind | behind |
| str_join | 108.8864 | 113.6987 | 0.96× | 21.4426 | 28.1215 | behind | behind |
| vec_sort_u64 | 12.1074 | 13.7457 | 0.88× | 4.6990 | 1.8469 | behind | behind |
| bytes_push | 12.5144 | 14.5601 | 0.86× | 4.9081 | 2.3871 | behind | behind |
| map_insert_u64 | 103.9306 | 86.2016 | 1.21× | 155.4213 | 39.1910 | lead | behind |
| vec_index_write | 0.0305 | 0.0202 | 1.51× | 1.5170 | 1.4088 | lead | lead |
| vec_push_pop | 66.2647 | 52.4781 | 1.26× | 26.8838 | 12.2935 | behind | behind |
| vec_push | 34.0734 | 39.3908 | 0.87× | 21.1914 | 4.2322 | behind | behind |
| heapsort | 490.5145 | 439.1835 | 1.12× | 164.3824 | 197.5342 | behind | behind |
| nbody | 1208.4993 | 1144.7406 | 1.06× | 150.0898 | 111.7956 | behind | behind |
| particles | 179.3922 | 182.6611 | 0.98× | 157.7541 | 167.2435 | behind | behind |
| hashmap | 53.7264 | 51.4436 | 1.04× | 31.9427 | 39.8074 | behind | behind |
| ast_enum_fold | 14.7250 | 23.1959 | 0.63× | 13.1245 | 10.4706 | behind | behind |
| closure_hof_chain | 5.2784 | 6.9928 | 0.75× | 3.1966 | 2.4892 | behind | behind |
| fails_propagate | 25.7705 | 37.5539 | 0.69× | 9.9799 | 6.4693 | behind | behind |
| service_dispatch | 21.6596 | 24.8719 | 0.87× | 13.9407 | 14.6884 | behind | behind |
| alloc_churn_mixed | 208.3115 | 256.6827 | 0.81× | 48.6333 | 50.0479 | behind | behind |
| nested_map_vec_mut | 50.2280 | 69.2349 | 0.73× | 12.0734 | 15.4408 | behind | behind |
| bytes_find_any | 27.7565 | 32.7351 | 0.85× | 32.8397 | 30.4028 | lead | behind |
| utf8_validate_16mb | 1.7874 | 3.0904 | 0.58× | 3.0750 | 4.7650 | behind | lead |
| f64_parse_and_fmt | 11.4563 | 11.1942 | 1.02× | 13.1524 | 8.7395 | lead | behind |
| wire_varint_codec | 172.0762 | 220.8571 | 0.78× | 32.4942 | 23.1122 | behind | behind |
| zstd_decompress | 17.7501 | 21.0741 | 0.84× | 12.6313 | 10.6500 | behind | behind |
| sha256_16mb | 16.6140 | 19.2381 | 0.86× | 22.7483 | 21.3130 | lead | lead |
