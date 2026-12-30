# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at cd568bb](https://github.com/xcrap/vela/commit/cd568bbe3e06f954f2c3b9e7f5060c4f2a6af13c) produced the programs in this run. All nine reports record the same five Vela tool hashes. The comparison compilers were Rust 1.101.0 and Blood 0.0.24. Measurements ran serially on a shared Intel Xeon Platinum 8573C.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 4 wins, 3 inconclusive and 20 losses against Rust and 5 wins, 1 inconclusive and 21 losses against Blood. It beat both rivals on `fib`, `lcg`, `vec_index_write` and `tcp`. TCP fanout beat Blood and was inconclusive against Rust.

The separate 41-workload comparison recorded 5 lower, 0 equal and 36 higher medians against Rust and 4 lower, 0 equal and 37 higher medians against Blood. Vela had lower medians than both rivals for `vec_index_write`, `utf8_validate_16mb` and `sha256_16mb`. These medians describe elapsed time only.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 2 / 1 / 10 | 2 / 0 / 11 | 2/13 |
| [Upstream CPU](upstream.json) | 1 / 0 / 2 | 1 / 0 / 2 | 1/3 |
| [Applications](apps.json) | 0 / 1 / 5 | 0 / 1 / 5 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 5 / 0 / 36 | 4 / 0 / 37 | 3/41 |

## Changes since the previous run

The x86-64 backend now keeps values in registers through eligible array loops and inlines a checked vector append when capacity permits. The row loop preserves the original arithmetic, reflection conditions and iteration counts. UTF-8 validation uses fewer classification instructions on supported processors. The allocator skips empty size classes and clears larger blocks in batches.

Portable JSON events now calculate decoded string lengths as they scan. For projected rows the scanner compares the exact spelling of up to 32 keys with the last checked row before reusing column numbers. It still validates each value. The Linux native bridge and the SQLite adapter also switched from C to assembly between these snapshots.

In `vec_index_write`, the source still requests four million writes to a 4,096-word array. The optimizer proves that every write before the final 4,096 will be overwritten without being observed. It executes only the last cycle. The transformation requires a safe masked index and a side-effect-free loop body apart from the store. The compiler keeps the original loop when it cannot establish those conditions. This row measures elimination of redundant work, so it does not represent throughput for four million physical stores.

The benchmark programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

The [previous standalone run](../v0.9-linux-bulk/README.md) provides context. A ratio above 1 means the current Vela median was lower. The runs were collected separately on a shared host, so those ratios are descriptive. All changes in timing, including regressions, appear below.

Vela had lower medians on 34 of 68 rows and higher medians on 34. The following ratios compare successive Vela runs.

| Workload | Clock | Previous ms | Current ms | Previous / current | Outcome this run |
| --- | --- | ---: | ---: | ---: | --- |
| UTF-8 validation, 16 MiB | Elapsed | 2.12 | 1.40 | 1.52× | Lower than both |
| Particles | Elapsed | 406.62 | 201.31 | 2.02× | Higher than both |
| JSON parsing | Elapsed | 166.71 | 21.05 | 7.92× | Lower than Rust, higher than Blood |
| Mixed allocations | Elapsed | 1,265.21 | 292.61 | 4.32× | Higher than both |
| Tokens | CPU | 9.84 | 2.82 | 3.49× | Lost to both |
| Large Tokens | CPU | 478.02 | 82.39 | 5.80× | Lost to both |

Ledger rose from 13.21 to 14.30 ms and Textstat from 61.48 to 66.93 ms. Word-vector push rose from 33.60 to 37.86 ms even with the new inline path. The earlier vector sum lead also disappeared. No isolated before-and-after measurement separated these differences from host variation.

