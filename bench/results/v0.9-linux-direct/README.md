# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `3be1175`](https://github.com/xcrap/vela/commit/3be1175dba74b99349c636c004b261189c8b2b5e), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **13 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 14 wins, 13 inconclusive and 0 losses. Against Rust, it recorded 15 wins, 12 inconclusive and 0 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 20 workloads, Blood on 17 and Rust on 4. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## What changed

- The streaming reader accumulates its 13 counters locally and publishes them after validating the whole document. A bounded scanner handles flat objects with plain keys and nonnegative integers or empty containers. It reads and hashes every key. Escapes, nested values, unsupported numbers and a full scratch buffer send the object to the ordinary parser.
- Short read paths use a stack buffer until the file opens. Directory sorting alternates its input and temporary storage. The log search checks for a matching suffix first and uses the complete expression to verify candidates. On x86-64, vector search also covers one-, two- and three-byte literals.
- The x86-64 compiler recognizes checked reductions over byte arrays and borrowed slices. It verifies the range once and leaves the last iteration to the original code. This keeps the final registers, bounds diagnostics and flags intact.
- Vela’s compression driver still reads every file before starting the codec. For decompression it reuses output space while reading the originals, retaining only the compressed streams. Linux can use huge pages for large buffers. Vela and Rust use the same libdeflate adapter and Blood uses its own codec.

No benchmark input, competitor implementation, validation rule or threshold changed.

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
| [Upstream elapsed](full.json) | 26 / 0 / 15 | 22 / 0 / 19 | 20/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `hex_encode` | 0.2488 | 0.1516 | 0.3930 | 0.1490 | 0.1943 | 0.5713 |
| `hex_decode` | 0.2490 | 0.3302 | 0.4838 | 0.3275 | 0.4100 | 0.8916 |
| `str_push` | 0.1976 | 1.1409 | 0.8893 | 0.1707 | 0.9275 | 0.8231 |
| `str_join` | 24.6414 | 32.5041 | 27.6341 | 21.0572 | 26.5815 | 24.0242 |
| `bytes_push` | 2.0145 | 3.5937 | 4.9587 | 0.5211 | 2.3776 | 3.8785 |
| `vec_push` | 3.9513 | 3.5534 | 22.8657 | 2.4586 | 3.9874 | 19.7833 |
| `vec_push_pop` | 11.2311 | 6.7595 | 26.7715 | 5.9155 | 6.5541 | 24.1159 |
| `arena_alloc_20k` | 0.5261 | 0.4755 | 0.5838 | 0.5750 | 0.6019 | 0.5318 |
| `alloc_churn_mixed` | 37.5658 | 46.0348 | 48.2619 | 29.0873 | 46.3833 | 37.4416 |
| `nbody` | 91.6102 | 136.9178 | 175.2392 | 82.7583 | 121.8436 | 177.1356 |
| `json_parse` | 2.4483 | 7.5799 | 38.4629 | 3.7072 | 8.5483 | 42.8051 |

Vela led both rivals in both schedules on seven workloads. These were hex decoding, string growth, string joining, byte growth, mixed allocation, N-body and JSON event parsing.

Vela also led on hex encoding, vector growth and vector push/pop in the one-CPU repeat. Blood had the lowest elapsed medians on those three in the full run. Arena allocation changed leaders from Blood to Rust, with Vela second both times.

The [complete JSON files](public/README.md) exercise a different task from `json_parse`. Vela recorded a lower median than Rust on all three files. Blood had the lowest median on each. On the CITM catalog, Vela took 1.9172 ms per pass, Blood 1.4196 ms and Rust 3.0351 ms.

## Run conditions

