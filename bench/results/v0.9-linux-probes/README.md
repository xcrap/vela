# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `54623d7`](https://github.com/xcrap/vela/commit/54623d76fdeed93e498dea475ac5efd96e0b9886), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **12 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 15 wins, 12 inconclusive and 0 losses. Against Rust, it recorded 13 wins, 14 inconclusive and 0 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 26 workloads, Blood on 13 and Rust on 2. Vela had lower medians than Blood on 26 of 41 and Rust on 34 of 41. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## What changed

- The [hash table](../../upstream/full/vela/compute.vel) still uses 1,048,576 slots, linear probing and full-key comparisons. Shifting the product by 44 already gives a valid index. Only the collision step needs to wrap. On x86-64, a bounded analysis of branch successors lets the linker skip saving flags that will be replaced before anyone reads them. The [collision test](../../upstream/full/test_hashmap.py) checks wraparound, hits and replacements.
- The standalone runtime stores each string dictionary entry in 32 bytes. The hash and insertion index fit in 32 bits each. Keys, values and links keep their full width. The last batch can hold up to 32 KiB of unused capacity. On x86-64, sorting 32 to 511 words can use a 256-bin partition. The compiler forwards simple append wrappers and can reuse a checked address in a vector update.
- [Nested grouping](../../upstream/full/vela/churn.vel) reserves four dictionary slots per key for this input. When the mean group length is at least 16, it reserves that mean plus a quarter per row, capped at 256. All reservations are timed. Rust and Blood use their own growth policies. All three group by string, append every value, update the first element every eighth operation and sort and sum every populated row.
- On x86-64 with AVX-512 VBMI2 the compiler can read four consecutive checked varints from a single 32-byte block. Wider fields, short tails and unsupported processors use the original checked reads. The wire records and their encoding are unchanged.
- The [Zstandard adapter](../../upstream/full/zstd.md) requests transparent huge pages for full pages of large Linux output buffers when the first frame declares a size that fits. The operating system can ignore the hint. The timed operation includes the request, decoding, allocation and the full checksum. Vela uses a native C decoder. This result measures library integration as well as Vela code.
- The `diff_10k` port checks whether every possible line match is unique and ordered. In that case it can mark gaps directly. This input qualifies. Rust and Blood run Myers, as Vela still does for ambiguous matches. This row includes an algorithmic difference. The [edit tests](../../upstream/full/test_ports.py) compare all marks against an independent Myers implementation.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 7 / 6 / 0 | 8 / 5 / 0 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 3 / 3 / 0 | 3 / 3 / 0 | 3/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 34 / 0 / 7 | 26 / 0 / 15 | 26/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `interner_100k` | 8.3873 | 2.5875 | 22.7515 | 7.7004 | 3.6429 | 31.7248 |
| `map_str_insert` | 23.8078 | 9.7117 | 41.7364 | 19.6004 | 9.3726 | 48.4148 |
| `map_count_words` | 18.4246 | 29.9157 | 26.3830 | 15.2005 | 19.3327 | 23.1527 |
| `map_insert_u64` | 71.7821 | 72.1025 | 195.6215 | 47.8534 | 53.0758 | 174.5040 |
| `nested_map_vec_mut` | 12.9306 | 17.4178 | 19.2817 | 12.9309 | 15.5212 | 17.3613 |
| `hashmap` | 43.5447 | 41.8394 | 45.8141 | 45.8985 | 47.7411 | 41.2162 |
| `vec_sort_str` | 2.9577 | 4.3987 | 5.7649 | 2.3857 | 4.0765 | 5.2828 |
| `vec_sort_u64` | 3.5485 | 2.2253 | 4.9673 | 3.7961 | 1.9729 | 4.8932 |
| `wire_varint_codec` | 30.3698 | 17.5555 | 20.8307 | 22.0286 | 20.9291 | 24.0231 |
| `diff_10k` | 4.3642 | 8.4663 | 9.6106 | 3.5657 | 9.6063 | 12.9873 |
| `ast_enum_fold` | 17.9002 | 8.5651 | 9.2428 | 21.3777 | 11.3113 | 9.0807 |
| `fails_propagate` | 18.8388 | 9.9292 | 9.1323 | 19.8119 | 7.2092 | 8.3445 |
| `alloc_churn_mixed` | 31.5522 | 52.5449 | 40.8624 | 38.9713 | 50.5382 | 38.5858 |
| `arena_alloc_20k` | 0.5257 | 0.5492 | 0.5313 | 0.7836 | 0.9048 | 0.8115 |
| `nbody` | 95.4562 | 135.3169 | 187.1221 | 82.8947 | 122.6987 | 161.4633 |
| `hex_encode` | 0.1638 | 0.1507 | 0.2696 | 0.3227 | 0.3140 | 0.4436 |
| `hex_decode` | 0.2082 | 0.3211 | 0.5655 | 0.2860 | 0.6961 | 1.0177 |
| `str_push` | 0.1503 | 0.9773 | 0.7174 | 0.1448 | 0.9531 | 0.7145 |
| `str_join` | 26.5630 | 32.1698 | 29.0960 | 26.8084 | 26.3138 | 27.2602 |
| `bytes_push` | 1.9124 | 3.5582 | 4.5664 | 1.2647 | 3.5276 | 5.5620 |
| `vec_push` | 3.4407 | 3.9918 | 22.3435 | 4.1035 | 4.7287 | 24.9174 |
| `vec_push_pop` | 7.0109 | 8.3530 | 29.5657 | 5.9372 | 5.9995 | 22.6193 |
| `json_parse` | 3.1401 | 9.7940 | 41.8252 | 3.0940 | 10.5247 | 50.2445 |
| `zstd_decompress` | 10.4266 | 9.5719 | 11.0379 | 11.2817 | 6.9998 | 10.5732 |
| `f64_parse_and_fmt` | 12.5405 | 8.9086 | 12.5163 | 12.1805 | 8.3791 | 12.5480 |

