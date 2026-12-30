# Vela 0.9 development · standalone compiler on Linux x86-64

These measurements use the self-hosted Vela compiler, optimizer and linker. All nine reports record the same five tool hashes. Each worker ran directly on an Intel Xeon Platinum 8573C in a shared Linux environment. Rust 1.101.0 and Blood 0.0.24 compiled the comparison programs. The reference Vela compiler did not produce any of the timed programs.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela had one win, one inconclusive result and 25 losses against Rust. Against Blood it had one inconclusive result and 26 losses. Balance beat Rust. No workload beat both rivals. For elapsed time, only BLAKE3 finished ahead of Blood, and Rust was faster on all 41 rows.

The largest gaps include integer formatting, byte processing and floating-point loops. The 16 MiB UTF-8 check took 174.03 ms in Vela, 1.71 ms in Rust and 2.12 ms in Blood. Particles took 4,591.70 ms in Vela, 119.96 ms in Rust and 134.72 ms in Blood. Ledger used 135.63 ms of CPU in Vela, 7.00 ms in Rust and 6.89 ms in Blood. These results describe this standalone build only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A single run describes this machine and cannot establish a repeat win.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 0 / 1 / 12 | 0 / 0 / 13 | 0/13 |
| [Upstream CPU](upstream.json) | 0 / 0 / 3 | 0 / 0 / 3 | 0/3 |
| [Applications](apps.json) | 1 / 0 / 5 | 0 / 1 / 5 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP fanout](fanout.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 0 / 0 / 41 | 1 / 0 / 40 | 0/41 |

## Method

The [comparison commands](../../README.md#native-linux-x86-64) use the native Linux x86-64 host with `VELA_DRIVER=self-hosted`. The [standalone optimizer](../../../packages/vela/bootstrap/core/optimize.vel) can combine 64 iterations of eligible wrapping integer recurrences. It also promotes frame slots and removes short-lived stack transfers. The native linker translates a shared ARM64 instruction listing to x86-64 using a register bank. This path lacks many transformations of the older reference backend.

The compiler and benchmark integration are in [59ffed0](https://github.com/xcrap/vela/commit/59ffed0b103af5c1b6097d97f80ad9eb9e2fa0be). The [adapter build fix](https://github.com/xcrap/vela/commit/24a382c0a5a3db4fcdf474eab7829ddf866c9be9) removed a header dependency for ordinary native links and restored an option diagnostic. The upstream drivers do not link that adapter. The reports carry each measured build’s exact tool hashes and source fingerprints. The loopback and large Tokens runs used the app harness at [561f0f6](https://github.com/xcrap/vela/commit/561f0f6670d9de75b21363f51c4ec84a67d47175). The complete six-app run used [1b68186](https://github.com/xcrap/vela/commit/1b68186cf357e8efb01148f5b9d16b2be41ec949).

The kernel suite verified 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. C provides a fourth measurement in the raw report. The 41-row suite checked each result and measured all six language orders with five samples in each worker process.

The application and network comparisons include process startup and use 30 rounds. Every order appears five times. HTTP uses a shared standalone Vela client, varying the response counter. TCP and fanout compare independent programs. Large Tokens uses a separate synthetic 30,000-entry export. The pinned Web server suite requires macOS measurement facilities and llhttp and is excluded here.

A strict CPU win needs at least 3% lower median CPU time and a significant two-sided paired sign test. The tests retain the original family corrections. Build times are incidental observations. Two six-app attempts stopped when Linux reported zero user and system CPU time via `wait4` for a short Blood Tokens child. The complete six-app suite used `--process-clock` for all three languages throughout a fresh 30-round run. Each sample also records the `wait4` reading. Large Tokens and the network suites used `wait4`. In the completed run, the process clock and the wait4 readings differed by less than 1.9 microseconds for all 540 samples. No timing was imputed and the performance thresholds stayed fixed.

To replay from the repository root, run the following command for each file separately.

```sh
for report in bench/results/v0.9-linux-self-hosted/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 7.3105 | 3.2915 | 3.2936 | loss | loss |
| lcg | 0.9010 | 0.8223 | 0.8196 | inconclusive | loss |
| remainder | 10.2784 | 8.3552 | 8.4146 | loss | loss |
| hailstone | 17.8389 | 4.1717 | 3.1850 | loss | loss |
| strings | 68.7835 | 3.9884 | 2.5403 | loss | loss |
| structs | 2792.0022 | 4.8054 | 4.7411 | loss | loss |
| heap | 49.0815 | 3.2833 | 3.3811 | loss | loss |
| modules | 31.5097 | 1.1718 | 1.2098 | loss | loss |
| signed | 41.9208 | 2.9485 | 2.9772 | loss | loss |
| smooth | 74.7563 | 3.5363 | 3.6398 | loss | loss |
| window | 66.6660 | 3.3466 | 3.3881 | loss | loss |
| counts | 53.1825 | 3.3492 | 4.4900 | loss | loss |
| packets | 76.5035 | 1.9721 | 1.8356 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 27.4423 | 1.4933 | 1.3893 | loss | loss |
| u64_to_str | 2520.4599 | 118.8466 | 59.7956 | loss | loss |
| vec_index_write | 23.7738 | 1.2875 | 3.7571 | loss | loss |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| textstat | 115.9715 | 9.7141 | 10.9790 | loss | loss |
| ledger | 135.6345 | 7.0018 | 6.8929 | loss | loss |
| manifest | 37.2673 | 3.6273 | 3.8607 | loss | loss |
| balance | 19.8392 | 22.4957 | 22.1471 | win | inconclusive |
| tokens | 18.9591 | 2.6089 | 2.5863 | loss | loss |
| expenses | 26.4419 | 19.1282 | 18.0436 | loss | loss |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| tokens-large | 726.0390 | 17.2660 | 15.2320 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| tcp | 32.2430 | 3.2535 | 3.0110 | loss | loss |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| fanout | 131.0875 | 9.3155 | 11.4065 | loss | loss |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| http | 77.5960 | 58.0705 | 56.8575 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| http-patch | 114.1105 | 99.1425 | 99.7460 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Vela | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 27.7914 | 1.3622 | 1.3335 | behind | behind |
| bytes_eq | 83.9336 | 0.7149 | 0.7079 | behind | behind |
| str_split_lines | 55.2318 | 1.4498 | 1.6454 | behind | behind |
| u64_to_str | 2236.1823 | 60.0868 | 60.3078 | behind | behind |
| str_to_u64 | 232.7971 | 4.6382 | 2.3944 | behind | behind |
| hex_encode | 70.1849 | 0.5660 | 0.4045 | behind | behind |
| hex_decode | 98.4069 | 0.7817 | 0.5134 | behind | behind |
| json_parse | 130.0288 | 20.8727 | 3.9677 | behind | behind |
| blake3_16mb | 3.9155 | 3.9048 | 6.5461 | behind | lead |
| arena_alloc_20k | 3.0495 | 0.5721 | 0.5230 | behind | behind |
| interner_100k | 79.4485 | 9.8715 | 1.5242 | behind | behind |
| bitset_and | 4.4269 | 0.1956 | 0.1936 | behind | behind |
| map_u64_lookup | 4.1339 | 1.1200 | 0.9156 | behind | behind |
| map_str_insert | 86.9908 | 12.9295 | 4.1492 | behind | behind |
| diff_10k | 28.5250 | 6.0997 | 4.7863 | behind | behind |
| str_push | 47.3786 | 0.7564 | 1.1778 | behind | behind |
| map_count_words | 385.0159 | 16.3683 | 13.5234 | behind | behind |
| vec_sort_str | 31.8221 | 3.9518 | 3.6120 | behind | behind |
| str_join | 377.9312 | 19.8450 | 23.2882 | behind | behind |
| vec_sort_u64 | 120.7093 | 4.1417 | 1.8236 | behind | behind |
| bytes_push | 45.9670 | 4.1265 | 2.4157 | behind | behind |
| map_insert_u64 | 2060.4056 | 129.6609 | 37.5629 | behind | behind |
| vec_index_write | 26.1447 | 1.3864 | 1.3518 | behind | behind |
| vec_push_pop | 116.7842 | 21.1537 | 7.5954 | behind | behind |
| vec_push | 81.1369 | 16.7945 | 3.9281 | behind | behind |
| heapsort | 682.7103 | 142.8022 | 186.7510 | behind | behind |
| nbody | 2974.9599 | 142.2531 | 98.0513 | behind | behind |
| particles | 4591.7032 | 119.9591 | 134.7178 | behind | behind |
| hashmap | 127.3029 | 23.0017 | 20.7580 | behind | behind |
| ast_enum_fold | 19.8978 | 6.0153 | 6.3595 | behind | behind |
| closure_hof_chain | 9.3768 | 1.6805 | 1.5815 | behind | behind |
| fails_propagate | 873.4486 | 5.8398 | 4.5405 | behind | behind |
| service_dispatch | 41.2537 | 9.8844 | 9.1976 | behind | behind |
| alloc_churn_mixed | 1258.6090 | 33.2582 | 39.0735 | behind | behind |
| nested_map_vec_mut | 120.5294 | 7.8358 | 10.8115 | behind | behind |
| bytes_find_any | 3025.7865 | 23.4298 | 17.7784 | behind | behind |
| utf8_validate_16mb | 174.0314 | 1.7134 | 2.1177 | behind | behind |
| f64_parse_and_fmt | 9.4251 | 9.0150 | 6.6244 | behind | behind |
| wire_varint_codec | 1032.7083 | 23.3916 | 18.3228 | behind | behind |
| zstd_decompress | 14.6638 | 6.5902 | 6.5467 | behind | behind |
| sha256_16mb | 14.0904 | 13.8934 | 13.2515 | behind | behind |