These programs were built before the [socket readiness change](https://github.com/xcrap/vela/commit/7a628aa8bf040090c621f92c9d7d16f04f3a9491). The [Apple Silicon snapshot](../v0.9-mac-standalone/README.md) used another revision and separate hardware.

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the wait4 readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used wait4. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Replay

```sh
for report in bench/results/v0.9-linux-rows/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU milliseconds. [Raw samples](kernels.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 1.1247 | 1.1726 | 0.96× | 3.1376 | 3.1640 | win | win |
| lcg | 0.2974 | 0.3182 | 0.93× | 0.7892 | 0.7899 | win | win |
| remainder | 8.8885 | 9.4435 | 0.94× | 7.5597 | 7.4955 | loss | loss |
| hailstone | 11.4866 | 11.7943 | 0.97× | 3.9518 | 2.9912 | loss | loss |
| strings | 3.6370 | 3.6988 | 0.98× | 3.5968 | 2.4556 | inconclusive | loss |
| structs | 10.6234 | 12.1466 | 0.87× | 4.7595 | 4.7737 | loss | loss |
| heap | 12.8986 | 13.1656 | 0.98× | 3.3461 | 3.3249 | loss | loss |
| modules | 16.9369 | 18.6504 | 0.91× | 1.1302 | 1.1771 | loss | loss |
| signed | 11.2211 | 11.9036 | 0.94× | 2.8898 | 2.9182 | loss | loss |
| smooth | 28.7793 | 30.4167 | 0.95× | 3.5269 | 3.3957 | loss | loss |
| window | 15.8826 | 15.1440 | 1.05× | 3.0537 | 3.0492 | loss | loss |
| counts | 8.7016 | 8.3762 | 1.04× | 3.0410 | 4.1928 | loss | loss |
| packets | 62.8446 | 14.9726 | 4.20× | 1.8823 | 1.7812 | loss | loss |

## Upstream CPU

Median CPU milliseconds. [Raw samples](upstream.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 3.9891 | 4.0965 | 0.97× | 1.3954 | 1.4762 | loss | loss |
| u64_to_str | 311.7767 | 331.5207 | 0.94× | 131.5354 | 63.9169 | loss | loss |
| vec_index_write | 0.0219 | 0.0416 | 0.53× | 1.3734 | 3.0125 | win | win |

## Applications

Median CPU milliseconds. [Raw samples](apps.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 61.4810 | 66.9317 | 0.92× | 10.0499 | 10.2903 | loss | loss |
| ledger | 13.2054 | 14.3013 | 0.92× | 6.9193 | 6.7156 | loss | loss |
| manifest | 18.3928 | 21.3095 | 0.86× | 3.9959 | 4.9180 | loss | loss |
| balance | 19.0601 | 20.7792 | 0.92× | 24.3405 | 25.5905 | inconclusive | inconclusive |
| tokens | 9.8402 | 2.8196 | 3.49× | 2.4283 | 2.0706 | loss | loss |
| expenses | 22.1561 | 22.3798 | 0.99× | 19.5605 | 18.2063 | loss | loss |

## Large Tokens

Median CPU milliseconds. [Raw samples](tokens-large.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 478.0160 | 82.3865 | 5.80× | 16.5860 | 15.3755 | loss | loss |

## TCP

Median CPU milliseconds. [Raw samples](tcp.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 0.9710 | 1.0170 | 0.95× | 2.8270 | 2.8100 | win | win |

## TCP fanout

Median CPU milliseconds. [Raw samples](fanout.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 9.1755 | 9.1090 | 1.01× | 9.1085 | 11.5045 | inconclusive | win |

## HTTP GET

Median CPU milliseconds. [Raw samples](http.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http | 39.0695 | 43.4165 | 0.90× | 24.5805 | 24.8990 | loss | loss |

## HTTP PATCH

Median CPU milliseconds. [Raw samples](structured.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 46.4045 | 49.7250 | 0.93× | 35.2620 | 36.8875 | loss | loss |

## Upstream elapsed

Median elapsed milliseconds. [Raw samples](full.json)

| Workload | Previous Vela | Current Vela | Previous / current | Rust | Blood | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 2.1120 | 1.9468 | 1.08× | 1.9412 | 1.7721 | behind | behind |
| bytes_eq | 1.8270 | 0.9955 | 1.84× | 0.7765 | 0.7007 | behind | behind |
| str_split_lines | 2.4387 | 1.8104 | 1.35× | 1.5958 | 1.5736 | behind | behind |
| u64_to_str | 120.3823 | 79.5721 | 1.51× | 60.9530 | 64.9648 | behind | behind |
| str_to_u64 | 9.6317 | 6.3741 | 1.51× | 4.9151 | 2.6444 | behind | behind |
| hex_encode | 4.1801 | 2.6594 | 1.57× | 0.7689 | 0.3946 | behind | behind |
| hex_decode | 1.7619 | 1.5281 | 1.15× | 0.9653 | 0.6533 | behind | behind |
| json_parse | 166.7102 | 21.0471 | 7.92× | 24.5888 | 4.5748 | lead | behind |
| blake3_16mb | 5.2377 | 4.0215 | 1.30× | 3.6174 | 5.8173 | behind | lead |
| arena_alloc_20k | 1.9184 | 1.4709 | 1.30× | 0.5344 | 0.5720 | behind | behind |
| interner_100k | 115.9781 | 72.7567 | 1.59× | 10.6706 | 1.7125 | behind | behind |
| bitset_and | 3.1532 | 2.8510 | 1.11× | 0.2792 | 0.2056 | behind | behind |
| map_u64_lookup | 1.5604 | 1.2430 | 1.26× | 1.1279 | 1.0201 | behind | behind |
| map_str_insert | 107.1920 | 70.0811 | 1.53× | 14.5430 | 4.4411 | behind | behind |
| diff_10k | 19.1973 | 15.7967 | 1.22× | 6.6428 | 5.2462 | behind | behind |
| str_push | 10.7814 | 11.6669 | 0.92× | 0.7751 | 1.2208 | behind | behind |
| map_count_words | 250.5224 | 215.7178 | 1.16× | 17.5553 | 13.6524 | behind | behind |
| vec_sort_str | 30.1537 | 24.0709 | 1.25× | 4.8107 | 3.6788 | behind | behind |
| str_join | 268.3291 | 144.0553 | 1.86× | 20.2851 | 23.0927 | behind | behind |
| vec_sort_u64 | 20.4532 | 14.1710 | 1.44× | 4.2494 | 1.8786 | behind | behind |
| bytes_push | 25.7831 | 16.0140 | 1.61× | 4.1881 | 2.4300 | behind | behind |
| map_insert_u64 | 98.4999 | 77.9214 | 1.26× | 131.4603 | 39.6557 | lead | behind |
| vec_index_write | 0.0251 | 0.0235 | 1.07× | 1.4163 | 1.4875 | lead | lead |
| vec_push_pop | 52.0860 | 62.6301 | 0.83× | 22.8957 | 7.4939 | behind | behind |
| vec_push | 33.5971 | 37.8621 | 0.89× | 17.5883 | 4.4011 | behind | behind |
| heapsort | 438.9760 | 465.6843 | 0.94× | 148.6464 | 196.5678 | behind | behind |
| nbody | 1687.3488 | 1857.2267 | 0.91× | 156.5724 | 104.4645 | behind | behind |
| particles | 406.6166 | 201.3086 | 2.02× | 129.3973 | 140.6963 | behind | behind |
| hashmap | 41.8645 | 41.9810 | 1.00× | 25.7032 | 23.2388 | behind | behind |
| ast_enum_fold | 12.3036 | 13.1630 | 0.93× | 6.9097 | 6.2972 | behind | behind |
| closure_hof_chain | 5.0741 | 5.1943 | 0.98× | 1.7825 | 1.7683 | behind | behind |
| fails_propagate | 27.4737 | 28.7789 | 0.95× | 6.7085 | 4.8065 | behind | behind |
| service_dispatch | 17.1263 | 17.3506 | 0.99× | 9.7119 | 9.9955 | behind | behind |
| alloc_churn_mixed | 1265.2088 | 292.6105 | 4.32× | 35.5310 | 40.6549 | behind | behind |
| nested_map_vec_mut | 82.9091 | 52.0160 | 1.59× | 8.5551 | 11.1779 | behind | behind |
| bytes_find_any | 28.4320 | 25.3508 | 1.12× | 23.9602 | 19.1987 | behind | behind |
| utf8_validate_16mb | 2.1209 | 1.3986 | 1.52× | 2.1067 | 2.0481 | lead | lead |
| f64_parse_and_fmt | 10.5276 | 9.5661 | 1.10× | 9.0207 | 6.4347 | behind | behind |
| wire_varint_codec | 160.7133 | 174.7496 | 0.92× | 22.5915 | 20.4355 | behind | behind |
| zstd_decompress | 12.4802 | 12.7679 | 0.98× | 7.5384 | 6.3688 | behind | behind |
| sha256_16mb | 13.7783 | 14.0817 | 0.98× | 14.5643 | 14.7112 | lead | lead |
