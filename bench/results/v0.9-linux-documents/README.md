# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `5ab1322`](https://github.com/xcrap/vela/commit/5ab13227a0ea76a8d5e6760d0da74361371dfe37), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **14 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 16 wins, 11 inconclusive and 0 losses. Against Rust, it recorded 15 wins, 12 inconclusive and 0 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 26 workloads, Blood on 12 and Rust on 3. Vela had lower medians than Blood on 27 of 41 and Rust on 34 of 41. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## What changed

- The [stream reader](../../homepage/streams/stream.vel) now asks the [JSON package](../../../packages/vela-json/src/portable.vel) to read a complete value. The [x86-64 implementation](../../../packages/vela/native/x86members.vel) tracks nested arrays and objects with one closing delimiter per level. It commits the 13 totals together after the entire value passes validation. A number requiring exact conversion sends the value back to the portable reader. The driver checks for trailing data.
- The [file reader](../../../packages/vela/native/x86scan.vel) checks for zero bytes while validating UTF-8 in large buffers. It selects AVX2 or AVX-512 when available and keeps the SSE2 path for older processors.
- The [decimal scanner](../../../packages/vela/native/x86json.vel) checks a short fixed-point prefix in parallel with the next 16 bytes. It requires a complete window and falls back for exponents and longer values. All 611,126 binary64 results matched Python bit for bit in input order.
- The [Vela codec driver](../../homepage/media/codec.vel) reads each original file in full through a reusable 512 KiB window before decompression. For compression it asks Linux for a huge page for the match table. The kernel can decline. Vela and Rust use the same libdeflate adapter, with the default allocator in Rust. Blood uses its own codec.

## How to read the other comparisons

- The [Zstandard adapter](../../upstream/full/zstd.md) requests transparent huge pages for full pages of large Linux output buffers when the first frame declares a size that fits. The operating system can ignore the hint. The timed operation includes the request, decoding, allocation and the full checksum. Vela uses a native C decoder. This result measures library integration as well as Vela code.
- The `diff_10k` port checks whether every possible line match is unique and ordered. In that case it can mark gaps directly. This input qualifies. Rust and Blood run Myers, as Vela still does for ambiguous matches. This row includes an algorithmic difference. The [edit tests](../../upstream/full/test_ports.py) compare all marks against an independent Myers implementation.

We kept the existing inputs, rival programs and verdict rules. The Linux JSON writing runs target 128 MiB of additional work per sample for every language. We also ran the extended and numeric JSON readers separately.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 8 / 5 / 0 | 9 / 4 / 0 | 8/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 3 / 3 / 0 | 3 / 3 / 0 | 3/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 34 / 0 / 7 | 27 / 0 / 14 | 26/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `interner_100k` | 1.4342 | 2.6973 | 22.2636 | 1.3737 | 2.4959 | 15.9021 |
| `map_str_insert` | 16.3426 | 8.3317 | 34.7012 | 6.0358 | 5.4140 | 17.7919 |
| `map_count_words` | 18.3838 | 26.2676 | 24.6592 | 11.2695 | 14.6272 | 14.8091 |
| `map_insert_u64` | 69.3412 | 66.1388 | 202.5289 | 42.9865 | 47.7636 | 142.7666 |
| `nested_map_vec_mut` | 11.1001 | 11.4823 | 13.1852 | 9.8061 | 12.6258 | 14.2476 |
| `hashmap` | 30.3048 | 30.7452 | 31.3936 | 35.0225 | 32.6160 | 34.0815 |
| `vec_sort_str` | 3.1846 | 4.4904 | 5.9339 | 1.7573 | 2.8948 | 4.1673 |
| `vec_sort_u64` | 3.9834 | 2.4560 | 5.4848 | 2.3545 | 1.4116 | 3.3648 |
| `wire_varint_codec` | 27.1143 | 15.5981 | 21.5839 | 17.3311 | 15.5947 | 20.1324 |
| `diff_10k` | 4.8930 | 10.2867 | 12.1081 | 2.9209 | 5.8196 | 7.6611 |
| `ast_enum_fold` | 13.9915 | 5.0425 | 5.1295 | 12.6196 | 5.3934 | 5.3007 |
| `fails_propagate` | 12.6777 | 5.6545 | 5.2426 | 14.1201 | 8.0885 | 5.8407 |
| `alloc_churn_mixed` | 24.9940 | 42.0280 | 30.3944 | 26.3497 | 40.5712 | 30.8648 |
| `arena_alloc_20k` | 0.5473 | 0.6116 | 0.5648 | 0.5715 | 0.6080 | 0.5770 |
| `nbody` | 71.9897 | 109.5565 | 140.1676 | 75.6908 | 107.4834 | 136.1744 |
| `hex_encode` | 0.1918 | 0.2385 | 0.2866 | 0.2111 | 0.1846 | 0.3111 |
| `hex_decode` | 0.1728 | 0.3975 | 0.5980 | 0.2066 | 0.3382 | 0.4553 |
| `str_push` | 0.1654 | 1.4734 | 0.8848 | 0.1437 | 0.8992 | 0.7179 |
| `str_join` | 29.7105 | 24.2587 | 23.1021 | 28.2794 | 24.7916 | 22.5077 |
| `bytes_push` | 1.8107 | 5.8747 | 6.1208 | 0.6611 | 2.4473 | 3.5802 |
| `vec_push` | 3.9983 | 3.6341 | 15.0302 | 2.7462 | 3.6123 | 20.3738 |
| `vec_push_pop` | 8.3564 | 6.3723 | 24.2439 | 4.3251 | 4.9267 | 20.3933 |
| `json_parse` | 2.4710 | 5.4886 | 36.6800 | 2.2157 | 5.4895 | 31.1947 |
| `zstd_decompress` | 7.4713 | 6.5356 | 7.2574 | 6.9722 | 5.8215 | 6.5152 |
| `f64_parse_and_fmt` | 7.7843 | 5.7733 | 9.5615 | 7.4982 | 5.2342 | 8.2501 |

