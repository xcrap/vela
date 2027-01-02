# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `65b66a0`](https://github.com/xcrap/vela/commit/65b66a095ebec2eed2da3c79eecdff5a8b0d6cb4), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **12 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 15 wins, 12 inconclusive and 0 losses. Against Rust, it recorded 14 wins, 12 inconclusive and 1 loss.

In the separate 41-workload run, Vela had the lowest elapsed median on 23 workloads, Blood on 15 and Rust on 3. Vela had lower medians than Blood on 25 of 41 and Rust on 33 of 41. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## JSON and decimal conversion

Vela converted 500,000 mixed-precision decimals in **51.22 ms**. Blood took 90.37 ms and Rust took 271.70 ms. On the shorter Canada coordinates, Blood led at 10.34 ms, followed by Rust at 11.16 ms and Vela at 11.89 ms. The separate parsing and formatting workload below includes the cost of writing the numbers back to text.

Across [two runs on 21 JSON files](public/README.md#full-stream-repeat), Vela beat Rust on every file. Vela beat Blood on nine files in the first run and eight in the second. It led both rivals twice on six files. Vela also led both on the [ten writing tasks](public/README.md#json-output) and all four repeats with longer batches.

## What changed

- The [JSON number reader](../../../packages/vela/native/x86parsefloat.vel) scans coefficients and exponents together. It uses normalized powers of ten and checks whether the result could cross a rounding midpoint. Uncertain cases return to the exact Vela reader.
- The [stream reader](../../homepage/streams/stream.vel) batches consecutive strings, object members, numeric lists and runs of flat objects. It validates container boundaries and folds decoded [Unicode escapes](../../../packages/vela/native/x86unicode.vel) into each string hash. All 13 counters must match the independent reader on every input, including the 119 MB mixed file.
- The [decimal driver](../../homepage/media/floats.vel) batches both short and long decimals. Extended coefficients use a rounding interval, with the original parser as a fallback. An independent check compared all 611,126 binary64 results in order.
- Linux x86-64 asks the kernel to use transparent huge pages for private anonymous read/write mappings of at least 8 MiB. This can reduce page faults when filling large buffers. The kernel may ignore the request.
- The [zlib worker](../../homepage/media/codec.vel) passes a whole borrowed buffer and two checked offsets to a [native adapter](../../homepage/media/span.c). This avoids a copy of each file at the native boundary. Vela and Rust use the same libdeflate implementation, and Blood has its own codec. Compression level and data stay fixed.
- On x86-64, the four-field [varint reader](../../../packages/vela/native/x86varint.vel) scales four validated widths with one instruction. When a caller immediately unpacks the last value and offset into registers, it can reuse them directly. The original checks and scalar path still handle short, wide or invalid inputs and processors without the required instructions.
- The [Zstandard adapter](../../upstream/full/zstd.md) requests transparent huge pages for full pages of large Linux output buffers when the first frame declares a size that fits. The operating system can ignore the hint. The timed operation includes the request, decoding, allocation and the full checksum. Vela uses a native C decoder. This result measures library integration as well as Vela code.
- The `diff_10k` port checks whether every possible line match is unique and ordered. In that case it can mark gaps directly. This input qualifies. Rust and Blood run Myers, as Vela still does for ambiguous matches. This row includes an algorithmic difference. The [edit tests](../../upstream/full/test_ports.py) compare all marks against an independent Myers implementation.

We kept the existing inputs, rival programs and verdict rules. The Linux JSON writing runs target 128 MiB of additional work per sample for every language. We also ran the extended and numeric JSON readers separately.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 8 / 5 / 0 | 9 / 4 / 0 | 8/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 2 / 3 / 1 | 2 / 4 / 0 | 2/6 |
| [Large Tokens](tokens-large.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 33 / 0 / 8 | 25 / 0 / 16 | 23/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `interner_100k` | 1.5964 | 3.6799 | 20.1089 | 1.5779 | 3.5320 | 20.5644 |
| `map_str_insert` | 12.2180 | 11.4353 | 23.3875 | 11.7166 | 8.4179 | 33.0694 |
| `map_count_words` | 14.3824 | 18.3370 | 17.8002 | 14.0281 | 16.6146 | 19.4406 |
| `map_insert_u64` | 82.5529 | 56.9074 | 201.3710 | 45.5856 | 52.0456 | 164.0443 |
| `nested_map_vec_mut` | 12.5169 | 13.8048 | 22.9107 | 13.8777 | 16.6232 | 17.9620 |
| `hashmap` | 40.8364 | 38.9075 | 44.8609 | 46.1264 | 42.8618 | 42.6552 |
| `vec_sort_str` | 5.0681 | 3.5453 | 5.9499 | 2.3882 | 3.9589 | 5.3276 |
| `vec_sort_u64` | 3.2571 | 2.4388 | 5.3953 | 3.0666 | 2.3796 | 4.5033 |
| `wire_varint_codec` | 18.5480 | 16.1843 | 18.4595 | 19.9462 | 18.2451 | 21.1071 |
| `diff_10k` | 3.6387 | 6.9116 | 8.9275 | 3.2255 | 7.8560 | 9.8133 |
| `ast_enum_fold` | 17.2092 | 9.0479 | 10.0479 | 17.0018 | 6.6212 | 6.8287 |
| `fails_propagate` | 14.0210 | 5.6873 | 6.6382 | 16.4303 | 7.0081 | 6.6876 |
| `alloc_churn_mixed` | 31.5428 | 50.9082 | 39.8252 | 24.7255 | 36.5292 | 33.3597 |
| `arena_alloc_20k` | 0.5583 | 0.6366 | 0.6531 | 0.4733 | 0.5635 | 0.5741 |
| `nbody` | 90.6382 | 118.1266 | 144.7629 | 88.2330 | 124.4205 | 161.8313 |
| `hex_encode` | 0.2377 | 0.1964 | 0.3239 | 0.2138 | 0.2866 | 0.3708 |
| `hex_decode` | 0.1860 | 0.6546 | 0.7757 | 0.3698 | 0.5752 | 0.7535 |
| `str_push` | 0.1730 | 1.0833 | 0.7394 | 0.1905 | 1.0987 | 0.8734 |
| `str_join` | 35.0403 | 27.8338 | 25.8406 | 29.7888 | 26.7343 | 28.2322 |
| `bytes_push` | 2.1315 | 3.4460 | 5.7973 | 0.8301 | 2.8170 | 3.2720 |
| `vec_push` | 4.0561 | 4.0066 | 20.1922 | 3.2836 | 4.8809 | 20.7760 |
| `vec_push_pop` | 5.5652 | 5.2608 | 27.4011 | 6.4512 | 6.7601 | 24.0989 |
| `json_parse` | 4.1225 | 12.3467 | 57.9045 | 2.9017 | 8.0377 | 40.5817 |
| `zstd_decompress` | 10.5885 | 10.0320 | 11.8081 | 9.2182 | 7.1112 | 11.3855 |
| `f64_parse_and_fmt` | 8.6919 | 7.2047 | 9.5048 | 10.0855 | 7.6101 | 10.1316 |

Of 25 repeated workloads, Vela finished first on both schedules for 11 and last on both for 3. The other 11 had a split, a tie or a change in rank. JSON parsing had the lowest median in Vela on both schedules. String joining was fastest in Rust in the full run and Blood in the repeat. String growth had the lowest median in Vela on both schedules.

From lowest to highest elapsed median, the order was as follows.

| Task | Full run | One CPU |
| --- | --- | --- |
| JSON parsing | Vela → Blood → Rust | Vela → Blood → Rust |
| String joining | Rust → Blood → Vela | Blood → Rust → Vela |
| String growth | Vela → Rust → Blood | Vela → Rust → Blood |
| Byte growth | Vela → Blood → Rust | Vela → Blood → Rust |
| Decimal round trip | Blood → Vela → Rust | Blood → Vela → Rust |

Vela led both rivals twice on `interner_100k`, `map_count_words`, `nested_map_vec_mut`, `diff_10k`, `alloc_churn_mixed`, `arena_alloc_20k`, `nbody`, `hex_decode`, `str_push`, `bytes_push`, `json_parse`.

Vela trailed both rivals twice on `ast_enum_fold`, `fails_propagate`, `str_join`.

See the [public comparisons](public/README.md) for whole JSON files, command-line tools, media and WebAssembly.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9172 | 3.8151 | 3.2142 | win | win |
| `lcg` | 0.3023 | 0.8257 | 0.8026 | win | win |
| `remainder` | 6.4195 | 8.1306 | 8.0237 | inconclusive | win |
| `hailstone` | 2.4817 | 2.5891 | 2.6922 | inconclusive | inconclusive |
| `strings` | 1.0443 | 4.3775 | 2.9431 | win | win |
| `structs` | 5.0551 | 6.5429 | 6.8145 | win | win |
| `heap` | 1.5101 | 3.4231 | 3.5764 | win | win |
| `modules` | 0.0903 | 0.7787 | 0.7349 | win | win |
| `signed` | 3.6442 | 2.8879 | 2.8215 | inconclusive | inconclusive |
| `smooth` | 4.1261 | 4.3053 | 4.4258 | inconclusive | inconclusive |
| `window` | 4.1565 | 3.4676 | 3.7351 | inconclusive | inconclusive |
| `counts` | 2.9629 | 4.6063 | 5.5533 | win | win |
| `packets` | 1.0062 | 1.9607 | 2.0241 | win | win |
| `vec_sum_i64` | 2.6610 | 3.0115 | 2.8334 | inconclusive | inconclusive |
| `u64_to_str` | 59.6174 | 153.3537 | 71.1198 | win | inconclusive |
| `vec_index_write` | 0.0069 | 1.5291 | 3.5316 | win | win |
| `textstat` | 15.1457 | 11.2599 | 14.7342 | loss | inconclusive |
| `ledger` | 8.3840 | 8.8548 | 8.8344 | inconclusive | inconclusive |
| `manifest` | 2.3333 | 4.9258 | 4.9164 | win | win |
| `balance` | 31.6030 | 36.5545 | 30.6643 | inconclusive | inconclusive |
| `tokens` | 1.5282 | 4.0118 | 3.0957 | win | win |
| `expenses` | 29.6173 | 25.4641 | 27.3810 | inconclusive | inconclusive |
| `tokens-large` | 15.0385 | 19.3775 | 16.2585 | win | inconclusive |
| `tcp` | 1.3120 | 3.2445 | 3.3035 | win | win |
| `fanout` | 12.5250 | 18.7350 | 21.3960 | inconclusive | win |
| `http` | 24.1190 | 28.4540 | 27.6730 | inconclusive | inconclusive |
| `http-patch` | 38.3380 | 39.5175 | 42.4085 | inconclusive | win |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 3.4908 | 3.0721 | 3.8030 | behind | lead |
| `bytes_eq` | 0.5837 | 0.8755 | 0.7433 | lead | lead |
| `str_split_lines` | 1.6627 | 2.3023 | 1.9935 | lead | lead |
| `u64_to_str` | 77.2354 | 76.0242 | 65.5223 | behind | behind |
| `str_to_u64` | 1.8857 | 4.6036 | 2.2399 | lead | lead |
| `hex_encode` | 0.2377 | 0.3239 | 0.1964 | lead | behind |
| `hex_decode` | 0.1860 | 0.7757 | 0.6546 | lead | lead |
| `json_parse` | 4.1225 | 57.9045 | 12.3467 | lead | lead |
| `blake3_16mb` | 6.5926 | 7.8531 | 11.0631 | lead | lead |
| `arena_alloc_20k` | 0.5583 | 0.6531 | 0.6366 | lead | lead |
| `interner_100k` | 1.5964 | 20.1089 | 3.6799 | lead | lead |
| `bitset_and` | 0.0645 | 0.1393 | 0.1397 | lead | lead |
| `map_u64_lookup` | 0.7725 | 1.4061 | 0.8928 | lead | lead |
| `map_str_insert` | 12.2180 | 23.3875 | 11.4353 | lead | behind |
| `diff_10k` | 3.6387 | 8.9275 | 6.9116 | lead | lead |
| `str_push` | 0.1730 | 0.7394 | 1.0833 | lead | lead |
| `map_count_words` | 14.3824 | 17.8002 | 18.3370 | lead | lead |
| `vec_sort_str` | 5.0681 | 5.9499 | 3.5453 | lead | behind |
| `str_join` | 35.0403 | 25.8406 | 27.8338 | behind | behind |
| `vec_sort_u64` | 3.2571 | 5.3953 | 2.4388 | lead | behind |
| `bytes_push` | 2.1315 | 5.7973 | 3.4460 | lead | lead |
| `map_insert_u64` | 82.5529 | 201.3710 | 56.9074 | lead | behind |
| `vec_index_write` | 0.0378 | 1.8876 | 1.6626 | lead | lead |
| `vec_push_pop` | 5.5652 | 27.4011 | 5.2608 | lead | behind |
| `vec_push` | 4.0561 | 20.1922 | 4.0066 | lead | behind |
| `heapsort` | 276.8058 | 471.5252 | 306.0016 | lead | lead |
| `nbody` | 90.6382 | 144.7629 | 118.1266 | lead | lead |
| `particles` | 145.3118 | 672.7031 | 159.2509 | lead | lead |
| `hashmap` | 40.8364 | 44.8609 | 38.9075 | lead | behind |
| `ast_enum_fold` | 17.2092 | 10.0479 | 9.0479 | behind | behind |
| `closure_hof_chain` | 0.8002 | 1.6164 | 1.5957 | lead | lead |
| `fails_propagate` | 14.0210 | 6.6382 | 5.6873 | behind | behind |
| `service_dispatch` | 10.2884 | 9.0526 | 8.8699 | behind | behind |
| `alloc_churn_mixed` | 31.5428 | 39.8252 | 50.9082 | lead | lead |
| `nested_map_vec_mut` | 12.5169 | 22.9107 | 13.8048 | lead | lead |
| `bytes_find_any` | 16.5019 | 20.6171 | 19.1396 | lead | lead |
| `utf8_validate_16mb` | 0.7650 | 1.6379 | 1.0870 | lead | lead |
| `f64_parse_and_fmt` | 8.6919 | 9.5048 | 7.2047 | lead | behind |
| `wire_varint_codec` | 18.5480 | 18.4595 | 16.1843 | behind | behind |
| `zstd_decompress` | 10.5885 | 11.8081 | 10.0320 | lead | behind |
| `sha256_16mb` | 14.9084 | 14.9036 | 16.8389 | behind | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-decimals
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the 25-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
