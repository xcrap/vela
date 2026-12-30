# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at 9192449](https://github.com/xcrap/vela/commit/9192449fbfdbf8f23d2cd27b7de859012762c7ba) built all nine suites. The five Vela tool hashes match across every report. Measurements ran serially on a shared Intel Xeon Platinum 8573C with Rust 1.101.0 and Blood 0.0.24.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 10 wins, 8 inconclusive and 9 losses against Rust and 11 wins, 6 inconclusive and 10 losses against Blood. It beat both rivals on `fib`, `lcg`, `hailstone`, `strings`, `modules`, `counts`, `vec_index_write`, `balance`, `tcp`.

The separate 41-workload comparison recorded 6 lower, 0 equal and 35 higher medians against Rust and 6 lower, 0 equal and 35 higher medians against Blood. Vela had lower medians than both rivals for `bytes_eq`, `vec_index_write`, `utf8_validate_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A lead over both requires the two comparisons to favor Vela on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 5 / 2 | 7 / 4 / 2 | 6/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 1 / 4 | 1 / 0 / 5 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 6 / 0 / 35 | 6 / 0 / 35 | 3/41 |

## What changed in 9192449

The Linux x86-64 [memory emitter](../../../packages/vela/native/x86memory.vel) addresses 64-bit stack slots directly. For a pair of words, both transfers use the original stack pointer before any update. Other addressing modes keep their existing translation.

The [byte-sum emitter](../../../packages/vela/native/x86bytes.vel) handles a partial group after at least one complete eight-byte group by reading the final eight bytes of the span and shifting away the bytes already counted. A tail shorter than eight bytes at entry uses individual loads. Empty inputs skip the loads. In `packets`, every valid packet still contributes its sensor ID and the sum of its 31 readings. Short packets and reserved IDs take the original error paths.

In a [four-build comparison](paired/README.md) with all participants in each round pinned to the same CPU, Packets took 3.232 ms with both changes and 3.387 ms with the previous build. The combined build used 4.5% less median thread CPU time and was faster in 154 of 240 rounds. Neither change met the 3% threshold alone. An earlier unpinned test of 120 pairs found a 2.5% reduction and was inconclusive. The repeated-call test varied across sessions.

These comparisons measure two versions of Vela. In the standard three-language run, median Packets CPU time was 4.172 ms for Vela, 1.725 ms for Rust and 1.754 ms for Blood. The middle half of Vela samples spanned 2.976 to 8.111 ms. Vela lost both comparisons.

## How to read the comparisons

In `modules` the term depends on `(seed + i * 7919) & 32767`. The [period planner](../../../packages/vela/native/x86period.vel) proves a period of 32,768 iterations. It computes the contribution of one complete period, multiplies it by the number of cycles in wrapping arithmetic and runs the final partial or complete cycle normally. For exactly 2,000,000 iterations this executes 32,768 + 1,152 loop bodies. Timed rounds vary the count by up to 63. This measures elimination of repeated work. The original loop remains for short ranges, unproven dependencies and observable side effects.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-native-loops/README.md) provides context. A ratio above 1 means the current Vela median was lower. The ratios describe these two runs only. All changes in timing, including regressions, appear below.

Compared with the previous run, Vela had lower medians on 63 of 68 rows and higher medians on five. Rust also had lower medians on 63 rows and Blood on 61. The shared host ran most workloads faster across all three languages. Use the paired tests above to estimate the effect of the compiler changes. Both full runs recorded nine strict wins and three elapsed leads over both rivals.

In the elapsed comparison, UTF-8 validation took 1.243 ms in Vela, 1.596 ms in Rust and 1.646 ms in Blood. Particles took 124.074 ms in Vela, between Rust at 119.334 ms and Blood at 127.945 ms. These are single-run results. In the strict application suite, Ledger and large Tokens still lost to both rivals.

| Workload | Metric | Previous Vela | Current Vela | Rust | Blood | Previous / current |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Heap | CPU ms | 3.42 | 3.38 | 3.31 | 3.24 | 1.01× |
| Window | CPU ms | 4.29 | 3.91 | 3.14 | 3.15 | 1.10× |
| Packets | CPU ms | 7.62 | 4.17 | 1.72 | 1.75 | 1.83× |
| Strings | CPU ms | 0.90 | 0.90 | 3.69 | 2.49 | 1.00× |
| Mixed allocations | Elapsed ms | 256.68 | 207.08 | 32.23 | 36.95 | 1.24× |
| Particles | Elapsed ms | 182.66 | 124.07 | 119.33 | 127.94 | 1.47× |
| Records | CPU ms | 4.84 | 4.54 | 4.58 | 4.64 | 1.07× |
| Signed arithmetic | CPU ms | 2.74 | 2.69 | 2.83 | 2.93 | 1.02× |
| Hailstone | CPU ms | 2.69 | 2.43 | 3.93 | 2.88 | 1.11× |
| Remainder | CPU ms | 8.74 | 8.24 | 7.84 | 7.57 | 1.06× |
| Module calls | CPU ms | 0.07 | 0.07 | 1.14 | 1.13 | 1.02× |
| Smoothing | CPU ms | 3.65 | 3.55 | 3.46 | 3.46 | 1.03× |
| Word sum | CPU ms | 1.51 | 1.64 | 1.53 | 1.57 | 0.92× |
| N-body | Elapsed ms | 1144.74 | 946.88 | 139.42 | 96.69 | 1.21× |
| Vector push and pop | Elapsed ms | 52.48 | 50.66 | 21.15 | 7.98 | 1.04× |
| JSON parsing | Elapsed ms | 17.77 | 15.06 | 20.41 | 4.11 | 1.18× |
| UTF-8 | Elapsed ms | 3.09 | 1.24 | 1.60 | 1.65 | 2.49× |
| Tokens | CPU ms | 2.47 | 2.12 | 2.13 | 1.90 | 1.16× |
| Large Tokens | CPU ms | 74.04 | 61.74 | 16.44 | 14.37 | 1.20× |
| Ledger | CPU ms | 13.30 | 12.33 | 6.46 | 6.32 | 1.08× |

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-packets/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.6216 | 0.5868 | 1.06× | 3.0070 | 3.0774 | win | win |
| lcg | 0.2037 | 0.1921 | 1.06× | 0.7736 | 0.7539 | win | win |
| remainder | 8.7377 | 8.2393 | 1.06× | 7.8408 | 7.5666 | inconclusive | inconclusive |
| hailstone | 2.6868 | 2.4275 | 1.11× | 3.9259 | 2.8812 | win | win |
| strings | 0.9008 | 0.8977 | 1.00× | 3.6898 | 2.4935 | win | win |
| structs | 4.8409 | 4.5448 | 1.07× | 4.5814 | 4.6388 | inconclusive | inconclusive |
| heap | 3.4159 | 3.3795 | 1.01× | 3.3095 | 3.2386 | inconclusive | inconclusive |
| modules | 0.0702 | 0.0688 | 1.02× | 1.1450 | 1.1269 | win | win |
| signed | 2.7436 | 2.6866 | 1.02× | 2.8297 | 2.9323 | inconclusive | win |
| smooth | 3.6519 | 3.5519 | 1.03× | 3.4606 | 3.4600 | inconclusive | inconclusive |
| window | 4.2907 | 3.9064 | 1.10× | 3.1423 | 3.1450 | loss | loss |
| counts | 2.0584 | 1.9525 | 1.05× | 3.1899 | 4.3507 | win | win |
| packets | 7.6181 | 4.1722 | 1.83× | 1.7246 | 1.7538 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.5077 | 1.6416 | 0.92× | 1.5344 | 1.5696 | inconclusive | inconclusive |
| u64_to_str | 69.8266 | 66.7501 | 1.05× | 135.5221 | 67.1258 | win | inconclusive |
| vec_index_write | 0.0243 | 0.0188 | 1.29× | 1.4534 | 3.2628 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 62.0272 | 55.5181 | 1.12× | 9.5005 | 9.4196 | loss | loss |
| ledger | 13.3043 | 12.3281 | 1.08× | 6.4552 | 6.3158 | loss | loss |
| manifest | 21.7080 | 17.0166 | 1.28× | 3.3616 | 3.5754 | loss | loss |
| balance | 21.8438 | 19.0879 | 1.14× | 21.9273 | 21.3071 | win | win |
| tokens | 2.4671 | 2.1220 | 1.16× | 2.1251 | 1.8975 | inconclusive | loss |
| expenses | 24.3383 | 19.9681 | 1.22× | 17.5112 | 16.8446 | loss | loss |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 74.0405 | 61.7420 | 1.20× | 16.4425 | 14.3730 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.2075 | 1.0425 | 1.16× | 2.9325 | 2.7045 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 10.8060 | 8.8600 | 1.22× | 8.2370 | 11.1285 | inconclusive | win |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 37.0060 | 34.4345 | 1.07× | 24.7135 | 24.5500 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 59.2505 | 41.2590 | 1.44× | 31.0880 | 33.3305 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 3.1138 | 1.6900 | 1.84× | 1.5614 | 1.6579 | behind | behind |
| bytes_eq | 1.1208 | 0.6872 | 1.63× | 0.7444 | 0.6875 | lead | lead |
| str_split_lines | 2.0303 | 1.5581 | 1.30× | 1.5962 | 1.5166 | lead | behind |
| u64_to_str | 77.6169 | 63.9268 | 1.21× | 61.2547 | 65.1181 | behind | lead |
| str_to_u64 | 6.4500 | 5.6418 | 1.14× | 4.7827 | 2.5442 | behind | behind |
| hex_encode | 3.3589 | 2.5658 | 1.31× | 0.7221 | 0.4513 | behind | behind |
| hex_decode | 1.5906 | 1.3251 | 1.20× | 0.9461 | 0.4850 | behind | behind |
| json_parse | 17.7728 | 15.0637 | 1.18× | 20.4059 | 4.1124 | lead | behind |
| blake3_16mb | 4.8509 | 3.5161 | 1.38× | 3.4147 | 5.5239 | behind | lead |
| arena_alloc_20k | 1.9255 | 1.3113 | 1.47× | 0.6178 | 0.5108 | behind | behind |
| interner_100k | 68.9996 | 59.7297 | 1.16× | 9.9384 | 1.7826 | behind | behind |
| bitset_and | 2.5574 | 2.4595 | 1.04× | 0.2112 | 0.1745 | behind | behind |
| map_u64_lookup | 1.3154 | 1.2593 | 1.04× | 1.1541 | 0.8007 | behind | behind |
| map_str_insert | 75.4545 | 65.2221 | 1.16× | 13.6666 | 4.9566 | behind | behind |
| diff_10k | 15.6425 | 18.5303 | 0.84× | 6.2020 | 4.5620 | behind | behind |
| str_push | 7.1799 | 6.5940 | 1.09× | 0.7207 | 1.1225 | behind | behind |
| map_count_words | 33.6012 | 33.1427 | 1.01× | 17.1282 | 16.7323 | behind | behind |
| vec_sort_str | 15.1318 | 15.2383 | 0.99× | 6.3086 | 3.8624 | behind | behind |
| str_join | 113.6987 | 93.5746 | 1.22× | 20.7045 | 25.4098 | behind | behind |
| vec_sort_u64 | 13.7457 | 11.4248 | 1.20× | 4.6273 | 2.0061 | behind | behind |
| bytes_push | 14.5601 | 12.8375 | 1.13× | 4.0470 | 2.5177 | behind | behind |
| map_insert_u64 | 86.2016 | 92.8153 | 0.93× | 123.8691 | 38.3105 | lead | behind |
| vec_index_write | 0.0202 | 0.0634 | 0.32× | 1.3216 | 1.3328 | lead | lead |
| vec_push_pop | 52.4781 | 50.6625 | 1.04× | 21.1540 | 7.9845 | behind | behind |
| vec_push | 39.3908 | 28.2583 | 1.39× | 18.6607 | 4.1276 | behind | behind |
| heapsort | 439.1835 | 384.6809 | 1.14× | 141.1957 | 180.1401 | behind | behind |
| nbody | 1144.7406 | 946.8754 | 1.21× | 139.4205 | 96.6935 | behind | behind |
| particles | 182.6611 | 124.0741 | 1.47× | 119.3343 | 127.9447 | behind | lead |
| hashmap | 51.4436 | 34.6805 | 1.48× | 21.3169 | 18.6652 | behind | behind |
| ast_enum_fold | 23.1959 | 10.8734 | 2.13× | 6.0113 | 5.7099 | behind | behind |
| closure_hof_chain | 6.9928 | 3.9924 | 1.75× | 1.4979 | 1.5473 | behind | behind |
| fails_propagate | 37.5539 | 13.2439 | 2.84× | 5.6522 | 4.4123 | behind | behind |
| service_dispatch | 24.8719 | 15.4043 | 1.61× | 8.8662 | 9.3233 | behind | behind |
| alloc_churn_mixed | 256.6827 | 207.0751 | 1.24× | 32.2327 | 36.9471 | behind | behind |
| nested_map_vec_mut | 69.2349 | 37.4232 | 1.85× | 8.0685 | 11.2553 | behind | behind |
| bytes_find_any | 32.7351 | 22.9142 | 1.43× | 21.2755 | 17.3055 | behind | behind |
| utf8_validate_16mb | 3.0904 | 1.2426 | 2.49× | 1.5958 | 1.6463 | lead | lead |
| f64_parse_and_fmt | 11.1942 | 8.4184 | 1.33× | 8.3315 | 6.1818 | behind | behind |
| wire_varint_codec | 220.8571 | 124.6761 | 1.77× | 21.3120 | 18.3657 | behind | behind |
| zstd_decompress | 21.0741 | 9.9611 | 2.12× | 5.9933 | 5.7826 | behind | behind |
| sha256_16mb | 19.2381 | 13.0724 | 1.47× | 12.7919 | 12.6939 | behind | behind |
