# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `ca4ad67`](https://github.com/xcrap/vela/commit/ca4ad67ffe62902928588b28addc4ca430ae9a15), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **11 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 13 wins, 14 inconclusive and 0 losses. Against Rust, it recorded 14 wins, 12 inconclusive and 1 loss.

In the separate 41-workload elapsed run, the number of lowest medians was Vela 16, Blood 19, Rust 6. Elapsed times describe these runs only. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## Compiler changes

- The compiler marks normal scope exits for stack-owned word and byte vectors. On Linux x86-64 the allocator can return eligible small buffers to their size class immediately. It checks the block, capacity and alignment. Moved values, borrowed parameters and unwound scopes keep their existing cleanup.
- A checked loop that fills a fresh byte vector can reserve the final power-of-two capacity in one allocation. The fast path covers counts above 512 KiB through 4 MiB. Vector initialization now accounts for the native bridge placing its stack below the allocator.
- A new, exactly sized hex decode buffer can skip the initial payload clear when the decoder overwrites every byte. Invalid digits still clear the output. The compiler also batches checked string loops with constant strides and uses AVX2 for long byte sums where available.
- The JSON reader can skip a helper call when the next byte starts a token. The x86-64 backend scans runs of spaces, groups fractional digits where AVX2 is available and loads bytes independently of the running string hash. The parser retains ordinary paths for unsupported inputs and CPUs.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 8 / 5 / 0 | 8 / 5 / 0 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 2 / 3 / 1 | 2 / 4 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 22 / 0 / 19 | 19 / 0 / 22 | 16/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `hex_encode` | 0.1528 | 0.2914 | 0.3618 | 0.2811 | 0.1999 | 0.3425 |
| `hex_decode` | 0.7575 | 0.4386 | 0.5451 | 0.5410 | 0.3193 | 0.6232 |
| `str_push` | 0.1544 | 1.2145 | 1.0515 | 0.1476 | 0.9055 | 0.7725 |
| `str_join` | 31.1867 | 27.0068 | 23.9103 | 34.1978 | 27.4885 | 26.3677 |
| `bytes_push` | 1.1859 | 2.8206 | 4.8354 | 1.1214 | 2.5040 | 4.0505 |
| `vec_push` | 5.3545 | 2.8512 | 19.3734 | 6.4777 | 3.7577 | 20.5730 |
| `arena_alloc_20k` | 0.4531 | 0.4692 | 0.5115 | 0.5985 | 0.4821 | 0.5508 |
| `alloc_churn_mixed` | 39.4137 | 45.9504 | 37.8891 | 39.3812 | 40.5991 | 36.8566 |
| `nbody` | 131.5064 | 105.3552 | 135.5684 | 135.0107 | 123.5528 | 160.5992 |
| `json_parse` | 2.5475 | 6.4475 | 44.5123 | 2.6490 | 8.2793 | 37.8730 |

Three workloads in this set put Vela first in both schedules. On one CPU, appending bytes took 1.1214 ms, appending a repeated string took 0.1476 ms and parsing JSON events took 2.6490 ms. The [JSON stream comparisons](public/README.md) measure a separate reader on complete files.

Hex encoding and the 20,000-record arena test changed leaders. Vela had the lowest elapsed median in the full run and Blood in the repeat. Blood led hex decoding, vector pushes and N-body in both runs.

