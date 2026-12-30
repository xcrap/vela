# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at 3465dac](https://github.com/xcrap/vela/commit/3465dac29c6a54fb20286cd80b7f63ff88ee1fcb) built all nine suites. The five Vela tool hashes match across every report. Measurements ran serially on a shared Intel Xeon Platinum 8573C with Rust 1.101.0 and Blood 0.0.24.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 12 wins, 9 inconclusive and 6 losses against Rust and 11 wins, 9 inconclusive and 7 losses against Blood. It beat both rivals on `fib`, `lcg`, `strings`, `modules`, `counts`, `vec_index_write`, `ledger`, `tokens`, `tcp`.

The separate 41-workload comparison recorded 8 lower, 0 equal and 33 higher medians against Rust and 4 lower, 0 equal and 37 higher medians against Blood. Vela had lower medians than both rivals for `vec_index_write`, `particles`, `utf8_validate_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A lead over both requires the two comparisons to favor Vela on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 5 / 2 | 6 / 5 / 2 | 5/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 3 / 1 / 2 | 2 / 2 / 2 | 2/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 8 / 0 / 33 | 4 / 0 / 37 | 3/41 |

## Five rounds of optimization

1. The portable JSON reader can reuse a checked row layout. It compares all prefix bytes, validates every value and reparses the entire row when the layout changes. The x86-64 linker recognizes a checked, untagged eight-byte read and leaves the original call available for other inputs.

2. The collector skips the uninitialized tail of the global blob table. The linker combines an address calculation and its indexed load. The signed decimal scanner can combine four validated digits at once.

3. Certain loops that append successive indices to a word vector or sum popped words can now use SSE2 while space or values remain. The original loop handles growth, traps and the final iteration. Popped words are cleared. In a separate comparison between d968ccc and c20d9a9, median elapsed time fell from 42.34 to 24.05 ms for `vec_push` and from 48.59 to 25.13 ms for `vec_push_pop`. The two builds also differ by the second round of changes.

4. Large affine byte fills can use eight AVX2 lanes when the CPU and operating system support them. The generator advances the state at full width. Checked byte reads can bypass the helper call on plain buffers. The allocator clears whole chunks of recycled storage in bulk before running the original tail.

5. Plain JSON strings can be scanned in groups of eight bytes. The general parser still handles escapes, short tails and malformed strings. The linker removes a stack reload from common argument setup sequences. The signed decimal reader can consume up to eight digits before entering its checked scalar loop. Short tails retain the original length checks.

The [paired trials](paired/README.md) include all development samples and two end-to-end comparisons. The programs, inputs, answer checks and performance thresholds stayed the same.

Packets ran in isolation for the paired trials. The strict kernel suite interleaves all 13 workloads and calibrates the batch size for each language. The allocator tries early reuse only for one matching mapping when the arena holds at most 256 KiB. These two procedures can exercise different allocation paths. Only the strict suite supplies the verdicts against Rust and Blood.

## How to read the comparisons

In `modules` the term depends on `(seed + i * 7919) & 32767`. The [period planner](../../../packages/vela/native/x86period.vel) proves a period of 32,768 iterations. It computes the contribution of one complete period, multiplies it by the number of cycles in wrapping arithmetic and runs the final partial or complete cycle normally. For exactly 2,000,000 iterations this executes 32,768 + 1,152 loop bodies. Timed rounds vary the count by up to 63. This measures elimination of repeated work. The original loop remains for short ranges, unproven dependencies and observable side effects.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-allocator/README.md) provides context. A ratio above 1 means the current Vela median was lower. The ratios describe these two runs only. All changes in timing, including regressions, appear below.

Vela had lower medians on 44 of 68 rows and higher medians on 24. The previous run recorded nine strict wins against both rivals and two elapsed leads against both. Shared host load affects these comparisons. Only the separate paired runs controlled which Vela build went first.

| Workload | Metric | Previous Vela | Current Vela | Rust | Blood | Previous / current |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Heap | CPU ms | 3.66 | 3.86 | 3.63 | 3.50 | 0.95× |
| Window | CPU ms | 4.39 | 4.62 | 3.38 | 3.52 | 0.95× |
| Packets | CPU ms | 2.64 | 2.47 | 2.05 | 1.93 | 1.07× |
| Strings | CPU ms | 0.94 | 1.01 | 4.14 | 2.90 | 0.93× |
| Mixed allocations | Elapsed ms | 188.71 | 222.11 | 39.37 | 44.59 | 0.85× |
| Particles | Elapsed ms | 149.26 | 137.81 | 138.15 | 164.32 | 1.08× |
| Records | CPU ms | 5.36 | 4.97 | 5.20 | 5.30 | 1.08× |
| Signed arithmetic | CPU ms | 3.27 | 2.96 | 3.27 | 3.30 | 1.10× |
| Hailstone | CPU ms | 2.73 | 3.08 | 4.61 | 3.51 | 0.89× |
| Remainder | CPU ms | 9.62 | 10.27 | 8.86 | 9.25 | 0.94× |
| Module calls | CPU ms | 0.08 | 0.08 | 1.24 | 1.35 | 1.02× |
| Smoothing | CPU ms | 4.12 | 3.96 | 4.26 | 4.15 | 1.04× |
| Word sum | CPU ms | 1.50 | 1.65 | 1.62 | 1.76 | 0.91× |
| N-body | Elapsed ms | 1171.37 | 1085.32 | 171.79 | 122.34 | 1.08× |
| Vector push and pop | Elapsed ms | 72.09 | 38.83 | 27.43 | 10.73 | 1.86× |
| JSON parsing | Elapsed ms | 19.00 | 13.44 | 22.58 | 4.79 | 1.41× |
| UTF-8 | Elapsed ms | 1.57 | 2.01 | 2.76 | 2.17 | 0.78× |
| Tokens | CPU ms | 1.22 | 0.82 | 2.44 | 2.32 | 1.48× |
| Large Tokens | CPU ms | 27.96 | 18.10 | 16.94 | 16.38 | 1.54× |
| Ledger | CPU ms | 7.69 | 5.61 | 6.68 | 7.01 | 1.37× |

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-five-rounds/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.6230 | 0.6908 | 0.90× | 3.7922 | 3.5132 | win | win |
| lcg | 0.2016 | 0.2284 | 0.88× | 0.9044 | 0.8564 | win | win |
| remainder | 9.6181 | 10.2745 | 0.94× | 8.8631 | 9.2474 | loss | loss |
| hailstone | 2.7325 | 3.0806 | 0.89× | 4.6130 | 3.5051 | win | inconclusive |
| strings | 0.9409 | 1.0150 | 0.93× | 4.1382 | 2.9027 | win | win |
| structs | 5.3593 | 4.9671 | 1.08× | 5.2046 | 5.2956 | inconclusive | inconclusive |
| heap | 3.6562 | 3.8649 | 0.95× | 3.6340 | 3.5046 | inconclusive | inconclusive |
| modules | 0.0779 | 0.0762 | 1.02× | 1.2351 | 1.3500 | win | win |
| signed | 3.2653 | 2.9572 | 1.10× | 3.2666 | 3.2953 | inconclusive | win |
| smooth | 4.1199 | 3.9560 | 1.04× | 4.2573 | 4.1493 | inconclusive | inconclusive |
| window | 4.3880 | 4.6221 | 0.95× | 3.3787 | 3.5216 | loss | loss |
| counts | 2.2941 | 2.3862 | 0.96× | 3.7602 | 4.6749 | win | win |
| packets | 2.6432 | 2.4665 | 1.07× | 2.0526 | 1.9314 | inconclusive | inconclusive |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.5035 | 1.6537 | 0.91× | 1.6206 | 1.7619 | inconclusive | inconclusive |
| u64_to_str | 72.5433 | 73.3970 | 0.99× | 154.7434 | 71.0668 | win | inconclusive |
| vec_index_write | 0.0274 | 0.0238 | 1.15× | 1.5739 | 3.4246 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 56.2891 | 38.5911 | 1.46× | 10.5518 | 11.1844 | loss | loss |
| ledger | 7.6873 | 5.6064 | 1.37× | 6.6782 | 7.0093 | win | win |
| manifest | 15.9333 | 15.1891 | 1.05× | 3.9354 | 4.3567 | loss | loss |
| balance | 22.4547 | 24.7475 | 0.91× | 31.8777 | 31.2997 | win | inconclusive |
| tokens | 1.2209 | 0.8236 | 1.48× | 2.4365 | 2.3196 | win | win |
| expenses | 23.6579 | 22.4118 | 1.06× | 21.9137 | 20.5512 | inconclusive | inconclusive |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 27.9565 | 18.1000 | 1.54× | 16.9370 | 16.3795 | inconclusive | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.4055 | 1.2175 | 1.15× | 3.3870 | 3.5405 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 9.4260 | 9.6820 | 0.97× | 9.7720 | 11.9355 | inconclusive | win |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 32.8105 | 23.9435 | 1.37× | 18.3700 | 18.1525 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 42.8615 | 34.6360 | 1.24× | 31.1565 | 31.1730 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 2.7662 | 1.9305 | 1.43× | 1.9388 | 1.8697 | lead | behind |
| bytes_eq | 1.7322 | 1.0658 | 1.63× | 0.7807 | 0.8240 | behind | behind |
| str_split_lines | 2.5525 | 2.5004 | 1.02× | 1.5043 | 1.9702 | behind | behind |
| u64_to_str | 95.9046 | 79.0585 | 1.21× | 84.9337 | 67.4151 | lead | behind |
| str_to_u64 | 6.9657 | 5.9972 | 1.16× | 5.3031 | 2.4282 | behind | behind |
| hex_encode | 3.0511 | 2.7256 | 1.12× | 1.4043 | 0.4212 | behind | behind |
| hex_decode | 2.0081 | 1.6601 | 1.21× | 1.0755 | 0.6395 | behind | behind |
| json_parse | 18.9960 | 13.4367 | 1.41× | 22.5829 | 4.7945 | lead | behind |
| blake3_16mb | 4.9593 | 4.1909 | 1.18× | 3.8901 | 6.1929 | behind | lead |
| arena_alloc_20k | 1.6452 | 1.5247 | 1.08× | 0.5503 | 0.5098 | behind | behind |
| interner_100k | 70.2649 | 69.1726 | 1.02× | 13.1808 | 2.2818 | behind | behind |
| bitset_and | 2.2807 | 1.8562 | 1.23× | 0.3555 | 0.3596 | behind | behind |
| map_u64_lookup | 1.9579 | 1.4427 | 1.36× | 1.2961 | 0.9325 | behind | behind |
| map_str_insert | 75.8630 | 84.9799 | 0.89× | 15.4058 | 5.2132 | behind | behind |
| diff_10k | 16.5408 | 17.2278 | 0.96× | 8.2540 | 7.4500 | behind | behind |
| str_push | 6.9752 | 7.2076 | 0.97× | 0.8880 | 1.2417 | behind | behind |
| map_count_words | 37.5980 | 30.5838 | 1.23× | 17.3037 | 16.4751 | behind | behind |
| vec_sort_str | 18.9065 | 13.7510 | 1.37× | 4.7518 | 3.7234 | behind | behind |
| str_join | 130.3005 | 93.0179 | 1.40× | 21.2538 | 29.8698 | behind | behind |
| vec_sort_u64 | 21.6789 | 14.1863 | 1.53× | 4.7674 | 1.8524 | behind | behind |
| bytes_push | 32.3662 | 15.2968 | 2.12× | 4.6428 | 2.7815 | behind | behind |
| map_insert_u64 | 133.1044 | 116.6650 | 1.14× | 156.7879 | 43.5299 | lead | behind |
| vec_index_write | 0.0256 | 0.0400 | 0.64× | 2.3538 | 2.1688 | lead | lead |
| vec_push_pop | 72.0939 | 38.8302 | 1.86× | 27.4316 | 10.7313 | behind | behind |
| vec_push | 37.7052 | 23.8402 | 1.58× | 21.8448 | 4.7642 | behind | behind |
| heapsort | 602.2612 | 469.3863 | 1.28× | 188.7866 | 229.0623 | behind | behind |
| nbody | 1171.3724 | 1085.3164 | 1.08× | 171.7930 | 122.3440 | behind | behind |
| particles | 149.2644 | 137.8051 | 1.08× | 138.1516 | 164.3240 | lead | lead |
| hashmap | 52.1563 | 41.0016 | 1.27× | 24.6408 | 23.5028 | behind | behind |
| ast_enum_fold | 15.2550 | 11.9409 | 1.28× | 7.0843 | 6.9680 | behind | behind |
| closure_hof_chain | 4.2056 | 4.2099 | 1.00× | 1.8497 | 2.0395 | behind | behind |
| fails_propagate | 14.8835 | 15.8760 | 0.94× | 6.6792 | 6.9879 | behind | behind |
| service_dispatch | 17.2201 | 17.2723 | 1.00× | 10.1925 | 10.5558 | behind | behind |
| alloc_churn_mixed | 188.7059 | 222.1125 | 0.85× | 39.3729 | 44.5930 | behind | behind |
| nested_map_vec_mut | 47.8923 | 38.7698 | 1.24× | 9.6127 | 11.9062 | behind | behind |
| bytes_find_any | 26.4643 | 31.9607 | 0.83× | 30.6220 | 26.0198 | behind | behind |
| utf8_validate_16mb | 1.5688 | 2.0050 | 0.78× | 2.7647 | 2.1701 | lead | lead |
| f64_parse_and_fmt | 10.1552 | 10.2246 | 0.99× | 11.8116 | 6.9311 | lead | behind |
| wire_varint_codec | 164.9721 | 134.1877 | 1.23× | 25.5701 | 20.2026 | behind | behind |
| zstd_decompress | 11.6479 | 11.2562 | 1.03× | 8.1666 | 7.1815 | behind | behind |
| sha256_16mb | 16.1813 | 17.9697 | 0.90× | 15.3327 | 15.0144 | behind | behind |
