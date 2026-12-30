# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at c4b8038](https://github.com/xcrap/vela/commit/c4b8038279f007ca66d9cf260db24ee3527efe44) built all nine suites. The five Vela tool hashes match across every report. Measurements ran serially on a shared Intel Xeon Platinum 8573C with Rust 1.101.0 and Blood 0.0.24.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 10 wins, 9 inconclusive and 8 losses against Rust and 10 wins, 10 inconclusive and 7 losses against Blood. It beat both rivals on `fib`, `lcg`, `hailstone`, `strings`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`.

The separate 41-workload comparison recorded 8 lower, 0 equal and 33 higher medians against Rust and 5 lower, 0 equal and 36 higher medians against Blood. Vela had lower medians than both rivals for `vec_index_write`, `utf8_validate_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A lead over both requires the two comparisons to favor Vela on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 4 / 3 | 6 / 5 / 2 | 6/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 3 / 2 | 1 / 3 / 2 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 8 / 0 / 33 | 5 / 0 / 36 | 2/41 |

## Changes to allocation, file reads and parsing

The self-hosted compiler returns scalar pairs inside `Result` in registers. A private wrapper and its payload can stay on the stack. A failed operation supplies zero words and a normalized error. The caller still materializes a result if it can escape. On Linux the allocator can clear and reuse a dead byte mapping of the same size up to 2 MiB. A conservative scan first checks stack, register and heap roots.

Large regular files on Linux can fill a private buffer that becomes the returned value. A growing file retains its prefix and continues on the streaming path. Text still goes through UTF-8 validation. On x86-64, SSE2 checks 16 positive ASCII bytes at a time and hands the first NUL or non-ASCII byte back to the full validator.

The portable JSON decoder caches repeated field prefixes and decodes common unsigned counters as it locates field boundaries. It still validates the entire document, keeps the final occurrence of a duplicate field and rejects overflow. The benchmark programs and inputs are unchanged.

See the [same-host comparisons](paired/README.md) for all intermediate measurements, including the direct allocation experiment, and the per-process page fault observations.

## How to read the comparisons

In `modules` the term depends on `(seed + i * 7919) & 32767`. The [period planner](../../../packages/vela/native/x86period.vel) proves a period of 32,768 iterations. It computes the contribution of one complete period, multiplies it by the number of cycles in wrapping arithmetic and runs the final partial or complete cycle normally. For exactly 2,000,000 iterations this executes 32,768 + 1,152 loop bodies. Timed rounds vary the count by up to 63. This measures elimination of repeated work. The original loop remains for short ranges, unproven dependencies and observable side effects.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-packets/README.md) provides context. A ratio above 1 means the current Vela median was lower. The ratios describe these two runs only. All changes in timing, including regressions, appear below.

Vela had lower medians on 11 of 68 rows and higher medians on 57. The previous run recorded nine strict wins against both rivals and three elapsed leads against both. Shared host load affects these comparisons. Only the separate paired runs controlled which Vela build went first.

| Workload | Metric | Previous Vela | Current Vela | Rust | Blood | Previous / current |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Heap | CPU ms | 3.38 | 3.66 | 3.69 | 3.49 | 0.92× |
| Window | CPU ms | 3.91 | 4.39 | 3.49 | 3.43 | 0.89× |
| Packets | CPU ms | 4.17 | 2.64 | 1.88 | 2.15 | 1.58× |
| Strings | CPU ms | 0.90 | 0.94 | 4.07 | 2.93 | 0.95× |
| Mixed allocations | Elapsed ms | 207.08 | 188.71 | 41.34 | 46.65 | 1.10× |
| Particles | Elapsed ms | 124.07 | 149.26 | 144.85 | 156.10 | 0.83× |
| Records | CPU ms | 4.54 | 5.36 | 5.44 | 5.11 | 0.85× |
| Signed arithmetic | CPU ms | 2.69 | 3.27 | 3.18 | 3.23 | 0.82× |
| Hailstone | CPU ms | 2.43 | 2.73 | 4.37 | 3.32 | 0.89× |
| Remainder | CPU ms | 8.24 | 9.62 | 8.36 | 7.99 | 0.86× |
| Module calls | CPU ms | 0.07 | 0.08 | 1.25 | 1.31 | 0.88× |
| Smoothing | CPU ms | 3.55 | 4.12 | 3.90 | 3.65 | 0.86× |
| Word sum | CPU ms | 1.64 | 1.50 | 1.59 | 1.73 | 1.09× |
| N-body | Elapsed ms | 946.88 | 1171.37 | 150.66 | 119.93 | 0.81× |
| Vector push and pop | Elapsed ms | 50.66 | 72.09 | 29.50 | 10.92 | 0.70× |
| JSON parsing | Elapsed ms | 15.06 | 19.00 | 31.28 | 6.43 | 0.79× |
| UTF-8 | Elapsed ms | 1.24 | 1.57 | 2.40 | 2.82 | 0.79× |
| Tokens | CPU ms | 2.12 | 1.22 | 2.37 | 2.21 | 1.74× |
| Large Tokens | CPU ms | 61.74 | 27.96 | 17.34 | 15.81 | 2.21× |
| Ledger | CPU ms | 12.33 | 7.69 | 7.24 | 7.55 | 1.60× |

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-allocator/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.5868 | 0.6230 | 0.94× | 3.4742 | 3.3599 | win | win |
| lcg | 0.1921 | 0.2016 | 0.95× | 0.8051 | 0.8447 | win | win |
| remainder | 8.2393 | 9.6181 | 0.86× | 8.3640 | 7.9922 | loss | loss |
| hailstone | 2.4275 | 2.7325 | 0.89× | 4.3739 | 3.3173 | win | win |
| strings | 0.8977 | 0.9409 | 0.95× | 4.0659 | 2.9282 | win | win |
| structs | 4.5448 | 5.3593 | 0.85× | 5.4389 | 5.1104 | inconclusive | inconclusive |
| heap | 3.3795 | 3.6562 | 0.92× | 3.6903 | 3.4898 | inconclusive | inconclusive |
| modules | 0.0688 | 0.0779 | 0.88× | 1.2480 | 1.3104 | win | win |
| signed | 2.6866 | 3.2653 | 0.82× | 3.1847 | 3.2296 | inconclusive | inconclusive |
| smooth | 3.5519 | 4.1199 | 0.86× | 3.9049 | 3.6464 | inconclusive | inconclusive |
| window | 3.9064 | 4.3880 | 0.89× | 3.4909 | 3.4301 | loss | loss |
| counts | 1.9525 | 2.2941 | 0.85× | 3.5448 | 4.8138 | win | win |
| packets | 4.1722 | 2.6432 | 1.58× | 1.8838 | 2.1456 | loss | inconclusive |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.6416 | 1.5035 | 1.09× | 1.5886 | 1.7320 | inconclusive | inconclusive |
| u64_to_str | 66.7501 | 72.5433 | 0.92× | 139.3164 | 67.0788 | win | inconclusive |
| vec_index_write | 0.0188 | 0.0274 | 0.69× | 1.5379 | 3.4421 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 55.5181 | 56.2891 | 0.99× | 11.0436 | 12.6815 | loss | loss |
| ledger | 12.3281 | 7.6873 | 1.60× | 7.2390 | 7.5545 | inconclusive | inconclusive |
| manifest | 17.0166 | 15.9333 | 1.07× | 3.6483 | 4.8717 | loss | loss |
| balance | 19.0879 | 22.4547 | 0.85× | 24.4022 | 25.2709 | inconclusive | inconclusive |
| tokens | 2.1220 | 1.2209 | 1.74× | 2.3717 | 2.2144 | win | win |
| expenses | 19.9681 | 23.6579 | 0.84× | 21.0320 | 21.5942 | inconclusive | inconclusive |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 61.7420 | 27.9565 | 2.21× | 17.3445 | 15.8150 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.0425 | 1.4055 | 0.74× | 3.6320 | 3.0725 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 8.8600 | 9.4260 | 0.94× | 10.1470 | 13.1165 | inconclusive | win |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 34.4345 | 32.8105 | 1.05× | 19.4780 | 20.4390 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 41.2590 | 42.8615 | 0.96× | 31.3925 | 29.2625 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.6900 | 2.7662 | 0.61× | 2.3016 | 2.3317 | behind | behind |
| bytes_eq | 0.6872 | 1.7322 | 0.40× | 0.8427 | 1.1169 | behind | behind |
| str_split_lines | 1.5581 | 2.5525 | 0.61× | 1.8175 | 3.6438 | behind | lead |
| u64_to_str | 63.9268 | 95.9046 | 0.67× | 125.7853 | 87.8160 | lead | behind |
| str_to_u64 | 5.6418 | 6.9657 | 0.81× | 8.7010 | 2.6705 | lead | behind |
| hex_encode | 2.5658 | 3.0511 | 0.84× | 2.0862 | 0.7637 | behind | behind |
| hex_decode | 1.3251 | 2.0081 | 0.66× | 1.1246 | 0.7012 | behind | behind |
| json_parse | 15.0637 | 18.9960 | 0.79× | 31.2772 | 6.4251 | lead | behind |
| blake3_16mb | 3.5161 | 4.9593 | 0.71× | 4.7243 | 8.1015 | behind | lead |
| arena_alloc_20k | 1.3113 | 1.6452 | 0.80× | 0.8397 | 0.6860 | behind | behind |
| interner_100k | 59.7297 | 70.2649 | 0.85× | 14.2829 | 2.7049 | behind | behind |
| bitset_and | 2.4595 | 2.2807 | 1.08× | 0.1920 | 0.2296 | behind | behind |
| map_u64_lookup | 1.2593 | 1.9579 | 0.64× | 1.4949 | 1.2539 | behind | behind |
| map_str_insert | 65.2221 | 75.8630 | 0.86× | 23.1274 | 5.4443 | behind | behind |
| diff_10k | 18.5303 | 16.5408 | 1.12× | 8.0658 | 5.8508 | behind | behind |
| str_push | 6.5940 | 6.9752 | 0.95× | 0.8001 | 1.3020 | behind | behind |
| map_count_words | 33.1427 | 37.5980 | 0.88× | 19.9201 | 16.7668 | behind | behind |
| vec_sort_str | 15.2383 | 18.9065 | 0.81× | 4.7275 | 3.9725 | behind | behind |
| str_join | 93.5746 | 130.3005 | 0.72× | 28.4686 | 28.8424 | behind | behind |
| vec_sort_u64 | 11.4248 | 21.6789 | 0.53× | 6.6516 | 3.2452 | behind | behind |
| bytes_push | 12.8375 | 32.3662 | 0.40× | 5.5300 | 3.6823 | behind | behind |
| map_insert_u64 | 92.8153 | 133.1044 | 0.70× | 151.0613 | 50.9959 | lead | behind |
| vec_index_write | 0.0634 | 0.0256 | 2.48× | 1.6785 | 1.6657 | lead | lead |
| vec_push_pop | 50.6625 | 72.0939 | 0.70× | 29.4963 | 10.9225 | behind | behind |
| vec_push | 28.2583 | 37.7052 | 0.75× | 24.9198 | 5.4734 | behind | behind |
| heapsort | 384.6809 | 602.2612 | 0.64× | 210.3063 | 201.8721 | behind | behind |
| nbody | 946.8754 | 1171.3724 | 0.81× | 150.6570 | 119.9271 | behind | behind |
| particles | 124.0741 | 149.2644 | 0.83× | 144.8508 | 156.1027 | behind | lead |
| hashmap | 34.6805 | 52.1563 | 0.66× | 24.9310 | 25.7830 | behind | behind |
| ast_enum_fold | 10.8734 | 15.2550 | 0.71× | 7.3537 | 6.5102 | behind | behind |
| closure_hof_chain | 3.9924 | 4.2056 | 0.95× | 1.7961 | 1.9323 | behind | behind |
| fails_propagate | 13.2439 | 14.8835 | 0.89× | 6.2990 | 5.0455 | behind | behind |
| service_dispatch | 15.4043 | 17.2201 | 0.89× | 10.1082 | 9.5376 | behind | behind |
| alloc_churn_mixed | 207.0751 | 188.7059 | 1.10× | 41.3374 | 46.6538 | behind | behind |
| nested_map_vec_mut | 37.4232 | 47.8923 | 0.78× | 8.6659 | 14.3577 | behind | behind |
| bytes_find_any | 22.9142 | 26.4643 | 0.87× | 27.2366 | 21.1385 | lead | behind |
| utf8_validate_16mb | 1.2426 | 1.5688 | 0.79× | 2.3973 | 2.8162 | lead | lead |
| f64_parse_and_fmt | 8.4184 | 10.1552 | 0.83× | 10.6773 | 6.6910 | lead | behind |
| wire_varint_codec | 124.6761 | 164.9721 | 0.76× | 24.8166 | 20.8071 | behind | behind |
| zstd_decompress | 9.9611 | 11.6479 | 0.86× | 7.2105 | 6.8956 | behind | behind |
| sha256_16mb | 13.0724 | 16.1813 | 0.81× | 15.1910 | 15.0175 | behind | behind |
