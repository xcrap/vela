# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `4fa9f73`](https://github.com/xcrap/vela/commit/4fa9f73a6f66c06fc8530657b6c0761adaa82992), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **13 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 14 wins, 13 inconclusive and 0 losses. Against Rust, it recorded 15 wins, 12 inconclusive and 0 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 25 workloads, Blood on 13 and Rust on 3. Vela had lower medians than Blood on 26 of 41 and Rust on 38 of 41. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## What changed

- The [JSON number reader](../../../packages/vela/native/x86parsefloat.vel) scans coefficients and exponents together. It uses normalized powers of ten and checks whether the result could cross a rounding midpoint. Uncertain cases return to the exact Vela reader.
- The [stream reader](../../homepage/streams/stream.vel) batches numeric lists and runs of flat objects. It validates container boundaries and folds decoded [Unicode escapes](../../../packages/vela/native/x86unicode.vel) into each string hash. All 13 counters must match the independent reader on every input, including the 119 MB mixed file.
- The [decimal driver](../../homepage/media/floats.vel) processes complete lines of fixed-point values in batches. The ordinary parser handles longer tokens, exponents and partial lines. An independent check compared all 611,126 binary64 results in order.
- The [zlib worker](../../homepage/media/codec.vel) passes a whole borrowed buffer and two checked offsets to a [native adapter](../../homepage/media/span.c). This avoids a copy of each file at the native boundary. Vela and Rust use the same libdeflate implementation, and Blood has its own codec. Compression level and data stay fixed.
- On x86-64, the four-field [varint reader](../../../packages/vela/native/x86varint.vel) scales four validated widths with one instruction. When a caller immediately unpacks the last value and offset into registers, it can reuse them directly. The original checks and scalar path still handle short, wide or invalid inputs and processors without the required instructions.
- The [Zstandard adapter](../../upstream/full/zstd.md) requests transparent huge pages for full pages of large Linux output buffers when the first frame declares a size that fits. The operating system can ignore the hint. The timed operation includes the request, decoding, allocation and the full checksum. Vela uses a native C decoder. This result measures library integration as well as Vela code.
- The `diff_10k` port checks whether every possible line match is unique and ordered. In that case it can mark gaps directly. This input qualifies. Rust and Blood run Myers, as Vela still does for ambiguous matches. This row includes an algorithmic difference. The [edit tests](../../upstream/full/test_ports.py) compare all marks against an independent Myers implementation.

We kept the existing inputs, rival programs and verdict rules. The Linux JSON writing runs target 128 MiB of additional work per sample for every language. We also ran the extended and numeric JSON readers separately.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 8 / 5 / 0 | 8 / 5 / 0 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 2 / 4 / 0 | 2 / 4 / 0 | 2/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 38 / 0 / 3 | 26 / 0 / 15 | 25/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `interner_100k` | 1.7133 | 3.8749 | 16.5565 | 1.2731 | 3.7243 | 20.2229 |
| `map_str_insert` | 12.4789 | 8.4367 | 35.3332 | 9.5502 | 7.8049 | 29.8792 |
| `map_count_words` | 16.6896 | 19.4826 | 21.1304 | 12.6299 | 18.1162 | 18.1682 |
| `map_insert_u64` | 75.1714 | 55.6953 | 216.3621 | 46.3675 | 55.5271 | 166.2451 |
| `nested_map_vec_mut` | 12.8949 | 11.1545 | 17.4131 | 11.6216 | 14.0893 | 16.0333 |
| `hashmap` | 37.9702 | 34.1752 | 39.4082 | 37.0082 | 37.5254 | 38.4793 |
| `vec_sort_str` | 2.8544 | 4.5990 | 6.6083 | 2.5889 | 3.4510 | 4.8541 |
| `vec_sort_u64` | 3.1227 | 1.9249 | 4.6975 | 2.5900 | 1.5603 | 4.0104 |
| `wire_varint_codec` | 21.2307 | 15.6986 | 21.3500 | 22.3749 | 17.8074 | 19.8137 |
| `diff_10k` | 3.6402 | 8.7194 | 10.9780 | 2.6616 | 5.4843 | 7.2719 |
| `ast_enum_fold` | 15.0213 | 8.7859 | 5.8592 | 19.0033 | 10.0123 | 6.0464 |
| `fails_propagate` | 18.4793 | 8.0247 | 7.4783 | 15.5227 | 7.6992 | 6.6223 |
| `alloc_churn_mixed` | 29.9434 | 43.9929 | 33.3920 | 31.0445 | 46.4559 | 37.7535 |
| `arena_alloc_20k` | 0.4082 | 0.4883 | 0.4460 | 0.5363 | 0.7178 | 0.5498 |
| `nbody` | 87.9066 | 122.5996 | 156.9264 | 88.6928 | 127.4325 | 169.2246 |
| `hex_encode` | 0.1641 | 0.1617 | 0.4275 | 0.2151 | 0.1688 | 0.3224 |
| `hex_decode` | 0.1484 | 0.4012 | 0.7372 | 0.2816 | 0.5085 | 0.7954 |
| `str_push` | 0.1471 | 1.1634 | 0.8513 | 0.1483 | 1.0316 | 0.7636 |
| `str_join` | 27.1070 | 34.9197 | 29.1991 | 25.0331 | 28.9536 | 25.9448 |
| `bytes_push` | 1.7588 | 3.2744 | 4.5630 | 0.8152 | 3.5173 | 5.1184 |
| `vec_push` | 4.4544 | 4.5640 | 22.7951 | 4.8074 | 4.9382 | 26.8664 |
| `vec_push_pop` | 8.6129 | 5.6629 | 25.1510 | 7.9313 | 9.9113 | 31.3562 |
| `json_parse` | 2.9925 | 6.0124 | 46.0383 | 2.3460 | 7.6826 | 40.0729 |
| `zstd_decompress` | 9.7349 | 8.8093 | 12.0001 | 8.9168 | 7.8329 | 9.0209 |
| `f64_parse_and_fmt` | 13.5705 | 10.4103 | 15.0471 | 9.4882 | 7.5802 | 10.8854 |

