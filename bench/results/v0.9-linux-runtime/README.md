# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at 61c03dc](https://github.com/xcrap/vela/commit/61c03dc80c2a9b786e3a1b96d9de0ee08c11aae6) built the programs in this run. The two suites that export library functions were rerun with the [library build fix at 046f76b](https://github.com/xcrap/vela/commit/046f76bd79ad131957431fbee33a3f3360e34dce). All reports record the same five Vela tool hashes. Measurements ran serially on a shared Intel Xeon Platinum 8573C with Rust 1.101.0 and Blood 0.0.24.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 7 wins, 3 inconclusive and 17 losses against Rust and 6 wins, 3 inconclusive and 18 losses against Blood. It beat both rivals on `fib`, `lcg`, `vec_index_write`, `balance` and `tcp`.

The separate 41-workload comparison recorded 5 lower, 0 equal and 36 higher medians against Rust and 6 lower, 0 equal and 35 higher medians against Blood. Vela had lower medians than both rivals for `vec_index_write`, `particles` and `utf8_validate_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 3 / 0 / 10 | 2 / 2 / 9 | 2/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 1 / 4 | 1 / 0 / 5 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 5 / 0 / 36 | 6 / 0 / 35 | 3/41 |

## Changes since the previous run

The allocator reuses its previous free-list search when a split stays in the same size class. Small vectors can reserve two independently collectible blocks in one allocation probe. Fragmented arenas and large requests still use the ordinary allocation paths.

The Vela optimizer holds up to three fields of one record in registers across a straight-line counted loop. It can inline small unary integer functions, including an early constant return when the other path is pure and cannot trap. For eligible even divisors it shifts numerator and divisor together before multiplying by the reciprocal. Remainders still use the original dividend.

On x86-64 the linker combines compatible sign and upper-bound tests and redirects loads to their final registers. Particles takes one combined branch when both coordinates are in range and still performs each reflection on the other path. Floating-point sequences keep the individual operations and rounding points. Long wrapping word sums use four AVX2 accumulators on supported systems. Short spans and tails use SSE2 or scalar instructions.

Other x86-64 changes include direct integer instructions, inline vector pops, forward word copies and register-based loops for hashing and string comparisons. The earlier socket readiness change is also present. The timings compare whole builds, so they cannot isolate the effect of one change.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run at cd568bb](../v0.9-linux-rows/README.md) provides context. A ratio above 1 means the current Vela median was lower. The runs were collected separately on a shared host, so those ratios are descriptive. All changes in timing, including regressions, appear below.

Vela had lower medians on 31 of 68 rows and higher medians on 37. Particles went from 201.31 to 118.03 ms and finished ahead of both rivals. Mixed allocation improved by 29% but still took over five times as long as either rival. All six application medians were higher than the previous Vela run, including Tokens and Ledger. Balance still beat both rivals on the strict test. These observations compare separate runs on a shared machine.

| Workload | Metric | Previous Vela | Current Vela | Rust | Blood | Previous / current |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Mixed allocations | Elapsed ms | 292.61 | 208.55 | 36.27 | 41.10 | 1.40× |
| Particles | Elapsed ms | 201.31 | 118.03 | 127.15 | 136.66 | 1.71× |
| Records | CPU ms | 12.15 | 9.93 | 5.23 | 4.98 | 1.22× |
| Module calls | CPU ms | 18.65 | 12.23 | 1.18 | 1.35 | 1.53× |
| Smoothing | CPU ms | 30.42 | 12.14 | 3.76 | 3.55 | 2.50× |
| Word sum | CPU ms | 4.10 | 1.74 | 1.60 | 1.50 | 2.35× |
| Integer formatting | CPU ms | 331.52 | 81.90 | 137.88 | 65.02 | 4.05× |
| N-body | Elapsed ms | 1857.23 | 1458.54 | 155.51 | 108.81 | 1.27× |
| Vector push and pop | Elapsed ms | 62.63 | 59.53 | 23.51 | 11.85 | 1.05× |
| JSON parsing | Elapsed ms | 21.05 | 23.88 | 24.76 | 4.54 | 0.88× |
| UTF-8 | Elapsed ms | 1.40 | 1.36 | 1.56 | 2.06 | 1.03× |
| Tokens | CPU ms | 2.82 | 4.12 | 2.82 | 2.41 | 0.68× |
| Large Tokens | CPU ms | 82.39 | 82.58 | 16.90 | 15.87 | 1.00× |
| Ledger | CPU ms | 14.30 | 15.65 | 7.78 | 7.36 | 0.91× |

## Exported libraries

The first [kernel](before-export-fix/kernels.json) and [upstream](before-export-fix/upstream.json) runs used the driver at 61c03dc. Both passed their output checks. Those libraries lack an application entry point. The generated object had no managed-runtime marker, so the linker missed optimizations available in ordinary executables. The fix supplies the marker for exports that went through the module loader. The other seven suites build full programs and use the original entry path.

With the marker present, word summation fell from 4.73 to 1.74 ms and integer formatting from 356.86 to 81.90 ms. The two word-sum comparisons were inconclusive. Integer formatting beat Rust and lost to Blood. The main tables use the rerun of both affected suites regardless of outcome. This table includes all original results. Times are median CPU milliseconds. All measurements include the same workloads and thresholds.

| Workload | First Vela | Rerun Vela | First Rust | First Blood | First vs Rust | First vs Blood |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| fib | 1.2957 | 1.3285 | 3.3067 | 3.3084 | win | win |
| lcg | 0.3377 | 0.3294 | 0.8329 | 0.8556 | win | win |
| remainder | 10.3609 | 10.3661 | 8.7044 | 8.3014 | loss | loss |
| hailstone | 13.0708 | 14.1753 | 4.2938 | 3.2188 | loss | loss |
| strings | 3.9305 | 3.0353 | 4.0895 | 2.5374 | inconclusive | loss |
| structs | 9.9918 | 9.9250 | 4.9643 | 4.9245 | loss | loss |
| heap | 12.1496 | 11.9946 | 3.4753 | 3.3065 | loss | loss |
| modules | 11.9248 | 12.2287 | 1.2257 | 1.2931 | loss | loss |
| signed | 12.3025 | 13.4290 | 3.0494 | 3.0719 | loss | loss |
| smooth | 11.3262 | 12.1431 | 3.7451 | 4.0059 | loss | loss |
| window | 15.9562 | 15.9992 | 3.3851 | 3.6449 | loss | loss |
| counts | 8.9161 | 5.7142 | 3.3816 | 4.4972 | loss | loss |
| packets | 14.5164 | 15.7968 | 1.9936 | 1.9489 | loss | loss |
| vec_sum_i64 | 4.7275 | 1.7432 | 1.6784 | 1.5839 | loss | loss |
| u64_to_str | 356.8571 | 81.8984 | 141.5448 | 66.7219 | loss | loss |
| vec_index_write | 0.0248 | 0.0457 | 1.5196 | 3.3189 | win | win |

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-runtime/*.json bench/results/v0.9-linux-runtime/before-export-fix/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 1.1726 | 1.3285 | 0.88× | 3.3032 | 3.3012 | win | win |
| lcg | 0.3182 | 0.3294 | 0.97× | 0.8924 | 0.8784 | win | win |
| remainder | 9.4435 | 10.3661 | 0.91× | 8.3868 | 8.8986 | loss | inconclusive |
| hailstone | 11.7943 | 14.1753 | 0.83× | 4.3524 | 3.3829 | loss | loss |
| strings | 3.6988 | 3.0353 | 1.22× | 3.9522 | 2.6534 | win | inconclusive |
| structs | 12.1466 | 9.9250 | 1.22× | 5.2283 | 4.9766 | loss | loss |
| heap | 13.1656 | 11.9946 | 1.10× | 3.4807 | 3.6407 | loss | loss |
| modules | 18.6504 | 12.2287 | 1.53× | 1.1760 | 1.3471 | loss | loss |
| signed | 11.9036 | 13.4290 | 0.89× | 3.3095 | 3.2349 | loss | loss |
| smooth | 30.4167 | 12.1431 | 2.50× | 3.7647 | 3.5469 | loss | loss |
| window | 15.1440 | 15.9992 | 0.95× | 3.4449 | 3.6966 | loss | loss |
| counts | 8.3762 | 5.7142 | 1.47× | 3.3927 | 4.8313 | loss | loss |
| packets | 14.9726 | 15.7968 | 0.95× | 2.0035 | 1.8982 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 4.0965 | 1.7432 | 2.35× | 1.5972 | 1.4992 | inconclusive | inconclusive |
| u64_to_str | 331.5207 | 81.8984 | 4.05× | 137.8795 | 65.0207 | win | loss |
| vec_index_write | 0.0416 | 0.0457 | 0.91× | 1.4752 | 3.3024 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 66.9317 | 75.2486 | 0.89× | 11.5276 | 11.5774 | loss | loss |
| ledger | 14.3013 | 15.6500 | 0.91× | 7.7840 | 7.3566 | loss | loss |
| manifest | 21.3095 | 22.3218 | 0.95× | 3.8093 | 4.3865 | loss | loss |
| balance | 20.7792 | 21.3370 | 0.97× | 24.7025 | 23.9794 | win | win |
| tokens | 2.8196 | 4.1163 | 0.68× | 2.8201 | 2.4144 | inconclusive | loss |
| expenses | 22.3798 | 22.6873 | 0.99× | 19.7499 | 18.6363 | loss | loss |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 82.3865 | 82.5775 | 1.00× | 16.9025 | 15.8665 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.0170 | 1.0420 | 0.98× | 3.0420 | 2.9280 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 9.1090 | 10.3140 | 0.88× | 9.2215 | 13.1575 | inconclusive | win |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 43.4165 | 46.8180 | 0.93× | 29.0700 | 29.8365 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 49.7250 | 52.0215 | 0.96× | 37.4695 | 35.8950 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.9468 | 1.8874 | 1.03× | 1.8427 | 1.7405 | behind | behind |
| bytes_eq | 0.9955 | 0.9129 | 1.09× | 0.8839 | 0.8060 | behind | behind |
| str_split_lines | 1.8104 | 1.8962 | 0.95× | 1.7585 | 1.9764 | behind | lead |
| u64_to_str | 79.5721 | 84.4248 | 0.94× | 71.7397 | 73.8251 | behind | behind |
| str_to_u64 | 6.3741 | 6.8163 | 0.94× | 5.5525 | 2.6733 | behind | behind |
| hex_encode | 2.6594 | 3.4923 | 0.76× | 1.3400 | 0.6215 | behind | behind |
| hex_decode | 1.5281 | 1.6945 | 0.90× | 1.0085 | 0.5806 | behind | behind |
| json_parse | 21.0471 | 23.8790 | 0.88× | 24.7551 | 4.5360 | lead | behind |
| blake3_16mb | 4.0215 | 3.8876 | 1.03× | 3.8046 | 6.3772 | behind | lead |
| arena_alloc_20k | 1.4709 | 1.8437 | 0.80× | 0.7180 | 0.5676 | behind | behind |
| interner_100k | 72.7567 | 72.4025 | 1.00× | 11.4442 | 2.6215 | behind | behind |
| bitset_and | 2.8510 | 2.6658 | 1.07× | 0.2556 | 0.2455 | behind | behind |
| map_u64_lookup | 1.2430 | 1.4124 | 0.88× | 1.2862 | 0.9250 | behind | behind |
| map_str_insert | 70.0811 | 75.9941 | 0.92× | 15.0461 | 4.8616 | behind | behind |
| diff_10k | 15.7967 | 17.8984 | 0.88× | 7.1663 | 5.1611 | behind | behind |
| str_push | 11.6669 | 8.6060 | 1.36× | 0.7790 | 1.4139 | behind | behind |
| map_count_words | 215.7178 | 148.5460 | 1.45× | 19.8542 | 14.7383 | behind | behind |
| vec_sort_str | 24.0709 | 24.3601 | 0.99× | 4.3278 | 3.8817 | behind | behind |
| str_join | 144.0553 | 130.4464 | 1.10× | 22.3204 | 25.1244 | behind | behind |
| vec_sort_u64 | 14.1710 | 14.4133 | 0.98× | 4.4038 | 2.1820 | behind | behind |
| bytes_push | 16.0140 | 13.1328 | 1.22× | 4.7930 | 2.4860 | behind | behind |
| map_insert_u64 | 77.9214 | 106.5979 | 0.73× | 144.6053 | 42.6100 | lead | behind |
| vec_index_write | 0.0235 | 0.0221 | 1.07× | 1.3589 | 1.4206 | lead | lead |
| vec_push_pop | 62.6301 | 59.5291 | 1.05× | 23.5142 | 11.8478 | behind | behind |
| vec_push | 37.8621 | 37.8292 | 1.00× | 19.8421 | 4.7213 | behind | behind |
| heapsort | 465.6843 | 657.4060 | 0.71× | 218.4412 | 284.2521 | behind | behind |
| nbody | 1857.2267 | 1458.5398 | 1.27× | 155.5058 | 108.8113 | behind | behind |
| particles | 201.3086 | 118.0281 | 1.71× | 127.1493 | 136.6590 | lead | lead |
| hashmap | 41.9810 | 43.3883 | 0.97× | 24.3750 | 22.7790 | behind | behind |
| ast_enum_fold | 13.1630 | 12.0848 | 1.09× | 6.5140 | 6.8932 | behind | behind |
| closure_hof_chain | 5.1943 | 5.0950 | 1.02× | 1.7829 | 1.6420 | behind | behind |
| fails_propagate | 28.7789 | 27.0647 | 1.06× | 7.0217 | 4.6962 | behind | behind |
| service_dispatch | 17.3506 | 17.2138 | 1.01× | 9.8376 | 9.6743 | behind | behind |
| alloc_churn_mixed | 292.6105 | 208.5504 | 1.40× | 36.2708 | 41.1036 | behind | behind |
| nested_map_vec_mut | 52.0160 | 40.4766 | 1.29× | 8.6646 | 10.6987 | behind | behind |
| bytes_find_any | 25.3508 | 23.9688 | 1.06× | 22.1258 | 21.3460 | behind | behind |
| utf8_validate_16mb | 1.3986 | 1.3579 | 1.03× | 1.5634 | 2.0603 | lead | lead |
| f64_parse_and_fmt | 9.5661 | 9.8317 | 0.97× | 9.3709 | 6.5198 | behind | behind |
| wire_varint_codec | 174.7496 | 179.8212 | 0.97× | 27.7286 | 20.8696 | behind | behind |
| zstd_decompress | 12.7679 | 11.5007 | 1.11× | 7.9409 | 6.3268 | behind | behind |
| sha256_16mb | 14.0817 | 16.1097 | 0.87× | 14.1639 | 16.3177 | behind | lead |
