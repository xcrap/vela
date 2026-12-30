# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at baf840c](https://github.com/xcrap/vela/commit/baf840cfaed550bbcb662d7db7977e9f7ccbbef4) produced the programs in this run. All nine reports record the same five Vela tool hashes. The comparison compilers were Rust 1.101.0 and Blood 0.0.24. Measurements ran serially on a shared Intel Xeon Platinum 8573C.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 3 wins, 0 inconclusive and 24 losses against Rust. Against Blood it recorded 3 wins, 0 inconclusive and 24 losses. Workloads with a strict win over both in this run include `fib`, `lcg`, `balance`.

The separate 41-workload elapsed-time comparison recorded 2 lower, 0 equal and 39 higher medians against Rust and 1 lower, 0 equal and 40 higher medians against Blood. Lower elapsed medians against both were recorded for `blake3_16mb`. These descriptive results provide no strict CPU verdict.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 2 / 0 / 11 | 2 / 0 / 11 | 2/13 |
| [Upstream CPU](upstream.json) | 0 / 0 / 3 | 0 / 0 / 3 | 0/3 |
| [Applications](apps.json) | 1 / 0 / 5 | 1 / 0 / 5 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP fanout](fanout.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 2 / 0 / 39 | 1 / 0 / 40 | 1/41 |

## Changes since the previous run

The Vela linker now keeps common values in x86-64 integer and SIMD registers, saving them to memory at system and native-call boundaries. It combines comparisons with their immediate consumers. The optimizer checks an eligible loop’s buffer range once and retains the original checked loop as a fallback. Private record updates reuse storage. Small allocations, decimal formatting, byte copies, integer scans, search and equality use shorter paths. UTF-8 validation selects AVX2 or AVX-512BW on supported hosts.

The [previous standalone run](../v0.9-linux-self-hosted/README.md) provides context. A ratio above 1 means the current Vela median was lower. The runs were collected separately on a shared host, so those ratios are descriptive. All changes in timing, including regressions, appear below.

The 16 MiB UTF-8 test fell from 174.03 to 1.85 ms, Particles from 4,591.70 to 840.49 ms and Ledger CPU from 135.63 to 24.13 ms. All three still trailed Rust and Blood. The structs CPU median fell from 2,792.00 to 12.55 ms. Integer formatting, map insertion, failure propagation and byte counts went in the other direction. The small elapsed lead in BLAKE3 uses an external provider and does not establish a compiler advantage.

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-registers/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 7.3105 | 1.2602 | 5.80× | 3.0462 | 3.0315 | win | win |
| lcg | 0.9010 | 0.3058 | 2.95× | 0.7250 | 0.7398 | win | win |
| remainder | 10.2784 | 8.8998 | 1.15× | 7.6389 | 7.6046 | loss | loss |
| hailstone | 17.8389 | 15.1498 | 1.18× | 3.8790 | 2.9853 | loss | loss |
| strings | 68.7835 | 82.6818 | 0.83× | 3.5558 | 2.3488 | loss | loss |
| structs | 2792.0022 | 12.5548 | 222.38× | 4.4498 | 4.4897 | loss | loss |
| heap | 49.0815 | 14.6511 | 3.35× | 3.2031 | 3.1734 | loss | loss |
| modules | 31.5097 | 16.0069 | 1.97× | 1.0682 | 1.1370 | loss | loss |
| signed | 41.9208 | 15.5418 | 2.70× | 2.8206 | 2.7990 | loss | loss |
| smooth | 74.7563 | 28.8213 | 2.59× | 3.3680 | 3.2679 | loss | loss |
| window | 66.6660 | 14.9951 | 4.45× | 3.0503 | 3.0429 | loss | loss |
| counts | 53.1825 | 89.6794 | 0.59× | 3.1574 | 4.2662 | loss | loss |
| packets | 76.5035 | 65.8593 | 1.16× | 1.7845 | 1.7573 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 27.4423 | 14.9759 | 1.83× | 1.4750 | 1.5304 | loss | loss |
| u64_to_str | 2520.4599 | 3161.4874 | 0.80× | 128.0757 | 61.8050 | loss | loss |
| vec_index_write | 23.7738 | 13.8717 | 1.71× | 1.2846 | 3.0384 | loss | loss |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 115.9715 | 71.1410 | 1.63× | 9.6872 | 10.5218 | loss | loss |
| ledger | 135.6345 | 24.1328 | 5.62× | 6.5408 | 6.4665 | loss | loss |
| manifest | 37.2673 | 21.2099 | 1.76× | 3.4183 | 3.6253 | loss | loss |
| balance | 19.8392 | 19.5720 | 1.01× | 22.7790 | 22.1135 | win | win |
| tokens | 18.9591 | 9.1091 | 2.08× | 2.1629 | 1.9917 | loss | loss |
| expenses | 26.4419 | 20.6767 | 1.28× | 17.6800 | 17.0970 | loss | loss |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 726.0390 | 581.7905 | 1.25× | 19.3525 | 16.0790 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 32.2430 | 16.1850 | 1.99× | 3.2275 | 3.0560 | loss | loss |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 131.0875 | 69.1000 | 1.90× | 10.5705 | 12.0035 | loss | loss |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 77.5960 | 48.6540 | 1.59× | 27.2705 | 28.2140 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 114.1105 | 54.7560 | 2.08× | 36.6205 | 38.1670 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 27.7914 | 15.9099 | 1.75× | 1.8035 | 1.8254 | behind | behind |
| bytes_eq | 83.9336 | 0.8213 | 102.20× | 0.8242 | 0.7773 | lead | behind |
| str_split_lines | 55.2318 | 36.6040 | 1.51× | 1.3786 | 1.6839 | behind | behind |
| u64_to_str | 2236.1823 | 2426.9037 | 0.92× | 60.2891 | 64.7230 | behind | behind |
| str_to_u64 | 232.7971 | 66.3953 | 3.51× | 4.7818 | 2.3299 | behind | behind |
| hex_encode | 70.1849 | 49.6787 | 1.41× | 0.6373 | 0.4018 | behind | behind |
| hex_decode | 98.4069 | 78.0600 | 1.26× | 0.9140 | 0.6085 | behind | behind |
| json_parse | 130.0288 | 145.9808 | 0.89× | 20.8547 | 4.3636 | behind | behind |
| blake3_16mb | 3.9155 | 3.6610 | 1.07× | 3.6689 | 5.9946 | lead | lead |
| arena_alloc_20k | 3.0495 | 1.5793 | 1.93× | 0.5901 | 0.5176 | behind | behind |
| interner_100k | 79.4485 | 81.7870 | 0.97× | 10.7472 | 1.6479 | behind | behind |
| bitset_and | 4.4269 | 3.2121 | 1.38× | 0.1805 | 0.2137 | behind | behind |
| map_u64_lookup | 4.1339 | 2.7342 | 1.51× | 1.2529 | 0.9082 | behind | behind |
| map_str_insert | 86.9908 | 105.3456 | 0.83× | 13.9769 | 5.6229 | behind | behind |
| diff_10k | 28.5250 | 18.4217 | 1.55× | 6.7651 | 4.9211 | behind | behind |
| str_push | 47.3786 | 38.2275 | 1.24× | 0.7685 | 1.1113 | behind | behind |
| map_count_words | 385.0159 | 248.8347 | 1.55× | 16.3845 | 13.8072 | behind | behind |
| vec_sort_str | 31.8221 | 29.8088 | 1.07× | 5.4557 | 4.0600 | behind | behind |
| str_join | 377.9312 | 308.4500 | 1.23× | 22.2235 | 24.1623 | behind | behind |
| vec_sort_u64 | 120.7093 | 102.6879 | 1.18× | 4.5547 | 1.8973 | behind | behind |
| bytes_push | 45.9670 | 29.4316 | 1.56× | 4.3747 | 2.4291 | behind | behind |
| map_insert_u64 | 2060.4056 | 3092.1991 | 0.67× | 134.0849 | 39.6855 | behind | behind |
| vec_index_write | 26.1447 | 14.3429 | 1.82× | 1.3392 | 1.3496 | behind | behind |
| vec_push_pop | 116.7842 | 85.3046 | 1.37× | 20.9287 | 7.9711 | behind | behind |
| vec_push | 81.1369 | 62.7989 | 1.29× | 17.9856 | 3.8989 | behind | behind |
| heapsort | 682.7103 | 498.3889 | 1.37× | 150.9681 | 191.5751 | behind | behind |
| nbody | 2974.9599 | 2443.6925 | 1.22× | 169.2820 | 129.1887 | behind | behind |
| particles | 4591.7032 | 840.4936 | 5.46× | 137.5097 | 150.2770 | behind | behind |
| hashmap | 127.3029 | 56.9171 | 2.24× | 24.2517 | 23.0854 | behind | behind |
| ast_enum_fold | 19.8978 | 14.4675 | 1.38× | 6.2780 | 6.2349 | behind | behind |
| closure_hof_chain | 9.3768 | 5.5229 | 1.70× | 1.6120 | 1.6645 | behind | behind |
| fails_propagate | 873.4486 | 1358.1833 | 0.64× | 6.1461 | 4.9610 | behind | behind |
| service_dispatch | 41.2537 | 18.6789 | 2.21× | 9.5764 | 9.4576 | behind | behind |
| alloc_churn_mixed | 1258.6090 | 1382.5968 | 0.91× | 35.5220 | 40.1753 | behind | behind |
| nested_map_vec_mut | 120.5294 | 81.6309 | 1.48× | 7.9043 | 11.1203 | behind | behind |
| bytes_find_any | 3025.7865 | 25.2254 | 119.95× | 23.1556 | 20.1968 | behind | behind |
| utf8_validate_16mb | 174.0314 | 1.8507 | 94.03× | 1.7340 | 1.7932 | behind | behind |
| f64_parse_and_fmt | 9.4251 | 10.4674 | 0.90× | 9.2221 | 6.5733 | behind | behind |
| wire_varint_codec | 1032.7083 | 1519.7368 | 0.68× | 22.8176 | 18.7835 | behind | behind |
| zstd_decompress | 14.6638 | 13.4188 | 1.09× | 7.6820 | 6.7214 | behind | behind |
| sha256_16mb | 14.0904 | 15.4822 | 0.91× | 14.4684 | 15.1888 | behind | behind |