Rust led string joins and mixed allocation in both runs. The [mixed workload](../../upstream/full/vela/churn.vel) replaces four vectors per step across 256 slots for 200,000 steps. On one CPU, Rust took 36.8566 ms, Vela 39.3812 ms and Blood 40.5991 ms. The allocation result differs from the arena test, which builds 20,000 records in a batch.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.8767 | 3.3286 | 3.2465 | win | win |
| `lcg` | 0.2482 | 0.8426 | 0.7556 | win | win |
| `remainder` | 6.0363 | 6.8744 | 6.9619 | win | inconclusive |
| `hailstone` | 2.4634 | 2.7320 | 2.6272 | inconclusive | inconclusive |
| `strings` | 0.8513 | 4.1022 | 2.5758 | win | win |
| `structs` | 4.9799 | 6.5247 | 7.2191 | win | win |
| `heap` | 1.4867 | 3.1895 | 3.6026 | win | win |
| `modules` | 0.0742 | 0.5620 | 0.6986 | win | win |
| `signed` | 2.7952 | 2.6738 | 2.5994 | inconclusive | inconclusive |
| `smooth` | 3.7865 | 3.5459 | 3.7922 | inconclusive | inconclusive |
| `window` | 3.4447 | 3.1677 | 3.4096 | inconclusive | inconclusive |
| `counts` | 2.7623 | 4.4069 | 4.6933 | inconclusive | win |
| `packets` | 0.9207 | 1.7347 | 1.8468 | win | win |
| `vec_sum_i64` | 2.5435 | 2.9769 | 2.8108 | inconclusive | inconclusive |
| `u64_to_str` | 72.1409 | 155.9035 | 67.5111 | win | inconclusive |
| `vec_index_write` | 0.0483 | 1.8034 | 3.6800 | win | win |
| `textstat` | 13.0397 | 8.4555 | 10.5687 | loss | inconclusive |
| `ledger` | 9.4509 | 8.1550 | 8.1103 | inconclusive | inconclusive |
| `manifest` | 3.5270 | 3.9062 | 4.2316 | inconclusive | win |
| `balance` | 23.3581 | 30.0588 | 27.3038 | win | inconclusive |
| `tokens` | 0.9770 | 2.1069 | 1.6896 | win | win |
| `expenses` | 25.3218 | 24.8845 | 23.3780 | inconclusive | inconclusive |
| `tokens-large` | 18.4060 | 19.4445 | 16.9430 | inconclusive | inconclusive |
| `tcp` | 1.5975 | 3.5535 | 3.8110 | win | win |
| `fanout` | 12.2230 | 21.6140 | 27.1635 | win | win |
| `http` | 27.6995 | 29.6065 | 35.4970 | inconclusive | inconclusive |
| `http-patch` | 31.5325 | 34.7745 | 33.7720 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 3.7344 | 2.8664 | 3.8937 | behind | lead |
| `bytes_eq` | 0.6538 | 0.8463 | 1.0158 | lead | lead |
| `str_split_lines` | 0.9111 | 1.5050 | 1.1196 | lead | lead |
| `u64_to_str` | 75.3978 | 77.2312 | 85.1767 | lead | lead |
| `str_to_u64` | 3.0220 | 6.3307 | 3.8480 | lead | lead |
| `hex_encode` | 0.1528 | 0.3618 | 0.2914 | lead | lead |
| `hex_decode` | 0.7575 | 0.5451 | 0.4386 | behind | behind |
| `json_parse` | 2.5475 | 44.5123 | 6.4475 | lead | lead |
| `blake3_16mb` | 6.2263 | 6.9935 | 10.0403 | lead | lead |
| `arena_alloc_20k` | 0.4531 | 0.5115 | 0.4692 | lead | lead |
| `interner_100k` | 27.4113 | 21.3646 | 4.0592 | behind | behind |
| `bitset_and` | 0.0688 | 0.1125 | 0.1089 | lead | lead |
| `map_u64_lookup` | 1.0008 | 4.1550 | 1.6613 | lead | lead |
| `map_str_insert` | 39.9701 | 37.6288 | 7.7238 | behind | behind |
| `diff_10k` | 15.5864 | 9.5144 | 9.1140 | behind | behind |
| `str_push` | 0.1544 | 1.0515 | 1.2145 | lead | lead |
| `map_count_words` | 47.8193 | 21.0386 | 15.7089 | behind | behind |
| `vec_sort_str` | 16.2609 | 5.3185 | 3.7222 | behind | behind |
| `str_join` | 31.1867 | 23.9103 | 27.0068 | behind | behind |
| `vec_sort_u64` | 10.7429 | 3.8419 | 1.7885 | behind | behind |
| `bytes_push` | 1.1859 | 4.8354 | 2.8206 | lead | lead |
| `map_insert_u64` | 49.7044 | 162.1109 | 48.8215 | lead | behind |
| `vec_index_write` | 0.0122 | 1.7092 | 1.9346 | lead | lead |
| `vec_push_pop` | 9.0362 | 23.8731 | 6.8709 | lead | behind |
| `vec_push` | 5.3545 | 19.3734 | 2.8512 | lead | behind |
| `heapsort` | 325.6764 | 506.9191 | 308.4102 | lead | behind |
| `nbody` | 131.5064 | 135.5684 | 105.3552 | lead | behind |
| `particles` | 108.3757 | 608.3089 | 135.5205 | lead | lead |
| `hashmap` | 63.8051 | 38.7079 | 37.3709 | behind | behind |
| `ast_enum_fold` | 17.5810 | 7.6409 | 6.0760 | behind | behind |
| `closure_hof_chain` | 0.8092 | 1.3386 | 1.3068 | lead | lead |
| `fails_propagate` | 15.9087 | 5.9490 | 6.1273 | behind | behind |
| `service_dispatch` | 8.8423 | 8.4305 | 9.8852 | behind | lead |
| `alloc_churn_mixed` | 39.4137 | 37.8891 | 45.9504 | behind | lead |
| `nested_map_vec_mut` | 53.9971 | 21.4967 | 19.0100 | behind | behind |
| `bytes_find_any` | 17.3377 | 20.6430 | 20.7580 | lead | lead |
| `utf8_validate_16mb` | 1.3543 | 1.2967 | 1.1963 | behind | behind |
| `f64_parse_and_fmt` | 11.3578 | 11.3223 | 8.3121 | behind | behind |
| `wire_varint_codec` | 96.2683 | 17.6943 | 16.2712 | behind | behind |
| `zstd_decompress` | 9.7517 | 7.1380 | 7.9051 | behind | behind |
| `sha256_16mb` | 14.1445 | 14.5846 | 12.9579 | lead | behind |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-buffers
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the ten-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