Of 25 repeated workloads, Vela finished first on both schedules for 13 and last on both for 2. The other 10 had a split, a tie or a change in rank. JSON parsing had the lowest median in Vela on both schedules. String joining had the lowest median in Vela on both schedules. String growth had the lowest median in Vela on both schedules.

From lowest to highest elapsed median, the order was as follows.

| Task | Full run | One CPU |
| --- | --- | --- |
| JSON parsing | Vela → Blood → Rust | Vela → Blood → Rust |
| String joining | Vela → Rust → Blood | Vela → Rust → Blood |
| String growth | Vela → Rust → Blood | Vela → Rust → Blood |
| Byte growth | Vela → Blood → Rust | Vela → Blood → Rust |
| Decimal round trip | Blood → Vela → Rust | Blood → Vela → Rust |

Vela led both rivals twice on `interner_100k`, `map_count_words`, `vec_sort_str`, `diff_10k`, `alloc_churn_mixed`, `arena_alloc_20k`, `nbody`, `hex_decode`, `str_push`, `str_join`, `bytes_push`, `vec_push`, `json_parse`.

Vela trailed both rivals twice on `ast_enum_fold`, `fails_propagate`.

See the [public comparisons](public/README.md) for whole JSON files, command-line tools, media and WebAssembly.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.7957 | 3.3977 | 3.1995 | win | win |
| `lcg` | 0.2925 | 0.8065 | 0.8113 | win | win |
| `remainder` | 6.0947 | 7.2419 | 7.3277 | inconclusive | win |
| `hailstone` | 2.8507 | 2.6293 | 2.6603 | inconclusive | inconclusive |
| `strings` | 0.9020 | 4.1272 | 2.5838 | win | win |
| `structs` | 5.0815 | 6.5147 | 6.4179 | win | inconclusive |
| `heap` | 1.2988 | 3.2554 | 3.1849 | win | win |
| `modules` | 0.0723 | 0.7571 | 0.7349 | win | win |
| `signed` | 2.5949 | 2.7989 | 2.6398 | inconclusive | inconclusive |
| `smooth` | 3.6099 | 3.6441 | 3.8188 | inconclusive | inconclusive |
| `window` | 3.4309 | 3.0377 | 3.4963 | inconclusive | inconclusive |
| `counts` | 2.3630 | 3.7602 | 4.3477 | win | win |
| `packets` | 0.8772 | 1.8618 | 1.7632 | win | win |
| `vec_sum_i64` | 3.3744 | 3.7804 | 3.2704 | inconclusive | inconclusive |
| `u64_to_str` | 63.0252 | 151.8846 | 67.0615 | win | inconclusive |
| `vec_index_write` | 0.0065 | 1.7475 | 3.3801 | win | win |
| `textstat` | 13.8887 | 12.1464 | 14.1667 | inconclusive | inconclusive |
| `ledger` | 8.4480 | 8.8528 | 8.2830 | inconclusive | inconclusive |
| `manifest` | 2.6940 | 5.9055 | 5.9056 | win | win |
| `balance` | 28.4558 | 32.7590 | 32.9292 | inconclusive | inconclusive |
| `tokens` | 0.8959 | 2.4880 | 2.7850 | win | win |
| `expenses` | 26.8479 | 26.9782 | 25.5649 | inconclusive | inconclusive |
| `tokens-large` | 16.9430 | 21.2015 | 17.7100 | inconclusive | inconclusive |
| `tcp` | 1.2755 | 3.4960 | 3.3685 | win | win |
| `fanout` | 16.6165 | 22.0345 | 27.0370 | win | win |
| `http` | 21.7670 | 27.6470 | 29.3255 | win | win |
| `http-patch` | 32.5850 | 34.8290 | 34.8880 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.5876 | 3.5291 | 4.4363 | lead | lead |
| `bytes_eq` | 0.7924 | 0.8849 | 0.9086 | lead | lead |
| `str_split_lines` | 1.2331 | 1.5451 | 1.4429 | lead | lead |
| `u64_to_str` | 60.0520 | 79.3457 | 71.5008 | lead | lead |
| `str_to_u64` | 1.9838 | 4.2442 | 2.1777 | lead | lead |
| `hex_encode` | 0.1641 | 0.4275 | 0.1617 | lead | behind |
| `hex_decode` | 0.1484 | 0.7372 | 0.4012 | lead | lead |
| `json_parse` | 2.9925 | 46.0383 | 6.0124 | lead | lead |
| `blake3_16mb` | 6.1420 | 6.8738 | 7.7372 | lead | lead |
| `arena_alloc_20k` | 0.4082 | 0.4460 | 0.4883 | lead | lead |
| `interner_100k` | 1.7133 | 16.5565 | 3.8749 | lead | lead |
| `bitset_and` | 0.0553 | 0.1042 | 0.1858 | lead | lead |
| `map_u64_lookup` | 1.0610 | 1.9570 | 1.1658 | lead | lead |
| `map_str_insert` | 12.4789 | 35.3332 | 8.4367 | lead | behind |
| `diff_10k` | 3.6402 | 10.9780 | 8.7194 | lead | lead |
| `str_push` | 0.1471 | 0.8513 | 1.1634 | lead | lead |
| `map_count_words` | 16.6896 | 21.1304 | 19.4826 | lead | lead |
| `vec_sort_str` | 2.8544 | 6.6083 | 4.5990 | lead | lead |
| `str_join` | 27.1070 | 29.1991 | 34.9197 | lead | lead |
| `vec_sort_u64` | 3.1227 | 4.6975 | 1.9249 | lead | behind |
| `bytes_push` | 1.7588 | 4.5630 | 3.2744 | lead | lead |
| `map_insert_u64` | 75.1714 | 216.3621 | 55.6953 | lead | behind |
| `vec_index_write` | 0.0136 | 2.2759 | 2.6867 | lead | lead |
| `vec_push_pop` | 8.6129 | 25.1510 | 5.6629 | lead | behind |
| `vec_push` | 4.4544 | 22.7951 | 4.5640 | lead | lead |
| `heapsort` | 341.7267 | 704.8828 | 309.6558 | lead | behind |
| `nbody` | 87.9066 | 156.9264 | 122.5996 | lead | lead |
| `particles` | 126.9888 | 672.3308 | 155.1685 | lead | lead |
| `hashmap` | 37.9702 | 39.4082 | 34.1752 | lead | behind |
| `ast_enum_fold` | 15.0213 | 5.8592 | 8.7859 | behind | behind |
| `closure_hof_chain` | 0.8040 | 1.6256 | 1.3546 | lead | lead |
| `fails_propagate` | 18.4793 | 7.4783 | 8.0247 | behind | behind |
| `service_dispatch` | 10.3855 | 10.4712 | 9.6813 | lead | behind |
| `alloc_churn_mixed` | 29.9434 | 33.3920 | 43.9929 | lead | lead |
| `nested_map_vec_mut` | 12.8949 | 17.4131 | 11.1545 | lead | behind |
| `bytes_find_any` | 15.9245 | 17.7306 | 14.5921 | lead | behind |
| `utf8_validate_16mb` | 1.0675 | 1.2322 | 1.2325 | lead | lead |
| `f64_parse_and_fmt` | 13.5705 | 15.0471 | 10.4103 | lead | behind |
| `wire_varint_codec` | 21.2307 | 21.3500 | 15.6986 | lead | behind |
| `zstd_decompress` | 9.7349 | 12.0001 | 8.8093 | lead | behind |
| `sha256_16mb` | 16.2921 | 14.6226 | 16.6435 | behind | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-streaming
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the 25-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
