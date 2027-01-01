# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `df8390d`](https://github.com/xcrap/vela/commit/df8390d6297daaa7c825e9ed393fef033e70e080), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **11 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 11 wins, 16 inconclusive and 0 losses. Against Rust, it recorded 12 wins, 15 inconclusive and 0 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 23 workloads, Blood on 13 and Rust on 5. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## What changed

- On x86-64 a dictionary update that uses a string key from another dictionary can reuse its stored hash. The code checks the index first. Growth and collisions can still use the ordinary dictionary operations. We left the garbage collector’s allocation policy unchanged.
- The x86-64 sorter partitions medium-sized unsigned arrays and string vectors using bounded scratch space. It checks bucket sizes before finishing the sort. Strings with a short or tied prefix use the original stable merge.
- The x86-64 backend uses BMI1 and BMI2 for suitable variable-length integers and guarded AVX-512 byte stores on supported processors. The ordinary routines handle tails, wider integers and unsupported CPUs. Stack saves and restores can now update the stack pointer once per group.
- The `diff_10k` port checks whether every possible line match is unique and ordered. In that case it can mark gaps directly. This input qualifies. Rust and Blood run Myers, as Vela still does for ambiguous matches. This row includes an algorithmic difference. The [edit tests](../../upstream/full/test_ports.py) compare all marks against an independent Myers implementation.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 7 / 6 / 0 | 7 / 6 / 0 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP GET](http.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 29 / 0 / 12 | 26 / 0 / 15 | 23/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `interner_100k` | 29.3355 | 5.0705 | 51.4634 | 15.8025 | 2.7472 | 29.4330 |
| `map_str_insert` | 36.6315 | 7.7045 | 32.7160 | 26.6746 | 8.3126 | 38.7983 |
| `map_count_words` | 14.5158 | 28.0640 | 18.9440 | 17.5256 | 22.5662 | 19.8300 |
| `map_insert_u64` | 54.5789 | 52.9157 | 205.6970 | 58.6408 | 53.4126 | 185.1693 |
| `nested_map_vec_mut` | 46.6861 | 15.8733 | 16.9657 | 32.8623 | 18.3039 | 20.8973 |
| `hashmap` | 74.1035 | 42.5169 | 44.3121 | 68.0391 | 49.3275 | 44.2437 |
| `vec_sort_str` | 4.2969 | 5.2566 | 7.0061 | 1.8381 | 3.2582 | 4.2173 |
| `vec_sort_u64` | 3.1197 | 1.9186 | 4.6928 | 2.7890 | 1.6781 | 3.8738 |
| `wire_varint_codec` | 40.6468 | 20.3147 | 23.0443 | 22.8499 | 16.8515 | 19.3824 |
| `diff_10k` | 4.8137 | 11.4526 | 15.9730 | 3.4452 | 7.3320 | 8.6525 |
| `ast_enum_fold` | 20.3224 | 12.6100 | 10.9693 | 12.5045 | 5.2049 | 5.2194 |
| `fails_propagate` | 16.5300 | 8.4606 | 8.7139 | 14.1480 | 6.7897 | 6.5691 |
| `alloc_churn_mixed` | 26.0151 | 47.7767 | 38.6649 | 27.2644 | 42.6882 | 32.8184 |
| `arena_alloc_20k` | 0.6797 | 1.0233 | 1.1028 | 0.5313 | 0.4911 | 0.5136 |
| `nbody` | 84.2375 | 133.9975 | 168.0516 | 85.3455 | 121.5599 | 168.8740 |
| `hex_encode` | 0.2099 | 0.1903 | 0.2676 | 0.1703 | 0.1484 | 0.3584 |
| `hex_decode` | 0.2980 | 0.3971 | 0.6001 | 0.2571 | 0.3837 | 0.6317 |
| `str_push` | 0.1626 | 1.3682 | 0.8106 | 0.1655 | 1.2180 | 0.9448 |
| `str_join` | 30.7915 | 32.9758 | 33.9168 | 23.1771 | 29.8223 | 24.9624 |
| `bytes_push` | 2.0679 | 2.8720 | 4.7615 | 0.5275 | 2.1694 | 3.5687 |
| `vec_push` | 3.8385 | 4.3048 | 18.2794 | 3.7528 | 4.6698 | 24.1033 |
| `vec_push_pop` | 6.2030 | 7.2960 | 28.5499 | 5.6407 | 6.2303 | 23.5180 |
| `json_parse` | 3.5916 | 14.0254 | 59.9576 | 3.7118 | 10.3692 | 45.0660 |

Vela led both rivals in both runs on 12 of the 23 workloads, including word counting, string sorting, mixed allocation and N-body. Arena allocation went from first in the full run to third in the repeat. The programs used the same binaries on both schedules.

Vela trailed both rivals in both runs on `nested_map_vec_mut`, `hashmap`, `wire_varint_codec`, `ast_enum_fold`, `fails_propagate`. Blood also led string interning, string key insertion, unsigned integer insertion and sorting, and hex encoding on both schedules.

See the [public comparisons](public/README.md) for whole JSON files, command-line tools, media and WebAssembly.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 1.0111 | 3.1622 | 2.9185 | win | win |
| `lcg` | 0.2763 | 0.7985 | 0.7864 | win | win |
| `remainder` | 5.6429 | 7.0945 | 7.1159 | inconclusive | inconclusive |
| `hailstone` | 2.5542 | 2.5856 | 2.2829 | inconclusive | inconclusive |
| `strings` | 0.9324 | 4.2166 | 2.6413 | win | win |
| `structs` | 5.3808 | 5.7581 | 7.2737 | inconclusive | inconclusive |
| `heap` | 1.5093 | 3.4938 | 3.6837 | win | win |
| `modules` | 0.0700 | 0.7407 | 0.7557 | win | win |
| `signed` | 3.0191 | 3.0264 | 3.1761 | inconclusive | inconclusive |
| `smooth` | 4.0806 | 3.9724 | 3.6790 | inconclusive | inconclusive |
| `window` | 3.3143 | 3.3335 | 3.1454 | inconclusive | inconclusive |
| `counts` | 2.4698 | 3.6274 | 4.4067 | win | win |
| `packets` | 0.9670 | 1.7504 | 1.6728 | win | win |
| `vec_sum_i64` | 2.8697 | 3.1743 | 3.4833 | inconclusive | inconclusive |
| `u64_to_str` | 69.6631 | 169.6315 | 78.9356 | win | inconclusive |
| `vec_index_write` | 0.0102 | 1.7094 | 3.7930 | win | win |
| `textstat` | 11.7818 | 10.3003 | 14.0826 | inconclusive | inconclusive |
| `ledger` | 8.1410 | 9.0253 | 9.4642 | inconclusive | inconclusive |
| `manifest` | 4.3418 | 4.9843 | 5.7652 | inconclusive | inconclusive |
| `balance` | 30.4876 | 33.9903 | 33.4113 | inconclusive | inconclusive |
| `tokens` | 1.5762 | 4.6349 | 4.0594 | win | win |
| `expenses` | 35.1081 | 28.8015 | 28.6328 | inconclusive | inconclusive |
| `tokens-large` | 18.5530 | 22.5465 | 19.5710 | inconclusive | inconclusive |
| `tcp` | 1.5630 | 3.4480 | 3.0815 | win | win |
| `fanout` | 12.9750 | 14.8215 | 16.7840 | inconclusive | inconclusive |
| `http` | 21.9270 | 26.5075 | 26.1555 | win | win |
| `http-patch` | 44.1365 | 45.2100 | 41.5700 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.4685 | 4.0612 | 3.9991 | lead | lead |
| `bytes_eq` | 1.1421 | 1.2285 | 0.9604 | lead | behind |
| `str_split_lines` | 1.0655 | 1.7012 | 1.5131 | lead | lead |
| `u64_to_str` | 66.2520 | 70.4026 | 68.0144 | lead | lead |
| `str_to_u64` | 1.9597 | 5.7138 | 2.9212 | lead | lead |
| `hex_encode` | 0.2099 | 0.2676 | 0.1903 | lead | behind |
| `hex_decode` | 0.2980 | 0.6001 | 0.3971 | lead | lead |
| `json_parse` | 3.5916 | 59.9576 | 14.0254 | lead | lead |
| `blake3_16mb` | 7.4721 | 7.3112 | 11.3170 | behind | lead |
| `arena_alloc_20k` | 0.6797 | 1.1028 | 1.0233 | lead | lead |
| `interner_100k` | 29.3355 | 51.4634 | 5.0705 | lead | behind |
| `bitset_and` | 0.0948 | 0.2295 | 0.2249 | lead | lead |
| `map_u64_lookup` | 0.9204 | 5.6855 | 1.2181 | lead | lead |
| `map_str_insert` | 36.6315 | 32.7160 | 7.7045 | behind | behind |
| `diff_10k` | 4.8137 | 15.9730 | 11.4526 | lead | lead |
| `str_push` | 0.1626 | 0.8106 | 1.3682 | lead | lead |
| `map_count_words` | 14.5158 | 18.9440 | 28.0640 | lead | lead |
| `vec_sort_str` | 4.2969 | 7.0061 | 5.2566 | lead | lead |
| `str_join` | 30.7915 | 33.9168 | 32.9758 | lead | lead |
| `vec_sort_u64` | 3.1197 | 4.6928 | 1.9186 | lead | behind |
| `bytes_push` | 2.0679 | 4.7615 | 2.8720 | lead | lead |
| `map_insert_u64` | 54.5789 | 205.6970 | 52.9157 | lead | behind |
| `vec_index_write` | 0.1696 | 1.6497 | 1.7533 | lead | lead |
| `vec_push_pop` | 6.2030 | 28.5499 | 7.2960 | lead | lead |
| `vec_push` | 3.8385 | 18.2794 | 4.3048 | lead | lead |
| `heapsort` | 423.3586 | 692.8700 | 332.3944 | lead | behind |
| `nbody` | 84.2375 | 168.0516 | 133.9975 | lead | lead |
| `particles` | 137.3383 | 724.4404 | 150.2019 | lead | lead |
| `hashmap` | 74.1035 | 44.3121 | 42.5169 | behind | behind |
| `ast_enum_fold` | 20.3224 | 10.9693 | 12.6100 | behind | behind |
| `closure_hof_chain` | 0.7225 | 2.2129 | 2.0050 | lead | lead |
| `fails_propagate` | 16.5300 | 8.7139 | 8.4606 | behind | behind |
| `service_dispatch` | 11.9650 | 10.9436 | 13.1299 | behind | lead |
| `alloc_churn_mixed` | 26.0151 | 38.6649 | 47.7767 | lead | lead |
| `nested_map_vec_mut` | 46.6861 | 16.9657 | 15.8733 | behind | behind |
| `bytes_find_any` | 16.3238 | 23.4944 | 16.8989 | lead | lead |
| `utf8_validate_16mb` | 1.8288 | 1.4959 | 1.5722 | behind | behind |
| `f64_parse_and_fmt` | 13.3624 | 11.7594 | 8.2038 | behind | behind |
| `wire_varint_codec` | 40.6468 | 23.0443 | 20.3147 | behind | behind |
| `zstd_decompress` | 16.8309 | 13.6446 | 11.4753 | behind | behind |
| `sha256_16mb` | 15.0952 | 13.1439 | 15.5264 | behind | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-collections
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the 23-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
