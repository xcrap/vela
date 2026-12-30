# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at 5f92dc8](https://github.com/xcrap/vela/commit/5f92dc895e8e32bba68e18a303d9bba378b5b83d) produced the programs in this run. All nine reports record the same five Vela tool hashes. The comparison compilers were Rust 1.101.0 and Blood 0.0.24. Measurements ran serially on a shared Intel Xeon Platinum 8573C.

## Results

Vela won 4 of 27 strict CPU comparisons against both Rust and Blood, up from 2 in the previous run. It retained its wins on `fib` and `lcg` and added `vec_index_write` and TCP. Against each rival, 3 comparisons were inconclusive and 20 were losses. The strict performance gate failed.

In the separate 41-workload comparison, Vela had a lower elapsed median than both rivals on `vec_sum_i64`, `vec_index_write` and `sha256_16mb`. The SHA-256 row uses OpenSSL on Linux. These elapsed medians are descriptive. For example, `vec_sum_i64` lost to both rivals under the strict CPU protocol.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 2 / 1 / 10 | 2 / 0 / 11 | 2/13 |
| [Upstream CPU](upstream.json) | 1 / 0 / 2 | 1 / 0 / 2 | 1/3 |
| [Applications](apps.json) | 0 / 1 / 5 | 0 / 2 / 4 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 5 / 0 / 36 | 5 / 0 / 36 | 3/41 |

## Changes since the previous run

Vela now checks an entire range before summing words or bytes in bulk. It can replace division by a small constant with a multiply and correction, and combine a comparison with its branch on x86-64. The runtime can grow vectors in place, append a text buffer in one copy and keep short prefixed decimal keys on the stack until a dictionary needs to retain one. Word sorting uses bounded scratch space. The x86-64 backend also accelerates hex conversion and line scans.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. The resulting speedup measures the elimination of redundant work. The upstream checksum reads two slots. A [separate test](../../../packages/vela/bootstrap/core/overwrite_test.py) compares every slot and checks partial cycles, sparse masks and bounds failures.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses an external C provider. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-pairs/README.md) provides context. A ratio above 1 means the current Vela median was lower. The runs were collected separately on a shared host, so those ratios are descriptive. All changes in timing, including regressions, appear below.

Vela had lower medians on 47 of 68 rows and higher medians on 21. In the CPU suite, `strings` fell from 87.25 to 3.64 ms and `counts` from 97.32 to 8.70 ms. Ledger improved from 17.79 to 13.21 ms, still more than twice the CPU time of either rival. Large Tokens took 478.02 ms against 15.72 for Rust and 14.46 for Blood.

