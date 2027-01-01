# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `2733d4b`](https://github.com/xcrap/vela/commit/2733d4bf1639e6bc5d06b1d88812e979445310e5), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **11 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 12 wins, 15 inconclusive and 0 losses. Against Rust, it recorded 15 wins, 11 inconclusive and 1 loss.

In the separate 41-workload elapsed run, the number of lowest medians was Vela 12, Blood 20, Rust 9. Elapsed times describe these runs only. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## Compiler changes

- The x86-64 hex encoder advances in 32-byte blocks. Large outputs can reuse an exact-size mapping after the collector proves it unreachable. Only a writer that fills every byte can skip clearing the payload. The allocator still clears the terminator and padding.
- A loop that repeatedly appends the same 1–16 byte literal can fill the available space in 16-byte chunks. A final ordinary append preserves the original loop and growth checks. This optimization does not apply to arbitrary string joins.
- The collector indexes up to eight 128-byte chunks at a time. Where AVX-512 is available, a new word vector can start with eight wrapping products at once and a masked final store. Shorter instruction sets retain the existing paths.
- A compact JSON document can write directly into the caller’s event buffer. Nested containers use up to 128 stack entries. Escapes, whitespace, invalid syntax and insufficient capacity return to the portable parser. This applies to the event API. The public JSON stream tests use a separate reader.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 9 / 3 / 1 | 7 / 6 / 0 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 20 / 0 / 21 | 15 / 0 / 26 | 12/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `hex_encode` | 0.4735 | 0.1759 | 0.3794 | 0.2651 | 0.1529 | 0.3184 |
| `hex_decode` | 1.0269 | 0.4541 | 1.0251 | 0.5561 | 0.3889 | 0.5792 |
| `str_push` | 0.1973 | 1.4014 | 1.1157 | 0.1465 | 0.8657 | 0.6539 |
| `str_join` | 41.0701 | 28.8585 | 23.6576 | 30.6145 | 24.6302 | 24.9078 |
| `bytes_push` | 6.5194 | 2.3363 | 4.4287 | 5.5995 | 2.7124 | 4.1337 |
| `vec_push` | 5.2917 | 4.6804 | 23.3549 | 7.4546 | 4.7066 | 23.2572 |
| `arena_alloc_20k` | 0.5490 | 0.5158 | 0.6061 | 0.6199 | 0.5156 | 0.7128 |
| `alloc_churn_mixed` | 48.4402 | 45.1240 | 33.7697 | 47.0788 | 42.5214 | 36.1190 |
| `nbody` | 141.5565 | 114.9005 | 152.1505 | 139.3397 | 116.1221 | 164.9960 |
| `json_parse` | 2.6689 | 5.7091 | 34.7253 | 2.7234 | 7.8426 | 43.1168 |

The same two workloads in this ten-row set favored Vela over both rivals in both schedules. On one CPU, `str_push` took 0.1465 ms and `json_parse` took 2.7234 ms. Joining strings and appending bytes both took longer than either rival in both schedules.

Blood led hex encoding and decoding in both runs. Vela and Rust swapped places on both tasks, so neither has a consistent lead over the other here. Blood also led N-body and the 20,000-record arena workload.

