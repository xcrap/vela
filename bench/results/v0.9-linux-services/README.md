# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at c423acb](https://github.com/xcrap/vela/commit/c423acbbaf9bd4f6e4448b252e0a55aef929f534) built all nine suites. The five Vela tool hashes match across every report. Measurements ran serially on a shared Intel Xeon Platinum 8573C with Rust 1.101.0 and Blood 0.0.24.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 7 wins, 4 inconclusive and 16 losses against Rust and 5 wins, 4 inconclusive and 18 losses against Blood. It beat both rivals on `fib`, `lcg`, `vec_index_write`, `tcp`.

The separate 41-workload comparison recorded 6 lower, 0 equal and 35 higher medians against Rust and 4 lower, 0 equal and 37 higher medians against Blood. Vela had lower medians than both rivals for `blake3_16mb`, `vec_index_write`, `utf8_validate_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A lead over both requires the two comparisons to favor Vela on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 3 / 0 / 10 | 2 / 1 / 10 | 2/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 2 / 3 | 0 / 2 / 4 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 6 / 0 / 35 | 4 / 0 / 37 | 3/41 |

## Changes since the previous run

The module loader resolves service functions to ordinary provider functions at compile time. The [clock example](../../../examples/providers/check.vel) and regression tests exercise this feature. The timing programs do not use dependency injection, so these results measure the compiler and runtime changes on the existing workloads.

The allocator removes exact matches from small free lists directly. Word maps can extend their storage at the arena tail. Dictionary interning uses one lookup, and identical immutable key pointers avoid a string comparison after a hash match.

For eligible counted loops the optimizer tests the updated counter at the end of the body and keeps the initial zero-trip guard. It removes a divisor check only for a forced set bit or a masked value with a positive bias that cannot wrap.

The x86-64 linker combines compatible constant writes and keeps alternative instruction entry points available. It compares equal string prefixes eight bytes at a time and uses four SSE2 comparisons per full 64-byte block in byte equality. Partial inputs use bounded tails.

The JSON scanner caches the exact bytes around repeated field names, including delimiters and whitespace. It scans every value, parses scalar events directly and stores each completed container count once.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-runtime/README.md) provides context. A ratio above 1 means the current Vela median was lower. The runs were collected separately on a shared host, so those ratios are descriptive. All changes in timing, including regressions, appear below.

Vela had lower medians on 58 of 68 rows and higher medians on 10. Strict wins over both languages fell from five to four. Balance retained a lower median than both rivals, but the paired comparison against Blood was inconclusive.

Tokens took 2.45 ms of CPU time, down from 4.12 ms. Large Tokens and mixed allocation improved but still used over four times as long as either rival. JSON parsing finished ahead of Rust and behind Blood. Particles fell behind Rust. The UTF-8 median rose by 9% while remaining lower than both rivals. These are comparisons between separate runs on a shared host.

| Workload | Metric | Previous Vela | Current Vela | Rust | Blood | Previous / current |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Mixed allocations | Elapsed ms | 208.55 | 179.19 | 39.82 | 38.55 | 1.16× |
| Particles | Elapsed ms | 118.03 | 125.93 | 114.48 | 129.17 | 0.94× |
| Records | CPU ms | 9.93 | 10.37 | 4.85 | 4.69 | 0.96× |
| Module calls | CPU ms | 12.23 | 9.33 | 1.18 | 1.24 | 1.31× |
| Smoothing | CPU ms | 12.14 | 11.62 | 3.80 | 3.72 | 1.04× |
| Word sum | CPU ms | 1.74 | 1.67 | 1.76 | 1.52 | 1.04× |
| N-body | Elapsed ms | 1458.54 | 1202.51 | 139.88 | 97.11 | 1.21× |
| Vector push and pop | Elapsed ms | 59.53 | 47.55 | 20.40 | 8.57 | 1.25× |
| JSON parsing | Elapsed ms | 23.88 | 20.82 | 26.21 | 4.39 | 1.15× |
| UTF-8 | Elapsed ms | 1.36 | 1.48 | 1.57 | 2.02 | 0.92× |
| Tokens | CPU ms | 4.12 | 2.45 | 2.30 | 1.98 | 1.68× |
| Large Tokens | CPU ms | 82.58 | 69.56 | 16.14 | 13.88 | 1.19× |
| Ledger | CPU ms | 15.65 | 15.67 | 7.51 | 6.57 | 1.00× |

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-services/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 1.3285 | 0.7912 | 1.68× | 3.3341 | 3.4515 | win | win |
| lcg | 0.3294 | 0.3360 | 0.98× | 0.7847 | 0.8265 | win | win |
| remainder | 10.3661 | 9.9998 | 1.04× | 8.4447 | 8.3970 | loss | loss |
| hailstone | 14.1753 | 11.9039 | 1.19× | 4.2689 | 3.1808 | loss | loss |
| strings | 3.0353 | 3.0319 | 1.00× | 3.7657 | 2.5180 | win | loss |
| structs | 9.9250 | 10.3716 | 0.96× | 4.8476 | 4.6926 | loss | loss |
| heap | 11.9946 | 10.8249 | 1.11× | 3.4929 | 3.6074 | loss | loss |
| modules | 12.2287 | 9.3263 | 1.31× | 1.1803 | 1.2355 | loss | loss |
| signed | 13.4290 | 10.1950 | 1.32× | 3.2770 | 3.0510 | loss | loss |
| smooth | 12.1431 | 11.6212 | 1.04× | 3.7975 | 3.7210 | loss | loss |
| window | 15.9992 | 13.1630 | 1.22× | 3.3541 | 3.7665 | loss | loss |
| counts | 5.7142 | 5.0551 | 1.13× | 3.4911 | 4.8018 | loss | inconclusive |
| packets | 15.7968 | 14.8565 | 1.06× | 1.8889 | 1.9448 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.7432 | 1.6745 | 1.04× | 1.7583 | 1.5165 | inconclusive | inconclusive |
| u64_to_str | 81.8984 | 85.2796 | 0.96× | 147.5132 | 71.8570 | win | loss |
| vec_index_write | 0.0457 | 0.0307 | 1.49× | 1.4355 | 3.3060 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 75.2486 | 69.8695 | 1.08× | 10.2543 | 10.5692 | loss | loss |
| ledger | 15.6500 | 15.6701 | 1.00× | 7.5072 | 6.5732 | loss | loss |
| manifest | 22.3218 | 20.0397 | 1.11× | 3.6489 | 3.9526 | loss | loss |
| balance | 21.3370 | 20.9775 | 1.02× | 25.2180 | 23.6339 | win | inconclusive |
| tokens | 4.1163 | 2.4463 | 1.68× | 2.2962 | 1.9772 | inconclusive | loss |
| expenses | 22.6873 | 22.0434 | 1.03× | 21.1397 | 19.5124 | inconclusive | inconclusive |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 82.5775 | 69.5610 | 1.19× | 16.1385 | 13.8805 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.0420 | 1.1170 | 0.93× | 3.4000 | 3.0145 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 10.3140 | 8.8695 | 1.16× | 8.0315 | 10.5990 | inconclusive | win |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 46.8180 | 36.3930 | 1.29× | 24.5695 | 25.5590 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 52.0215 | 47.6115 | 1.09× | 35.0295 | 33.9830 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.8874 | 1.7844 | 1.06× | 1.6044 | 1.6564 | behind | behind |
| bytes_eq | 0.9129 | 0.9775 | 0.93× | 0.7322 | 0.8585 | behind | behind |
| str_split_lines | 1.8962 | 1.7104 | 1.11× | 1.5670 | 1.6780 | behind | behind |
| u64_to_str | 84.4248 | 71.9930 | 1.17× | 59.6467 | 71.3903 | behind | behind |
| str_to_u64 | 6.8163 | 6.2923 | 1.08× | 4.8790 | 2.2452 | behind | behind |
| hex_encode | 3.4923 | 2.8037 | 1.25× | 0.8782 | 0.4550 | behind | behind |
| hex_decode | 1.6945 | 1.2385 | 1.37× | 0.8000 | 0.5409 | behind | behind |
| json_parse | 23.8790 | 20.8241 | 1.15× | 26.2099 | 4.3909 | lead | behind |
| blake3_16mb | 3.8876 | 3.8222 | 1.02× | 3.8491 | 6.6654 | lead | lead |
| arena_alloc_20k | 1.8437 | 1.4316 | 1.29× | 0.6761 | 0.5650 | behind | behind |
| interner_100k | 72.4025 | 65.6757 | 1.10× | 10.0195 | 1.9493 | behind | behind |
| bitset_and | 2.6658 | 3.4811 | 0.77× | 0.2363 | 0.2005 | behind | behind |
| map_u64_lookup | 1.4124 | 1.3476 | 1.05× | 1.1793 | 0.8532 | behind | behind |
| map_str_insert | 75.9941 | 69.0686 | 1.10× | 15.7405 | 4.7644 | behind | behind |
| diff_10k | 17.8984 | 15.2278 | 1.18× | 6.2960 | 5.9896 | behind | behind |
| str_push | 8.6060 | 7.1185 | 1.21× | 0.7363 | 1.1118 | behind | behind |
| map_count_words | 148.5460 | 85.6495 | 1.73× | 15.5375 | 13.4925 | behind | behind |
| vec_sort_str | 24.3601 | 14.6968 | 1.66× | 4.0815 | 3.5752 | behind | behind |
| str_join | 130.4464 | 115.7148 | 1.13× | 20.5975 | 24.4147 | behind | behind |
| vec_sort_u64 | 14.4133 | 13.6852 | 1.05× | 4.0882 | 2.0244 | behind | behind |
| bytes_push | 13.1328 | 14.2578 | 0.92× | 4.3459 | 2.5502 | behind | behind |
| map_insert_u64 | 106.5979 | 68.0664 | 1.57× | 148.1254 | 40.3522 | lead | behind |
| vec_index_write | 0.0221 | 0.0220 | 1.00× | 1.3718 | 1.3653 | lead | lead |
| vec_push_pop | 59.5291 | 47.5517 | 1.25× | 20.4050 | 8.5722 | behind | behind |
| vec_push | 37.8292 | 33.5221 | 1.13× | 19.0463 | 4.3044 | behind | behind |
| heapsort | 657.4060 | 492.5549 | 1.33× | 157.4359 | 177.7361 | behind | behind |
| nbody | 1458.5398 | 1202.5116 | 1.21× | 139.8819 | 97.1145 | behind | behind |
| particles | 118.0281 | 125.9349 | 0.94× | 114.4805 | 129.1746 | behind | lead |
| hashmap | 43.3883 | 42.5753 | 1.02× | 21.2692 | 21.5827 | behind | behind |
| ast_enum_fold | 12.0848 | 11.8353 | 1.02× | 5.7547 | 6.4038 | behind | behind |
| closure_hof_chain | 5.0950 | 4.3367 | 1.17× | 1.5760 | 1.5355 | behind | behind |
| fails_propagate | 27.0647 | 21.5319 | 1.26× | 5.6816 | 4.5245 | behind | behind |
| service_dispatch | 17.2138 | 17.0354 | 1.01× | 8.8268 | 9.5709 | behind | behind |
| alloc_churn_mixed | 208.5504 | 179.1860 | 1.16× | 39.8185 | 38.5501 | behind | behind |
| nested_map_vec_mut | 40.4766 | 36.3029 | 1.11× | 7.7598 | 11.3364 | behind | behind |
| bytes_find_any | 23.9688 | 21.8557 | 1.10× | 22.1618 | 18.8340 | lead | behind |
| utf8_validate_16mb | 1.3579 | 1.4823 | 0.92× | 1.5714 | 2.0224 | lead | lead |
| f64_parse_and_fmt | 9.8317 | 9.0336 | 1.09× | 8.2782 | 6.2845 | behind | behind |
| wire_varint_codec | 179.8212 | 159.7696 | 1.13× | 25.3622 | 18.2144 | behind | behind |
| zstd_decompress | 11.5007 | 11.3520 | 1.01× | 6.6906 | 6.6594 | behind | behind |
| sha256_16mb | 16.1097 | 14.5046 | 1.11× | 13.7803 | 13.8713 | behind | behind |