In the elapsed suite, hex decoding fell from 79.69 to 1.76 ms, line splitting from 41.77 to 2.44 ms and word sorting from 114.66 to 20.45 ms. Particles fell from 420.69 to 406.62 ms. Byte equality rose from 0.75 to 1.83 ms and UTF-8 validation from 1.73 to 2.12 ms. Both lost their earlier leads. Decimal formatting rose from 83.63 to 120.38 ms in this suite even though its CPU median improved in the separate three-row comparison.

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-bulk/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 1.3408 | 1.1247 | 1.19× | 2.9184 | 2.9366 | win | win |
| lcg | 0.3277 | 0.2974 | 1.10× | 0.7531 | 0.7369 | win | win |
| remainder | 9.6045 | 8.8885 | 1.08× | 7.5021 | 7.3575 | loss | loss |
| hailstone | 11.5216 | 11.4866 | 1.00× | 3.7733 | 2.9871 | loss | loss |
| strings | 87.2514 | 3.6370 | 23.99× | 3.5031 | 2.3540 | inconclusive | loss |
| structs | 12.5786 | 10.6234 | 1.18× | 4.6042 | 4.4616 | loss | loss |
| heap | 16.0950 | 12.8986 | 1.25× | 3.1406 | 3.1473 | loss | loss |
| modules | 16.1776 | 16.9369 | 0.96× | 1.0625 | 1.1374 | loss | loss |
| signed | 16.8988 | 11.2211 | 1.51× | 2.8031 | 2.8379 | loss | loss |
| smooth | 30.4937 | 28.7793 | 1.06× | 3.3836 | 3.3102 | loss | loss |
| window | 16.4321 | 15.8826 | 1.03× | 3.0274 | 3.0579 | loss | loss |
| counts | 97.3249 | 8.7016 | 11.18× | 3.0528 | 4.1292 | loss | loss |
| packets | 70.7679 | 62.8446 | 1.13× | 1.8065 | 1.7120 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 16.5481 | 3.9891 | 4.15× | 1.3789 | 1.4334 | loss | loss |
| u64_to_str | 368.8669 | 311.7767 | 1.18× | 124.2522 | 57.9619 | loss | loss |
| vec_index_write | 15.0213 | 0.0219 | 685.66× | 1.2621 | 2.9328 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 90.3874 | 61.4810 | 1.47× | 9.0979 | 9.5467 | loss | loss |
| ledger | 17.7889 | 13.2054 | 1.35× | 6.3395 | 6.1600 | loss | loss |
| manifest | 24.3946 | 18.3928 | 1.33× | 3.2744 | 3.4482 | loss | loss |
| balance | 21.8271 | 19.0601 | 1.15× | 21.8653 | 21.0633 | inconclusive | inconclusive |
| tokens | 8.8102 | 9.8402 | 0.90× | 2.4363 | 2.3188 | loss | loss |
| expenses | 22.3284 | 22.1561 | 1.01× | 19.7865 | 19.3891 | loss | inconclusive |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 542.2915 | 478.0160 | 1.13× | 15.7215 | 14.4565 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 16.1555 | 0.9710 | 16.64× | 2.7920 | 2.7105 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 70.5830 | 9.1755 | 7.69× | 8.4010 | 10.2945 | inconclusive | inconclusive |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 44.5560 | 39.0695 | 1.14× | 23.7460 | 24.1255 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 49.9945 | 46.4045 | 1.08× | 32.4960 | 33.9085 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 15.9651 | 2.1120 | 7.56× | 2.1547 | 2.4905 | lead | lead |
| bytes_eq | 0.7509 | 1.8270 | 0.41× | 1.0517 | 1.3100 | behind | behind |
| str_split_lines | 41.7667 | 2.4387 | 17.13× | 2.2945 | 2.5838 | behind | lead |
| u64_to_str | 83.6344 | 120.3823 | 0.69× | 104.8564 | 90.9183 | behind | behind |
| str_to_u64 | 6.2281 | 9.6317 | 0.65× | 6.4392 | 3.3408 | behind | behind |
| hex_encode | 51.1891 | 4.1801 | 12.25× | 0.8494 | 0.5114 | behind | behind |
| hex_decode | 79.6870 | 1.7619 | 45.23× | 1.3228 | 0.6841 | behind | behind |
| json_parse | 149.7068 | 166.7102 | 0.90× | 31.4176 | 5.7181 | behind | behind |
| blake3_16mb | 3.6798 | 5.2377 | 0.70× | 4.3548 | 7.7085 | behind | lead |
| arena_alloc_20k | 1.5612 | 1.9184 | 0.81× | 0.7368 | 0.5901 | behind | behind |
| interner_100k | 90.1728 | 115.9781 | 0.78× | 14.8932 | 2.6257 | behind | behind |
| bitset_and | 2.6539 | 3.1532 | 0.84× | 0.3365 | 0.2739 | behind | behind |
| map_u64_lookup | 1.3875 | 1.5604 | 0.89× | 2.0587 | 1.1409 | lead | behind |
| map_str_insert | 79.6208 | 107.1920 | 0.74× | 18.4451 | 6.0927 | behind | behind |
| diff_10k | 17.5822 | 19.1973 | 0.92× | 7.7800 | 6.0504 | behind | behind |
| str_push | 39.0943 | 10.7814 | 3.63× | 0.7653 | 1.2321 | behind | behind |
| map_count_words | 221.4477 | 250.5224 | 0.88× | 18.6962 | 17.4238 | behind | behind |
| vec_sort_str | 29.9457 | 30.1537 | 0.99× | 5.0077 | 3.8587 | behind | behind |
| str_join | 265.1143 | 268.3291 | 0.99× | 24.1850 | 25.5816 | behind | behind |
| vec_sort_u64 | 114.6612 | 20.4532 | 5.61× | 4.9712 | 1.8419 | behind | behind |
| bytes_push | 29.9468 | 25.7831 | 1.16× | 5.3848 | 2.8904 | behind | behind |
| map_insert_u64 | 95.7597 | 98.4999 | 0.97× | 124.0981 | 37.2104 | lead | behind |
| vec_index_write | 16.0192 | 0.0251 | 638.32× | 1.3939 | 1.3962 | lead | lead |
| vec_push_pop | 90.7291 | 52.0860 | 1.74× | 20.2951 | 7.6026 | behind | behind |
| vec_push | 65.5928 | 33.5971 | 1.95× | 17.0403 | 3.6608 | behind | behind |
| heapsort | 501.6925 | 438.9760 | 1.14× | 137.1633 | 174.6336 | behind | behind |
| nbody | 1858.4754 | 1687.3488 | 1.10× | 140.5926 | 98.0712 | behind | behind |
| particles | 420.6891 | 406.6166 | 1.03× | 122.7788 | 129.4414 | behind | behind |
| hashmap | 52.2958 | 41.8645 | 1.25× | 23.5232 | 21.0958 | behind | behind |
| ast_enum_fold | 13.3771 | 12.3036 | 1.09× | 6.1934 | 6.4965 | behind | behind |
| closure_hof_chain | 5.1828 | 5.0741 | 1.02× | 1.6488 | 1.7302 | behind | behind |
| fails_propagate | 28.1135 | 27.4737 | 1.02× | 5.6524 | 4.9404 | behind | behind |
| service_dispatch | 18.5074 | 17.1263 | 1.08× | 9.5972 | 9.8340 | behind | behind |
| alloc_churn_mixed | 1367.2649 | 1265.2088 | 1.08× | 32.7953 | 38.6551 | behind | behind |
| nested_map_vec_mut | 91.2600 | 82.9091 | 1.10× | 8.8106 | 11.3605 | behind | behind |
| bytes_find_any | 25.9063 | 28.4320 | 0.91× | 22.2333 | 17.8264 | behind | behind |
| utf8_validate_16mb | 1.7331 | 2.1209 | 0.82× | 2.0708 | 1.9855 | behind | behind |
| f64_parse_and_fmt | 9.8772 | 10.5276 | 0.94× | 9.8610 | 6.8049 | behind | behind |
| wire_varint_codec | 168.1272 | 160.7133 | 1.05× | 23.3073 | 23.0335 | behind | behind |
| zstd_decompress | 11.6038 | 12.4802 | 0.93× | 6.6711 | 9.0363 | behind | behind |
| sha256_16mb | 13.9371 | 13.7783 | 1.01× | 15.0429 | 22.8297 | lead | lead |