Of 25 repeated workloads, Vela finished first on both schedules for 13 and last on both for 2. The other 10 had a split, a tie or a change in rank. Vela led nested grouping, integer key insertion and word counting twice. Hash maps beat Rust in the full run and Blood in the repeat. Blood had the lowest median both times on varints, string interning and Zstandard decompression.

From lowest to highest elapsed median, the order was as follows.

| Task | Full run | One CPU |
| --- | --- | --- |
| Hash map | Blood → Vela → Rust | Rust → Vela → Blood |
| Nested groups | Vela → Blood → Rust | Vela → Blood → Rust |
| Varints | Blood → Rust → Vela | Blood → Vela → Rust |
| Interning | Blood → Vela → Rust | Blood → Vela → Rust |
| Zstandard | Blood → Vela → Rust | Blood → Rust → Vela |

Vela led both rivals twice on `map_count_words`, `map_insert_u64`, `nested_map_vec_mut`, `vec_sort_str`, `diff_10k`, `arena_alloc_20k`, `nbody`, `hex_decode`, `str_push`, `bytes_push`, `vec_push`, `vec_push_pop`, `json_parse`.

Vela trailed both rivals twice on `ast_enum_fold`, `fails_propagate`.

See the [public comparisons](public/README.md) for whole JSON files, command-line tools, media and WebAssembly.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 1.0328 | 3.7742 | 3.6552 | win | win |
| `lcg` | 0.3541 | 0.7954 | 1.0313 | win | win |
| `remainder` | 6.7287 | 7.8431 | 8.5932 | inconclusive | inconclusive |
| `hailstone` | 3.5698 | 2.9466 | 3.0136 | inconclusive | inconclusive |
| `strings` | 1.0622 | 4.7644 | 3.3704 | win | win |
| `structs` | 5.3327 | 6.8312 | 6.6591 | win | win |
| `heap` | 1.4791 | 3.4523 | 3.2823 | win | win |
| `modules` | 0.0784 | 0.7465 | 0.7751 | win | win |
| `signed` | 3.0612 | 3.0542 | 2.8297 | inconclusive | inconclusive |
| `smooth` | 4.3267 | 3.9004 | 4.3328 | inconclusive | inconclusive |
| `window` | 3.8173 | 3.6512 | 3.4974 | inconclusive | inconclusive |
| `counts` | 2.8321 | 4.9191 | 5.4875 | win | win |
| `packets` | 1.4187 | 2.0640 | 2.4753 | inconclusive | win |
| `vec_sum_i64` | 3.3439 | 3.4503 | 3.5913 | inconclusive | inconclusive |
| `u64_to_str` | 74.9263 | 169.5657 | 79.2455 | win | inconclusive |
| `vec_index_write` | 0.0123 | 1.8314 | 3.7597 | win | win |
| `textstat` | 14.2905 | 11.0811 | 15.1441 | inconclusive | inconclusive |
| `ledger` | 8.9792 | 8.9514 | 10.1019 | inconclusive | inconclusive |
| `manifest` | 2.6090 | 3.1083 | 3.4052 | win | win |
| `balance` | 22.9896 | 27.8386 | 25.3064 | win | win |
| `tokens` | 1.3042 | 4.8430 | 3.5100 | win | win |
| `expenses` | 32.7942 | 32.3344 | 30.2735 | inconclusive | inconclusive |
| `tokens-large` | 20.9920 | 23.1680 | 21.9220 | inconclusive | inconclusive |
| `tcp` | 2.0750 | 7.3985 | 6.1520 | win | win |
| `fanout` | 15.2740 | 18.9535 | 22.1225 | inconclusive | win |
| `http` | 22.7520 | 26.2715 | 26.7770 | inconclusive | win |
| `http-patch` | 31.1740 | 35.3865 | 36.2495 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 3.4714 | 4.1030 | 3.9665 | lead | lead |
| `bytes_eq` | 0.8562 | 0.7566 | 0.6164 | behind | behind |
| `str_split_lines` | 1.0146 | 1.4703 | 1.4395 | lead | lead |
| `u64_to_str` | 63.0386 | 69.0124 | 85.3670 | lead | lead |
| `str_to_u64` | 2.1181 | 4.8857 | 2.3844 | lead | lead |
| `hex_encode` | 0.1638 | 0.2696 | 0.1507 | lead | behind |
| `hex_decode` | 0.2082 | 0.5655 | 0.3211 | lead | lead |
| `json_parse` | 3.1401 | 41.8252 | 9.7940 | lead | lead |
| `blake3_16mb` | 6.5323 | 9.3379 | 9.4279 | lead | lead |
| `arena_alloc_20k` | 0.5257 | 0.5313 | 0.5492 | lead | lead |
| `interner_100k` | 8.3873 | 22.7515 | 2.5875 | lead | behind |
| `bitset_and` | 0.0641 | 0.1131 | 0.1103 | lead | lead |
| `map_u64_lookup` | 1.0155 | 6.3392 | 1.7170 | lead | lead |
| `map_str_insert` | 23.8078 | 41.7364 | 9.7117 | lead | behind |
| `diff_10k` | 4.3642 | 9.6106 | 8.4663 | lead | lead |
| `str_push` | 0.1503 | 0.7174 | 0.9773 | lead | lead |
| `map_count_words` | 18.4246 | 26.3830 | 29.9157 | lead | lead |
| `vec_sort_str` | 2.9577 | 5.7649 | 4.3987 | lead | lead |
| `str_join` | 26.5630 | 29.0960 | 32.1698 | lead | lead |
| `vec_sort_u64` | 3.5485 | 4.9673 | 2.2253 | lead | behind |
| `bytes_push` | 1.9124 | 4.5664 | 3.5582 | lead | lead |
| `map_insert_u64` | 71.7821 | 195.6215 | 72.1025 | lead | lead |
| `vec_index_write` | 0.0563 | 1.8618 | 1.5219 | lead | lead |
| `vec_push_pop` | 7.0109 | 29.5657 | 8.3530 | lead | lead |
| `vec_push` | 3.4407 | 22.3435 | 3.9918 | lead | lead |
| `heapsort` | 396.0318 | 690.5915 | 361.1264 | lead | behind |
| `nbody` | 95.4562 | 187.1221 | 135.3169 | lead | lead |
| `particles` | 125.9474 | 690.8926 | 168.1544 | lead | lead |
| `hashmap` | 43.5447 | 45.8141 | 41.8394 | lead | behind |
| `ast_enum_fold` | 17.9002 | 9.2428 | 8.5651 | behind | behind |
| `closure_hof_chain` | 0.7411 | 1.2575 | 1.3202 | lead | lead |
| `fails_propagate` | 18.8388 | 9.1323 | 9.9292 | behind | behind |
| `service_dispatch` | 11.5893 | 11.6792 | 11.2433 | lead | behind |
| `alloc_churn_mixed` | 31.5522 | 40.8624 | 52.5449 | lead | lead |
| `nested_map_vec_mut` | 12.9306 | 19.2817 | 17.4178 | lead | lead |
| `bytes_find_any` | 15.8318 | 22.5880 | 17.6932 | lead | lead |
| `utf8_validate_16mb` | 1.2803 | 1.0238 | 1.1376 | behind | behind |
| `f64_parse_and_fmt` | 12.5405 | 12.5163 | 8.9086 | behind | behind |
| `wire_varint_codec` | 30.3698 | 20.8307 | 17.5555 | behind | behind |
| `zstd_decompress` | 10.4266 | 11.0379 | 9.5719 | lead | behind |
| `sha256_16mb` | 17.0442 | 16.1036 | 15.3936 | behind | behind |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-probes
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the 25-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