The initial application build ran out of disk space during dependency compilation. We reran that suite from the start using temporary storage in memory for all three languages. The large Tokens build used the same storage. A separate cache filled during the fanout build. We cleared temporary compiler caches and restarted that suite. No samples from interrupted suites enter these results.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9904 | 3.6185 | 3.7258 | win | win |
| `lcg` | 0.3222 | 0.7558 | 0.8464 | win | win |
| `remainder` | 6.3148 | 7.2108 | 7.0144 | win | inconclusive |
| `hailstone` | 2.6506 | 2.8775 | 2.6764 | inconclusive | inconclusive |
| `strings` | 0.9578 | 4.5242 | 2.8616 | win | win |
| `structs` | 5.2307 | 6.2169 | 6.5502 | inconclusive | win |
| `heap` | 1.5100 | 3.1506 | 3.3647 | win | win |
| `modules` | 0.0787 | 0.6673 | 0.6968 | win | win |
| `signed` | 2.9624 | 2.9629 | 2.7230 | inconclusive | inconclusive |
| `smooth` | 3.9576 | 3.8096 | 3.5756 | inconclusive | inconclusive |
| `window` | 3.3809 | 3.4764 | 3.4281 | inconclusive | inconclusive |
| `counts` | 2.8630 | 4.2624 | 4.9464 | win | win |
| `packets` | 0.9767 | 2.2194 | 2.0125 | win | win |
| `vec_sum_i64` | 3.2438 | 3.4466 | 3.1645 | inconclusive | inconclusive |
| `u64_to_str` | 65.2921 | 148.6166 | 67.2670 | win | inconclusive |
| `vec_index_write` | 0.0060 | 1.5424 | 3.5094 | win | win |
| `textstat` | 16.3999 | 13.9297 | 17.2315 | inconclusive | inconclusive |
| `ledger` | 9.6015 | 9.9903 | 8.4771 | inconclusive | inconclusive |
| `manifest` | 3.7529 | 4.8212 | 4.7120 | win | win |
| `balance` | 27.3531 | 31.3980 | 31.6086 | inconclusive | inconclusive |
| `tokens` | 0.9485 | 2.0525 | 1.6867 | win | win |
| `expenses` | 22.3478 | 19.9196 | 19.2799 | inconclusive | inconclusive |
| `tokens-large` | 21.3335 | 24.1140 | 22.1565 | inconclusive | inconclusive |
| `tcp` | 1.4100 | 2.9935 | 3.3995 | win | win |
| `fanout` | 10.6730 | 17.9000 | 21.6500 | win | win |
| `http` | 24.6825 | 34.5425 | 35.9385 | win | win |
| `http-patch` | 37.4020 | 38.1145 | 39.2645 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 3.2589 | 3.1631 | 3.9509 | behind | lead |
| `bytes_eq` | 1.1682 | 1.1212 | 1.7729 | behind | lead |
| `str_split_lines` | 1.3970 | 1.5379 | 1.6410 | lead | lead |
| `u64_to_str` | 65.3540 | 70.4589 | 66.5816 | lead | lead |
| `str_to_u64` | 2.0415 | 4.6300 | 2.3169 | lead | lead |
| `hex_encode` | 0.2488 | 0.3930 | 0.1516 | lead | behind |
| `hex_decode` | 0.2490 | 0.4838 | 0.3302 | lead | lead |
| `json_parse` | 2.4483 | 38.4629 | 7.5799 | lead | lead |
| `blake3_16mb` | 6.7105 | 6.8275 | 8.6742 | lead | lead |
| `arena_alloc_20k` | 0.5261 | 0.5838 | 0.4755 | lead | behind |
| `interner_100k` | 25.3524 | 21.6170 | 2.3811 | behind | behind |
| `bitset_and` | 0.0486 | 0.1032 | 0.0788 | lead | lead |
| `map_u64_lookup` | 0.6824 | 1.8842 | 1.0606 | lead | lead |
| `map_str_insert` | 34.7538 | 25.5143 | 5.8742 | behind | behind |
| `diff_10k` | 12.0243 | 8.6571 | 8.3008 | behind | behind |
| `str_push` | 0.1976 | 0.8893 | 1.1409 | lead | lead |
| `map_count_words` | 53.3900 | 19.6364 | 20.4686 | behind | behind |
| `vec_sort_str` | 19.8721 | 6.2800 | 4.9100 | behind | behind |
| `str_join` | 24.6414 | 27.6341 | 32.5041 | lead | lead |
| `vec_sort_u64` | 6.4582 | 4.3539 | 1.5166 | behind | behind |
| `bytes_push` | 2.0145 | 4.9587 | 3.5937 | lead | lead |
| `map_insert_u64` | 60.4485 | 162.9846 | 56.9344 | lead | behind |
| `vec_index_write` | 0.3452 | 2.0230 | 2.2399 | lead | lead |
| `vec_push_pop` | 11.2311 | 26.7715 | 6.7595 | lead | behind |
| `vec_push` | 3.9513 | 22.8657 | 3.5534 | lead | behind |
| `heapsort` | 338.3515 | 609.2904 | 300.5072 | lead | behind |
| `nbody` | 91.6102 | 175.2392 | 136.9178 | lead | lead |
| `particles` | 124.6697 | 716.2704 | 144.3810 | lead | lead |
| `hashmap` | 62.9279 | 41.7956 | 43.7899 | behind | behind |
| `ast_enum_fold` | 18.8462 | 6.8985 | 6.4751 | behind | behind |
| `closure_hof_chain` | 0.9614 | 2.5025 | 2.2219 | lead | lead |
| `fails_propagate` | 25.6679 | 12.2367 | 8.9951 | behind | behind |
| `service_dispatch` | 12.5963 | 13.0178 | 13.7247 | lead | lead |
| `alloc_churn_mixed` | 37.5658 | 48.2619 | 46.0348 | lead | lead |
| `nested_map_vec_mut` | 39.9880 | 16.7511 | 15.9438 | behind | behind |
| `bytes_find_any` | 15.8340 | 21.5552 | 17.9771 | lead | lead |
| `utf8_validate_16mb` | 1.1849 | 1.5311 | 1.7596 | lead | lead |
| `f64_parse_and_fmt` | 12.2241 | 11.8647 | 10.4526 | behind | behind |
| `wire_varint_codec` | 103.4869 | 19.9693 | 16.8034 | behind | behind |
| `zstd_decompress` | 11.6447 | 11.2163 | 8.5976 | behind | behind |
| `sha256_16mb` | 15.6513 | 16.2230 | 16.0729 | lead | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-direct
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the eleven-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
