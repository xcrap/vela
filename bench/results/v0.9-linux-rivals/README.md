# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `fbdaf50`](https://github.com/xcrap/vela/commit/fbdaf507725197ac72c8be414e10886dc4c739b6), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **10 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 11 wins, 14 inconclusive and 2 losses. Against Rust, it recorded 13 wins, 14 inconclusive and 0 losses.

In the separate elapsed run, Blood had the lowest median on 24 of 41 workloads, Vela on 11 and Rust on 6. Elapsed times describe these runs only. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## What the two schedules show

- **Conditional fold** led both rivals in both schedules. On one CPU, Vela took 0.918 ms, Blood 1.652 ms and Rust 2.035 ms.
- **Unsigned integer parsing** led both in the full run. On one CPU, Blood edged Vela by 0.023 ms. Byte search went the other way, with Blood first in the full run and Vela first on one CPU.
- **Mixed allocation** trailed both on both schedules. The one-CPU repeat took 59.54 ms for Vela, 43.60 ms for Blood and 34.94 ms for Rust. Measure the cost of reserving, clearing and reusing storage separately before changing growth policy.
- **N-body and JSON events** finished behind Blood and ahead of Rust on both schedules. On one CPU, Vela took 18.3% longer than Blood for N-body and 18.8% longer for JSON events.
- **Hailstone and integer formatting** were the two strict CPU losses to Blood. The other strict comparisons with no win against both were inconclusive against at least one rival.

The largest relative deficit in the full run was **hex encoding**. For 2 MiB of input, Vela took 4.420 ms, Rust 1.422 ms and Blood 0.169 ms. The timed Vela operation includes allocating a 4 MiB string, writing the encoded bytes and reading every 97th byte for the checksum. These timings do not isolate the cost of each step.

## Compiler changes

