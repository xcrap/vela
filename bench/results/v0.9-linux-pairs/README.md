# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at d4f32a6](https://github.com/xcrap/vela/commit/d4f32a6874912249080036693cd8344c0159cd55) produced the programs in this run. All nine reports record the same five Vela tool hashes. The comparison compilers were Rust 1.101.0 and Blood 0.0.24. Measurements ran serially on a shared Intel Xeon Platinum 8573C.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 2 wins, 2 inconclusive and 23 losses against Rust. Against Blood it recorded 2 wins, 1 inconclusive and 24 losses. Only `fib` and `lcg` beat both rivals. Balance moved from a win over both in the previous run to inconclusive against both.

The separate 41-workload elapsed-time comparison recorded 4 lower, 0 equal and 37 higher medians against Rust and 3 lower, 0 equal and 38 higher medians against Blood. Vela had lower medians than both rivals for `bytes_eq`, `blake3_16mb` and `utf8_validate_16mb`. The BLAKE3 row uses an external C provider. These descriptive results provide no strict CPU verdict.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 2 / 0 / 11 | 2 / 0 / 11 | 2/13 |
| [Upstream CPU](upstream.json) | 0 / 0 / 3 | 0 / 0 / 3 | 0/3 |
| [Applications](apps.json) | 0 / 2 / 4 | 0 / 1 / 5 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP fanout](fanout.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 4 / 0 / 37 | 3 / 0 / 38 | 3/41 |

## Changes since the previous run

The compiler now returns flat scalar pairs in two registers and can use stack storage for temporary decimal strings. The optimizer advances pointers through eligible guarded loops and branches directly when a comparison result has no further uses. The runtime stores ordered integer maps densely and clears recycled memory in batches. The benchmark sources are unchanged. The new text builder, generated JSON modules and incremental checks are outside the timed workloads.

The [previous standalone run](../v0.9-linux-registers/README.md) provides context. A ratio above 1 means the current Vela median was lower. The runs were collected separately on a shared host, so those ratios are descriptive. All changes in timing, including regressions, appear below.

Of the 68 Vela medians, 36 were higher than in the previous run. Textstat rose from 71.14 to 90.39 ms and Counts from 89.68 to 97.32 ms. Large Tokens still used 542.29 ms of CPU time, compared with 18.07 for Rust and 15.48 for Blood. Ledger improved from 24.13 to 17.79 ms and remained behind both rivals.

In the elapsed suite, Particles fell from 840.49 to 420.69 ms. Integer map insertion fell from 3,092.20 to 95.76 ms, ahead of Rust and behind Blood. The UTF-8 lead over Blood was about 0.04 ms on 16 MB. A repeat run would help establish whether that gap persists.

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-pairs/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 1.2602 | 1.3408 | 0.94× | 3.1705 | 3.1275 | win | win |
| lcg | 0.3058 | 0.3277 | 0.93× | 0.7903 | 0.8091 | win | win |
| remainder | 8.8998 | 9.6045 | 0.93× | 8.3252 | 7.9295 | loss | loss |
| hailstone | 15.1498 | 11.5216 | 1.31× | 4.1494 | 3.1346 | loss | loss |
| strings | 82.6818 | 87.2514 | 0.95× | 3.8399 | 2.5549 | loss | loss |
| structs | 12.5548 | 12.5786 | 1.00× | 5.0301 | 4.7183 | loss | loss |
| heap | 14.6511 | 16.0950 | 0.91× | 3.2381 | 3.3842 | loss | loss |
| modules | 16.0069 | 16.1776 | 0.99× | 1.1468 | 1.2072 | loss | loss |
| signed | 15.5418 | 16.8988 | 0.92× | 2.9485 | 2.9307 | loss | loss |
| smooth | 28.8213 | 30.4937 | 0.95× | 3.6040 | 3.4720 | loss | loss |
| window | 14.9951 | 16.4321 | 0.91× | 3.2041 | 3.2310 | loss | loss |
| counts | 89.6794 | 97.3249 | 0.92× | 3.3161 | 4.5258 | loss | loss |
| packets | 65.8593 | 70.7679 | 0.93× | 1.9545 | 1.8283 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 14.9759 | 16.5481 | 0.90× | 1.8265 | 1.6589 | loss | loss |
| u64_to_str | 3161.4874 | 368.8669 | 8.57× | 135.1039 | 65.4123 | loss | loss |
| vec_index_write | 13.8717 | 15.0213 | 0.92× | 1.3961 | 3.2882 | loss | loss |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 71.1410 | 90.3874 | 0.79× | 11.3553 | 12.4352 | loss | loss |
| ledger | 24.1328 | 17.7889 | 1.36× | 10.5355 | 8.6048 | loss | loss |
| manifest | 21.2099 | 24.3946 | 0.87× | 5.0553 | 5.0512 | loss | loss |
| balance | 19.5720 | 21.8271 | 0.90× | 24.4743 | 24.0637 | inconclusive | inconclusive |
| tokens | 9.1091 | 8.8102 | 1.03× | 2.3033 | 2.1544 | loss | loss |
| expenses | 20.6767 | 22.3284 | 0.93× | 20.3742 | 18.6373 | inconclusive | loss |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 581.7905 | 542.2915 | 1.07× | 18.0665 | 15.4840 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 16.1850 | 16.1555 | 1.00× | 3.1335 | 2.6740 | loss | loss |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 69.1000 | 70.5830 | 0.98× | 9.4745 | 11.6195 | loss | loss |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 48.6540 | 44.5560 | 1.09× | 24.9845 | 25.3720 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 54.7560 | 49.9945 | 1.10× | 35.1480 | 35.3480 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 15.9099 | 15.9651 | 1.00× | 1.6285 | 1.9453 | behind | behind |
| bytes_eq | 0.8213 | 0.7509 | 1.09× | 0.7731 | 0.9299 | lead | lead |
| str_split_lines | 36.6040 | 41.7667 | 0.88× | 1.6213 | 1.5670 | behind | behind |
| u64_to_str | 2426.9037 | 83.6344 | 29.02× | 61.6715 | 64.8446 | behind | behind |
| str_to_u64 | 66.3953 | 6.2281 | 10.66× | 5.1771 | 2.3733 | behind | behind |
| hex_encode | 49.6787 | 51.1891 | 0.97× | 0.6628 | 0.4873 | behind | behind |
| hex_decode | 78.0600 | 79.6870 | 0.98× | 0.8831 | 0.6092 | behind | behind |
| json_parse | 145.9808 | 149.7068 | 0.98× | 21.8545 | 4.5546 | behind | behind |
| blake3_16mb | 3.6610 | 3.6798 | 0.99× | 3.8305 | 6.0490 | lead | lead |
| arena_alloc_20k | 1.5793 | 1.5612 | 1.01× | 0.5749 | 0.5321 | behind | behind |
| interner_100k | 81.7870 | 90.1728 | 0.91× | 10.8585 | 2.1404 | behind | behind |
| bitset_and | 3.2121 | 2.6539 | 1.21× | 0.1733 | 0.2245 | behind | behind |
| map_u64_lookup | 2.7342 | 1.3875 | 1.97× | 1.1225 | 0.8969 | behind | behind |
| map_str_insert | 105.3456 | 79.6208 | 1.32× | 13.6477 | 4.3853 | behind | behind |
| diff_10k | 18.4217 | 17.5822 | 1.05× | 6.4713 | 4.6902 | behind | behind |
| str_push | 38.2275 | 39.0943 | 0.98× | 0.7448 | 1.1729 | behind | behind |
| map_count_words | 248.8347 | 221.4477 | 1.12× | 17.4069 | 13.8550 | behind | behind |
| vec_sort_str | 29.8088 | 29.9457 | 1.00× | 4.8749 | 4.0620 | behind | behind |
| str_join | 308.4500 | 265.1143 | 1.16× | 24.1348 | 32.5604 | behind | behind |
| vec_sort_u64 | 102.6879 | 114.6612 | 0.90× | 7.0391 | 2.1401 | behind | behind |
| bytes_push | 29.4316 | 29.9468 | 0.98× | 4.5231 | 2.7992 | behind | behind |
| map_insert_u64 | 3092.1991 | 95.7597 | 32.29× | 138.8207 | 42.3351 | lead | behind |
| vec_index_write | 14.3429 | 16.0192 | 0.90× | 1.3275 | 1.3492 | behind | behind |
| vec_push_pop | 85.3046 | 90.7291 | 0.94× | 24.1440 | 8.4800 | behind | behind |
| vec_push | 62.7989 | 65.5928 | 0.96× | 19.8989 | 5.6126 | behind | behind |
| heapsort | 498.3889 | 501.6925 | 0.99× | 157.9433 | 192.0671 | behind | behind |
| nbody | 2443.6925 | 1858.4754 | 1.31× | 141.4925 | 101.2901 | behind | behind |
| particles | 840.4936 | 420.6891 | 2.00× | 118.9515 | 130.5540 | behind | behind |
| hashmap | 56.9171 | 52.2958 | 1.09× | 22.6666 | 19.8285 | behind | behind |
| ast_enum_fold | 14.4675 | 13.3771 | 1.08× | 6.2812 | 6.2406 | behind | behind |
| closure_hof_chain | 5.5229 | 5.1828 | 1.07× | 1.6822 | 1.5884 | behind | behind |
| fails_propagate | 1358.1833 | 28.1135 | 48.31× | 5.7840 | 4.6510 | behind | behind |
| service_dispatch | 18.6789 | 18.5074 | 1.01× | 9.2988 | 9.5057 | behind | behind |
| alloc_churn_mixed | 1382.5968 | 1367.2649 | 1.01× | 35.9404 | 38.6005 | behind | behind |
| nested_map_vec_mut | 81.6309 | 91.2600 | 0.89× | 8.7980 | 11.5539 | behind | behind |
| bytes_find_any | 25.2254 | 25.9063 | 0.97× | 22.8561 | 17.7635 | behind | behind |
| utf8_validate_16mb | 1.8507 | 1.7331 | 1.07× | 1.8214 | 1.7725 | lead | lead |
| f64_parse_and_fmt | 10.4674 | 9.8772 | 1.06× | 9.4530 | 6.4348 | behind | behind |
| wire_varint_codec | 1519.7368 | 168.1272 | 9.04× | 20.9432 | 18.3024 | behind | behind |
| zstd_decompress | 13.4188 | 11.6038 | 1.16× | 6.7978 | 6.3168 | behind | behind |
| sha256_16mb | 15.4822 | 13.9371 | 1.11× | 13.2772 | 13.3310 | behind | behind |