Rust led mixed allocation in both runs. This workload [replaces four vectors at a time](../../upstream/full/vela/churn.vel) across 256 slots for 200,000 steps. The small allocations are separate from the large mappings reused by the hex encoder. On one CPU, Vela took 47.0788 ms, Blood 42.5214 ms and Rust 36.1190 ms.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9065 | 3.4099 | 3.2240 | win | win |
| `lcg` | 0.2900 | 0.8233 | 0.7859 | win | win |
| `remainder` | 5.9785 | 7.8768 | 7.7556 | win | inconclusive |
| `hailstone` | 3.2260 | 2.6267 | 2.5444 | inconclusive | inconclusive |
| `strings` | 1.0054 | 4.0999 | 2.8904 | win | win |
| `structs` | 4.9071 | 6.8110 | 6.2384 | win | inconclusive |
| `heap` | 1.5965 | 3.4626 | 3.3926 | win | win |
| `modules` | 0.0851 | 0.6756 | 0.7920 | win | win |
| `signed` | 2.7383 | 2.5701 | 2.6910 | inconclusive | inconclusive |
| `smooth` | 3.5794 | 3.2012 | 3.4074 | loss | inconclusive |
| `window` | 3.4783 | 3.3079 | 3.3107 | inconclusive | inconclusive |
| `counts` | 3.1287 | 4.2837 | 4.5892 | win | win |
| `packets` | 1.1269 | 2.0612 | 1.9965 | win | win |
| `vec_sum_i64` | 3.1834 | 3.0432 | 3.1970 | inconclusive | inconclusive |
| `u64_to_str` | 62.7860 | 148.2076 | 73.5685 | win | inconclusive |
| `vec_index_write` | 0.0949 | 1.5991 | 3.2315 | win | win |
| `textstat` | 12.4262 | 10.9100 | 12.4265 | inconclusive | inconclusive |
| `ledger` | 8.9310 | 7.7327 | 8.3249 | inconclusive | inconclusive |
| `manifest` | 4.6614 | 5.0470 | 4.8620 | inconclusive | inconclusive |
| `balance` | 26.1703 | 28.8135 | 28.1894 | inconclusive | inconclusive |
| `tokens` | 0.8092 | 2.1019 | 1.8810 | win | win |
| `expenses` | 23.6653 | 23.0432 | 23.0315 | inconclusive | inconclusive |
| `tokens-large` | 14.1705 | 18.5585 | 14.9380 | win | inconclusive |
| `tcp` | 1.6365 | 4.1720 | 3.9820 | win | win |
| `fanout` | 10.3590 | 14.1765 | 17.0690 | win | win |
| `http` | 21.7235 | 26.4745 | 27.3110 | inconclusive | inconclusive |
| `http-patch` | 30.0120 | 33.2265 | 35.8105 | inconclusive | win |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.2313 | 3.3067 | 3.1241 | lead | lead |
| `bytes_eq` | 0.8380 | 0.6155 | 0.7878 | behind | behind |
| `str_split_lines` | 1.3142 | 1.2318 | 1.5071 | behind | lead |
| `u64_to_str` | 66.2785 | 67.6840 | 61.0656 | lead | behind |
| `str_to_u64` | 1.5213 | 4.1199 | 2.0112 | lead | lead |
| `hex_encode` | 0.4735 | 0.3794 | 0.1759 | behind | behind |
| `hex_decode` | 1.0269 | 1.0251 | 0.4541 | behind | behind |
| `json_parse` | 2.6689 | 34.7253 | 5.7091 | lead | lead |
| `blake3_16mb` | 5.7649 | 5.2265 | 7.8544 | behind | lead |
| `arena_alloc_20k` | 0.5490 | 0.6061 | 0.5158 | lead | behind |
| `interner_100k` | 20.5354 | 22.2243 | 3.1328 | lead | behind |
| `bitset_and` | 0.0523 | 0.2140 | 0.0864 | lead | lead |
| `map_u64_lookup` | 0.9330 | 4.6799 | 1.2910 | lead | lead |
| `map_str_insert` | 40.4147 | 28.1242 | 8.8212 | behind | behind |
| `diff_10k` | 15.9473 | 10.7257 | 9.8034 | behind | behind |
| `str_push` | 0.1973 | 1.1157 | 1.4014 | lead | lead |
| `map_count_words` | 55.3822 | 23.4093 | 20.1737 | behind | behind |
| `vec_sort_str` | 17.5190 | 6.0418 | 5.1804 | behind | behind |
| `str_join` | 41.0701 | 23.6576 | 28.8585 | behind | behind |
| `vec_sort_u64` | 6.9339 | 3.8325 | 1.6944 | behind | behind |
| `bytes_push` | 6.5194 | 4.4287 | 2.3363 | behind | behind |
| `map_insert_u64` | 53.0446 | 160.0490 | 49.8378 | lead | behind |
| `vec_index_write` | 0.0134 | 1.3776 | 1.2994 | lead | lead |
| `vec_push_pop` | 6.4662 | 18.2114 | 4.5935 | lead | behind |
| `vec_push` | 5.2917 | 23.3549 | 4.6804 | lead | behind |
| `heapsort` | 320.2147 | 458.9474 | 269.9125 | lead | behind |
| `nbody` | 141.5565 | 152.1505 | 114.9005 | lead | behind |
| `particles` | 127.7681 | 659.7942 | 145.3195 | lead | lead |
| `hashmap` | 77.5308 | 38.3631 | 43.9270 | behind | behind |
| `ast_enum_fold` | 21.9571 | 8.7603 | 10.4486 | behind | behind |
| `closure_hof_chain` | 1.0282 | 1.7620 | 2.0264 | lead | lead |
| `fails_propagate` | 17.3440 | 6.7146 | 7.2114 | behind | behind |
| `service_dispatch` | 11.3732 | 12.6753 | 12.7910 | lead | lead |
| `alloc_churn_mixed` | 48.4402 | 33.7697 | 45.1240 | behind | behind |
| `nested_map_vec_mut` | 39.8077 | 17.3184 | 17.0634 | behind | behind |
| `bytes_find_any` | 13.5417 | 20.0817 | 18.2886 | lead | lead |
| `utf8_validate_16mb` | 1.2556 | 1.1213 | 1.2579 | behind | lead |
| `f64_parse_and_fmt` | 11.3732 | 10.0615 | 7.2640 | behind | behind |
| `wire_varint_codec` | 106.3877 | 22.1097 | 19.7461 | behind | behind |
| `zstd_decompress` | 11.9125 | 8.1451 | 7.1919 | behind | behind |
| `sha256_16mb` | 13.8982 | 17.2969 | 14.0431 | lead | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-scans
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the ten-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