- The x86-64 backend can lower a conditional integer fold to a conditional move and a neutral operand. It checks register use and control flow first. It leaves branches around loads, division and other potentially failing operations.
- Indexed call arguments can stay in registers across the second bounds check. Both original spills and failure paths remain available, including when a spill aliases a length.
- For a checked span of one to nineteen digits, AVX-512F/BW/VL can validate and combine decimal digits in a masked vector. Longer spans use the existing overflow checks.
- AVX2 can test 32 candidate starts for a 4–16 byte needle or compare 128 bytes for equality at a time. Short tails retain the SSE2 and scalar paths. The runtime checks processor features and OS register support before dispatch.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 8 / 5 / 0 | 7 / 5 / 1 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 2 / 4 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP GET](http.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 21 / 0 / 20 | 11 / 0 / 30 | 11/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `closure_hof_chain` | 0.7832 | 1.6097 | 1.5548 | 0.9177 | 1.6523 | 2.0345 |
| `bytes_eq` | 0.7305 | 0.6545 | 0.6730 | 1.1079 | 1.0414 | 1.1317 |
| `bytes_find_any` | 17.4180 | 14.4049 | 19.7651 | 15.0800 | 17.3088 | 22.2790 |
| `str_to_u64` | 2.3014 | 2.8661 | 5.2739 | 1.9732 | 1.9502 | 4.1781 |
| `u64_to_str` | 72.0893 | 60.4973 | 84.3294 | 73.8054 | 71.5927 | 77.5313 |
| `vec_push` | 7.2645 | 5.5721 | 26.2611 | 6.8788 | 4.3489 | 23.0850 |
| `vec_push_pop` | 8.0957 | 5.7100 | 23.1968 | 9.6721 | 8.4430 | 26.4569 |
| `alloc_churn_mixed` | 52.2877 | 39.4104 | 34.4705 | 59.5395 | 43.5976 | 34.9415 |
| `nbody` | 135.9001 | 104.3027 | 160.8357 | 144.8827 | 122.4571 | 169.4662 |
| `json_parse` | 10.6614 | 7.0478 | 37.2915 | 10.0863 | 8.4933 | 41.7578 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9212 | 3.5281 | 3.7566 | win | win |
| `lcg` | 0.3245 | 0.8814 | 0.8455 | win | win |
| `remainder` | 6.6512 | 8.0408 | 7.9520 | inconclusive | inconclusive |
| `hailstone` | 2.8931 | 2.7285 | 2.5277 | inconclusive | loss |
| `strings` | 0.9255 | 4.3324 | 2.8431 | win | win |
| `structs` | 4.7486 | 7.0230 | 6.4986 | win | win |
| `heap` | 1.5720 | 3.4303 | 3.6363 | win | win |
| `modules` | 0.0856 | 0.7600 | 0.7009 | win | win |
| `signed` | 2.9420 | 2.8268 | 2.8582 | inconclusive | inconclusive |
| `smooth` | 3.9136 | 3.6036 | 3.5482 | inconclusive | inconclusive |
| `window` | 3.9934 | 3.5325 | 3.5263 | inconclusive | inconclusive |
| `counts` | 2.6522 | 4.8661 | 5.3605 | win | win |
| `packets` | 1.0957 | 2.0903 | 2.1155 | win | inconclusive |
| `vec_sum_i64` | 2.7204 | 2.8656 | 3.0542 | inconclusive | inconclusive |
| `u64_to_str` | 79.5096 | 162.2846 | 67.8185 | win | loss |
| `vec_index_write` | 0.0107 | 1.8024 | 3.8423 | win | win |
| `textstat` | 16.6284 | 13.6601 | 13.7294 | inconclusive | inconclusive |
| `ledger` | 11.2583 | 8.6378 | 8.9585 | inconclusive | inconclusive |
| `manifest` | 3.8946 | 5.3142 | 5.3952 | inconclusive | win |
| `balance` | 26.3815 | 30.2952 | 29.6859 | inconclusive | inconclusive |
| `tokens` | 0.9272 | 2.5237 | 2.3628 | win | win |
| `expenses` | 18.3085 | 19.5387 | 20.7698 | inconclusive | inconclusive |
| `tokens-large` | 19.3360 | 22.9920 | 19.9210 | inconclusive | inconclusive |
| `tcp` | 1.2120 | 2.9365 | 3.0060 | win | win |
| `fanout` | 10.3020 | 9.8690 | 12.7855 | inconclusive | inconclusive |
| `http` | 19.5610 | 22.0615 | 22.6635 | win | inconclusive |
| `http-patch` | 34.8500 | 43.0665 | 41.0995 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.1826 | 2.2978 | 2.9233 | lead | lead |
| `bytes_eq` | 0.7305 | 0.6730 | 0.6545 | behind | behind |
| `str_split_lines` | 0.8628 | 1.7368 | 1.6468 | lead | lead |
| `u64_to_str` | 72.0893 | 84.3294 | 60.4973 | lead | behind |
| `str_to_u64` | 2.3014 | 5.2739 | 2.8661 | lead | lead |
| `hex_encode` | 4.4196 | 1.4216 | 0.1690 | behind | behind |
| `hex_decode` | 2.1122 | 0.5469 | 0.3775 | behind | behind |
| `json_parse` | 10.6614 | 37.2915 | 7.0478 | lead | behind |
| `blake3_16mb` | 5.2056 | 6.2319 | 9.0586 | lead | lead |
| `arena_alloc_20k` | 0.6020 | 0.6959 | 0.7353 | lead | lead |
| `interner_100k` | 27.9337 | 21.7341 | 3.1389 | behind | behind |
| `bitset_and` | 0.0531 | 0.1012 | 0.0852 | lead | lead |
| `map_u64_lookup` | 0.7288 | 2.6928 | 1.3611 | lead | lead |
| `map_str_insert` | 43.2320 | 31.3068 | 8.6724 | behind | behind |
| `diff_10k` | 12.4765 | 7.8269 | 7.4611 | behind | behind |
| `str_push` | 7.7255 | 0.6363 | 0.9567 | behind | behind |
| `map_count_words` | 43.9798 | 18.7313 | 19.0418 | behind | behind |
| `vec_sort_str` | 14.9581 | 5.1224 | 3.9751 | behind | behind |
| `str_join` | 45.2453 | 26.4173 | 30.1297 | behind | behind |
| `vec_sort_u64` | 10.2156 | 4.8793 | 2.1189 | behind | behind |
| `bytes_push` | 17.7410 | 4.1042 | 3.1349 | behind | behind |
| `map_insert_u64` | 63.1569 | 180.5883 | 55.2198 | lead | behind |
| `vec_index_write` | 0.0603 | 2.1644 | 1.5217 | lead | lead |
| `vec_push_pop` | 8.0957 | 23.1968 | 5.7100 | lead | behind |
| `vec_push` | 7.2645 | 26.2611 | 5.5721 | lead | behind |
| `heapsort` | 342.6785 | 688.7416 | 302.1885 | lead | behind |
| `nbody` | 135.9001 | 160.8357 | 104.3027 | lead | behind |
| `particles` | 118.9328 | 683.0039 | 155.1607 | lead | lead |
| `hashmap` | 63.2391 | 40.4123 | 37.5577 | behind | behind |
| `ast_enum_fold` | 16.7889 | 7.8330 | 9.9059 | behind | behind |
| `closure_hof_chain` | 0.7832 | 1.5548 | 1.6097 | lead | lead |
| `fails_propagate` | 14.1253 | 5.4342 | 5.5193 | behind | behind |
| `service_dispatch` | 9.1002 | 10.9382 | 9.0061 | lead | behind |
| `alloc_churn_mixed` | 52.2877 | 34.4705 | 39.4104 | behind | behind |
| `nested_map_vec_mut` | 37.2185 | 18.2543 | 15.1574 | behind | behind |
| `bytes_find_any` | 17.4180 | 19.7651 | 14.4049 | lead | behind |
| `utf8_validate_16mb` | 1.0717 | 1.2653 | 1.1373 | lead | lead |
| `f64_parse_and_fmt` | 8.8082 | 7.9335 | 6.2552 | behind | behind |
| `wire_varint_codec` | 92.7827 | 17.4938 | 15.0423 | behind | behind |
| `zstd_decompress` | 11.3174 | 8.2625 | 5.7967 | behind | behind |
| `sha256_16mb` | 12.9193 | 13.5994 | 11.2851 | lead | behind |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-rivals
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the ten-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
