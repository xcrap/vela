# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `708da55`](https://github.com/xcrap/vela/commit/708da55960ba09110bad5941abdcc934171149a3), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **13 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 14 wins, 13 inconclusive and 0 losses. Against Rust, it recorded 15 wins, 11 inconclusive and 1 loss.

In the separate 41-workload run, Vela had the lowest elapsed median on 23 workloads, Blood on 15 and Rust on 3. Vela had lower medians than Blood on 25 of 41 and Rust on 31 of 41. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## What changed

- [String output](../../../packages/vela/native/x86quote.vel) can insert backslashes into a block of text in registers, then store just the selected bytes. It uses AVX-512 VBMI2 when the CPU and operating system support the required features. SSE2 handles plain runs on other x86-64 systems. Control bytes still use six-byte escapes.
- The [record writer](../../../packages/vela/native/x86writer.vel) checks a batch of records against a cached field layout, including arrays of strings. The ordinary parser resumes if the layout or value changes beyond what the batch can check.
- [Container validation](../../../packages/vela/native/x86validate.vel) tracks up to 128 closing delimiters and checks indentation in bounded blocks. [Compaction](../../../packages/vela/native/x86compact.vel) removes whitespace outside strings after validation. The [JSON output table](public/README.md#json-output) shows nine separate CPU measurements.
- The interner can reuse immutable keys and order from a complete, ordered dictionary while building its own index and storing separate values.
- The [zlib worker](../../homepage/media/codec.vel) passes a whole borrowed buffer and two checked offsets to a [native adapter](../../homepage/media/span.c). This avoids a copy of each file at the native boundary. Vela and Rust use the same libdeflate implementation, and Blood has its own codec. Compression level and data stay fixed.
- On x86-64, the four-field [varint reader](../../../packages/vela/native/x86varint.vel) scales four validated widths with one instruction. When a caller immediately unpacks the last value and offset into registers, it can reuse them directly. The original checks and scalar path still handle short, wide or invalid inputs and processors without the required instructions.
- The [Zstandard adapter](../../upstream/full/zstd.md) requests transparent huge pages for full pages of large Linux output buffers when the first frame declares a size that fits. The operating system can ignore the hint. The timed operation includes the request, decoding, allocation and the full checksum. Vela uses a native C decoder. This result measures library integration as well as Vela code.
- The `diff_10k` port checks whether every possible line match is unique and ordered. In that case it can mark gaps directly. This input qualifies. Rust and Blood run Myers, as Vela still does for ambiguous matches. This row includes an algorithmic difference. The [edit tests](../../upstream/full/test_ports.py) compare all marks against an independent Myers implementation.

We kept the existing inputs, rival programs and verdict rules. The Linux JSON writing runs target 128 MiB of additional work per sample for every language. We also ran the extended and numeric JSON readers separately.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 8 / 5 / 0 | 8 / 5 / 0 | 8/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 2 / 3 / 1 | 2 / 4 / 0 | 2/6 |
| [Large Tokens](tokens-large.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 31 / 0 / 10 | 25 / 0 / 16 | 23/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `interner_100k` | 1.4072 | 2.8211 | 23.3566 | 1.1359 | 3.4009 | 24.7090 |
| `map_str_insert` | 9.2104 | 8.8203 | 27.3092 | 9.5050 | 7.2742 | 28.5834 |
| `map_count_words` | 22.2433 | 20.3359 | 21.8727 | 13.8801 | 16.6300 | 18.2039 |
| `map_insert_u64` | 63.4681 | 57.3254 | 175.2989 | 53.3618 | 49.0108 | 170.6883 |
| `nested_map_vec_mut` | 14.3087 | 15.1856 | 17.7674 | 14.2146 | 15.9645 | 19.2627 |
| `hashmap` | 45.2572 | 47.6134 | 41.6420 | 48.0732 | 40.0126 | 43.9483 |
| `vec_sort_str` | 3.7333 | 5.8705 | 6.2654 | 2.9029 | 4.0964 | 5.5250 |
| `vec_sort_u64` | 3.5361 | 2.3291 | 5.2548 | 3.5491 | 2.0845 | 5.0564 |
| `wire_varint_codec` | 32.8859 | 18.4079 | 19.8693 | 21.4258 | 17.0256 | 24.0220 |
| `diff_10k` | 4.3103 | 11.9944 | 13.3058 | 3.5413 | 7.5249 | 8.8246 |
| `ast_enum_fold` | 18.3126 | 10.4786 | 11.0425 | 15.9007 | 5.8680 | 6.1385 |
| `fails_propagate` | 18.6307 | 8.2310 | 8.1502 | 15.7798 | 7.2551 | 6.6868 |
| `alloc_churn_mixed` | 30.3722 | 42.8975 | 42.5157 | 32.5459 | 45.2379 | 41.2256 |
| `arena_alloc_20k` | 0.4531 | 0.6340 | 0.6206 | 0.5382 | 0.5257 | 0.5061 |
| `nbody` | 79.5762 | 132.1870 | 164.5575 | 88.8234 | 122.1555 | 166.4918 |
| `hex_encode` | 0.4127 | 0.3211 | 0.5448 | 0.2411 | 0.1534 | 0.2743 |
| `hex_decode` | 0.4626 | 0.4051 | 0.7649 | 0.1763 | 0.3230 | 0.4881 |
| `str_push` | 0.1484 | 1.5866 | 0.8362 | 0.1463 | 0.7665 | 0.6182 |
| `str_join` | 22.8063 | 27.7392 | 25.8541 | 24.5523 | 28.5215 | 27.2939 |
| `bytes_push` | 3.1631 | 4.5479 | 6.6282 | 1.2780 | 2.7807 | 4.0210 |
| `vec_push` | 5.7587 | 4.3751 | 27.7765 | 3.1215 | 3.4880 | 19.0773 |
| `vec_push_pop` | 7.2940 | 7.6138 | 23.1897 | 6.3576 | 6.6651 | 26.2193 |
| `json_parse` | 3.4370 | 9.2681 | 40.9595 | 2.9702 | 6.5667 | 38.3988 |
| `zstd_decompress` | 10.7212 | 10.5580 | 10.6452 | 11.6536 | 11.2700 | 16.6728 |
| `f64_parse_and_fmt` | 11.5804 | 7.0430 | 10.3830 | 10.5355 | 8.2377 | 10.7546 |

Of 25 repeated workloads, Vela finished first on both schedules for 11 and last on both for 2. The other 12 had a split, a tie or a change in rank. JSON parsing had the lowest median in Vela on both schedules. String joining had the lowest median in Vela on both schedules. String growth had the lowest median in Vela on both schedules.

From lowest to highest elapsed median, the order was as follows.

| Task | Full run | One CPU |
| --- | --- | --- |
| JSON parsing | Vela → Blood → Rust | Vela → Blood → Rust |
| String joining | Vela → Rust → Blood | Vela → Rust → Blood |
| String growth | Vela → Rust → Blood | Vela → Rust → Blood |
| Byte growth | Vela → Blood → Rust | Vela → Blood → Rust |
| Decimal round trip | Blood → Rust → Vela | Blood → Vela → Rust |

Vela led both rivals twice on `interner_100k`, `nested_map_vec_mut`, `vec_sort_str`, `diff_10k`, `alloc_churn_mixed`, `nbody`, `str_push`, `str_join`, `bytes_push`, `vec_push_pop`, `json_parse`.

Vela trailed both rivals twice on `ast_enum_fold`, `fails_propagate`.

See the [public comparisons](public/README.md) for whole JSON files, command-line tools, media and WebAssembly.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9842 | 3.6641 | 3.6629 | win | win |
| `lcg` | 0.3128 | 0.9415 | 0.9260 | win | win |
| `remainder` | 6.4775 | 7.5360 | 7.9538 | inconclusive | inconclusive |
| `hailstone` | 3.1777 | 2.8694 | 2.9315 | inconclusive | inconclusive |
| `strings` | 0.9449 | 4.3364 | 3.3288 | win | win |
| `structs` | 5.2763 | 6.3810 | 6.7616 | win | win |
| `heap` | 1.5493 | 3.5781 | 3.5487 | win | win |
| `modules` | 0.0870 | 0.7344 | 0.7119 | win | win |
| `signed` | 2.9891 | 3.2277 | 3.1959 | inconclusive | inconclusive |
| `smooth` | 3.9902 | 4.0428 | 3.8540 | inconclusive | inconclusive |
| `window` | 3.6851 | 3.3438 | 3.4877 | inconclusive | inconclusive |
| `counts` | 3.0066 | 4.2423 | 5.3086 | win | win |
| `packets` | 1.1307 | 2.0911 | 2.2565 | win | win |
| `vec_sum_i64` | 2.6816 | 2.9350 | 2.6349 | inconclusive | inconclusive |
| `u64_to_str` | 60.9330 | 152.4372 | 64.2079 | win | inconclusive |
| `vec_index_write` | 0.1025 | 1.6061 | 3.3011 | win | win |
| `textstat` | 9.2716 | 7.1145 | 9.3570 | loss | inconclusive |
| `ledger` | 5.8192 | 6.7254 | 5.8768 | inconclusive | inconclusive |
| `manifest` | 2.1270 | 4.7411 | 4.1600 | win | win |
| `balance` | 42.4970 | 46.6191 | 44.7572 | inconclusive | inconclusive |
| `tokens` | 0.8544 | 2.4710 | 2.4164 | win | win |
| `expenses` | 24.0042 | 26.0420 | 24.8094 | inconclusive | inconclusive |
| `tokens-large` | 15.9035 | 18.8210 | 16.0760 | win | inconclusive |
| `tcp` | 1.8840 | 4.1350 | 5.1545 | win | win |
| `fanout` | 14.9670 | 17.5225 | 27.1320 | inconclusive | win |
| `http` | 21.1530 | 27.6630 | 24.9865 | win | win |
| `http-patch` | 43.5335 | 48.7740 | 45.6995 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.7985 | 3.5296 | 3.7163 | lead | lead |
| `bytes_eq` | 0.7047 | 0.6367 | 0.8165 | behind | lead |
| `str_split_lines` | 1.0709 | 1.5071 | 1.5795 | lead | lead |
| `u64_to_str` | 65.1260 | 79.3226 | 79.1572 | lead | lead |
| `str_to_u64` | 2.4171 | 6.3241 | 2.3531 | lead | behind |
| `hex_encode` | 0.4127 | 0.5448 | 0.3211 | lead | behind |
| `hex_decode` | 0.4626 | 0.7649 | 0.4051 | lead | behind |
| `json_parse` | 3.4370 | 40.9595 | 9.2681 | lead | lead |
| `blake3_16mb` | 6.5742 | 6.8372 | 8.5213 | lead | lead |
| `arena_alloc_20k` | 0.4531 | 0.6206 | 0.6340 | lead | lead |
| `interner_100k` | 1.4072 | 23.3566 | 2.8211 | lead | lead |
| `bitset_and` | 0.0573 | 0.1111 | 0.0971 | lead | lead |
| `map_u64_lookup` | 1.5936 | 7.5109 | 2.7755 | lead | lead |
| `map_str_insert` | 9.2104 | 27.3092 | 8.8203 | lead | behind |
| `diff_10k` | 4.3103 | 13.3058 | 11.9944 | lead | lead |
| `str_push` | 0.1484 | 0.8362 | 1.5866 | lead | lead |
| `map_count_words` | 22.2433 | 21.8727 | 20.3359 | behind | behind |
| `vec_sort_str` | 3.7333 | 6.2654 | 5.8705 | lead | lead |
| `str_join` | 22.8063 | 25.8541 | 27.7392 | lead | lead |
| `vec_sort_u64` | 3.5361 | 5.2548 | 2.3291 | lead | behind |
| `bytes_push` | 3.1631 | 6.6282 | 4.5479 | lead | lead |
| `map_insert_u64` | 63.4681 | 175.2989 | 57.3254 | lead | behind |
| `vec_index_write` | 0.0189 | 1.8672 | 1.9295 | lead | lead |
| `vec_push_pop` | 7.2940 | 23.1897 | 7.6138 | lead | lead |
| `vec_push` | 5.7587 | 27.7765 | 4.3751 | lead | behind |
| `heapsort` | 347.0918 | 605.7863 | 311.8208 | lead | behind |
| `nbody` | 79.5762 | 164.5575 | 132.1870 | lead | lead |
| `particles` | 158.2755 | 696.4168 | 159.8521 | lead | lead |
| `hashmap` | 45.2572 | 41.6420 | 47.6134 | behind | lead |
| `ast_enum_fold` | 18.3126 | 11.0425 | 10.4786 | behind | behind |
| `closure_hof_chain` | 1.1478 | 2.4587 | 2.4120 | lead | lead |
| `fails_propagate` | 18.6307 | 8.1502 | 8.2310 | behind | behind |
| `service_dispatch` | 11.4500 | 11.9229 | 12.1524 | lead | lead |
| `alloc_churn_mixed` | 30.3722 | 42.5157 | 42.8975 | lead | lead |
| `nested_map_vec_mut` | 14.3087 | 17.7674 | 15.1856 | lead | lead |
| `bytes_find_any` | 18.1464 | 23.2495 | 18.4045 | lead | lead |
| `utf8_validate_16mb` | 1.4133 | 1.2690 | 1.2344 | behind | behind |
| `f64_parse_and_fmt` | 11.5804 | 10.3830 | 7.0430 | behind | behind |
| `wire_varint_codec` | 32.8859 | 19.8693 | 18.4079 | behind | behind |
| `zstd_decompress` | 10.7212 | 10.6452 | 10.5580 | behind | behind |
| `sha256_16mb` | 19.1082 | 14.4189 | 13.8948 | behind | behind |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-writing
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the 25-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