Of 25 repeated workloads, Vela finished first on both schedules for 12 and last on both for 4. The other 9 had a split, a tie or a change in rank. JSON parsing had the lowest median in Vela on both schedules. String joining had the lowest median in Rust on both schedules. String growth had the lowest median in Vela on both schedules.

From lowest to highest elapsed median, the order was as follows.

| Task | Full run | One CPU |
| --- | --- | --- |
| JSON parsing | Vela → Blood → Rust | Vela → Blood → Rust |
| String joining | Rust → Blood → Vela | Rust → Blood → Vela |
| String growth | Vela → Rust → Blood | Vela → Rust → Blood |
| Byte growth | Vela → Blood → Rust | Vela → Blood → Rust |
| Decimal round trip | Blood → Vela → Rust | Blood → Vela → Rust |

Vela led both rivals twice on `interner_100k`, `map_count_words`, `nested_map_vec_mut`, `vec_sort_str`, `diff_10k`, `alloc_churn_mixed`, `arena_alloc_20k`, `nbody`, `hex_decode`, `str_push`, `bytes_push`, `json_parse`.

Vela trailed both rivals twice on `ast_enum_fold`, `fails_propagate`, `str_join`, `zstd_decompress`.

See the [public comparisons](public/README.md) for whole JSON files, command-line tools, media and WebAssembly.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.7725 | 2.8537 | 2.8015 | win | win |
| `lcg` | 0.2538 | 0.8421 | 0.7853 | win | win |
| `remainder` | 5.6161 | 6.8671 | 6.8042 | win | win |
| `hailstone` | 2.6157 | 2.1380 | 2.3426 | inconclusive | inconclusive |
| `strings` | 0.8132 | 3.8770 | 2.5956 | win | win |
| `structs` | 4.5680 | 5.3084 | 5.5680 | inconclusive | win |
| `heap` | 1.2434 | 2.9116 | 3.0542 | win | win |
| `modules` | 0.0716 | 0.5784 | 0.6397 | win | win |
| `signed` | 2.2349 | 2.2931 | 2.4018 | inconclusive | inconclusive |
| `smooth` | 3.1600 | 3.1183 | 3.3240 | inconclusive | inconclusive |
| `window` | 2.8964 | 2.9235 | 2.7263 | inconclusive | inconclusive |
| `counts` | 1.9002 | 3.4873 | 4.1373 | win | win |
| `packets` | 0.8001 | 1.5474 | 1.6375 | win | win |
| `vec_sum_i64` | 1.8825 | 2.0464 | 2.1708 | inconclusive | inconclusive |
| `u64_to_str` | 51.9220 | 123.8046 | 60.0359 | win | inconclusive |
| `vec_index_write` | 0.0113 | 1.6473 | 2.9939 | win | win |
| `textstat` | 3.9326 | 9.2398 | 12.0802 | win | win |
| `ledger` | 6.5094 | 7.6592 | 7.1569 | inconclusive | inconclusive |
| `manifest` | 1.6104 | 3.1776 | 4.5256 | win | win |
| `balance` | 24.0663 | 26.7383 | 27.6052 | inconclusive | inconclusive |
| `tokens` | 0.7120 | 2.0252 | 2.1487 | win | win |
| `expenses` | 23.3167 | 23.1090 | 22.4164 | inconclusive | inconclusive |
| `tokens-large` | 20.1995 | 22.1685 | 18.8600 | inconclusive | inconclusive |
| `tcp` | 1.2955 | 3.3000 | 3.8240 | win | win |
| `fanout` | 12.0525 | 15.3600 | 15.1090 | inconclusive | win |
| `http` | 8.9360 | 11.4105 | 11.1210 | win | win |
| `http-patch` | 18.0660 | 20.7745 | 19.3025 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 1.6628 | 1.8741 | 2.1266 | lead | lead |
| `bytes_eq` | 0.5244 | 0.6636 | 0.5590 | lead | lead |
| `str_split_lines` | 1.0112 | 1.4450 | 1.2140 | lead | lead |
| `u64_to_str` | 53.6312 | 67.1758 | 68.0119 | lead | lead |
| `str_to_u64` | 1.5889 | 4.5423 | 2.0585 | lead | lead |
| `hex_encode` | 0.1918 | 0.2866 | 0.2385 | lead | lead |
| `hex_decode` | 0.1728 | 0.5980 | 0.3975 | lead | lead |
| `json_parse` | 2.4710 | 36.6800 | 5.4886 | lead | lead |
| `blake3_16mb` | 5.0702 | 5.1994 | 8.2272 | lead | lead |
| `arena_alloc_20k` | 0.5473 | 0.5648 | 0.6116 | lead | lead |
| `interner_100k` | 1.4342 | 22.2636 | 2.6973 | lead | lead |
| `bitset_and` | 0.0455 | 0.1057 | 0.1033 | lead | lead |
| `map_u64_lookup` | 0.9299 | 2.1265 | 1.4227 | lead | lead |
| `map_str_insert` | 16.3426 | 34.7012 | 8.3317 | lead | behind |
| `diff_10k` | 4.8930 | 12.1081 | 10.2867 | lead | lead |
| `str_push` | 0.1654 | 0.8848 | 1.4734 | lead | lead |
| `map_count_words` | 18.3838 | 24.6592 | 26.2676 | lead | lead |
| `vec_sort_str` | 3.1846 | 5.9339 | 4.4904 | lead | lead |
| `str_join` | 29.7105 | 23.1021 | 24.2587 | behind | behind |
| `vec_sort_u64` | 3.9834 | 5.4848 | 2.4560 | lead | behind |
| `bytes_push` | 1.8107 | 6.1208 | 5.8747 | lead | lead |
| `map_insert_u64` | 69.3412 | 202.5289 | 66.1388 | lead | behind |
| `vec_index_write` | 0.0123 | 3.0445 | 3.3550 | lead | lead |
| `vec_push_pop` | 8.3564 | 24.2439 | 6.3723 | lead | behind |
| `vec_push` | 3.9983 | 15.0302 | 3.6341 | lead | behind |
| `heapsort` | 265.2352 | 412.0219 | 244.8240 | lead | behind |
| `nbody` | 71.9897 | 140.1676 | 109.5565 | lead | lead |
| `particles` | 102.6166 | 558.6701 | 124.7225 | lead | lead |
| `hashmap` | 30.3048 | 31.3936 | 30.7452 | lead | lead |
| `ast_enum_fold` | 13.9915 | 5.1295 | 5.0425 | behind | behind |
| `closure_hof_chain` | 0.7040 | 1.2272 | 1.3452 | lead | lead |
| `fails_propagate` | 12.6777 | 5.2426 | 5.6545 | behind | behind |
| `service_dispatch` | 7.9545 | 7.9379 | 8.2766 | behind | lead |
| `alloc_churn_mixed` | 24.9940 | 30.3944 | 42.0280 | lead | lead |
| `nested_map_vec_mut` | 11.1001 | 13.1852 | 11.4823 | lead | lead |
| `bytes_find_any` | 14.0572 | 17.8990 | 13.3289 | lead | behind |
| `utf8_validate_16mb` | 0.7675 | 1.2251 | 1.0027 | lead | lead |
| `f64_parse_and_fmt` | 7.7843 | 9.5615 | 5.7733 | lead | behind |
| `wire_varint_codec` | 27.1143 | 21.5839 | 15.5981 | behind | behind |
| `zstd_decompress` | 7.4713 | 7.2574 | 6.5356 | behind | behind |
| `sha256_16mb` | 14.0866 | 13.6356 | 13.3795 | behind | behind |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-documents
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the 25-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
