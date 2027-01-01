# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `95573bf`](https://github.com/xcrap/vela/commit/95573bfa009b6b113bf227e6995c684850db648f), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **10 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 12 wins, 15 inconclusive and 0 losses. Against Rust, it recorded 11 wins, 16 inconclusive and 0 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 20 workloads, Blood on 16 and Rust on 5. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## What changed

- The streaming JSON reader folds single-byte escapes into the hash as it scans. It validates Unicode escapes separately. For compact numeric arrays it converts up to 256 values at once, counting only complete rows. The ordinary parser resumes at the first unfinished row. Long numbers and uncertain rounding cases still go through the full decimal reader.
- The x86-64 JSON filter checks literal spellings and scans strings in 16-byte blocks. It falls back to the portable parser for escapes and malformed data.
- The log search worker processes complete lines in the read buffer and copies split lines into reserved space. Short searches on x86-64 resolve the address and logical length of a borrowed byte view before scanning. The tests include unaligned slices next to an unreadable page.
- In straight-line loops, including the arena workload, the x86-64 compiler can keep an unchanged stack operand in a register after ruling out conflicting writes. It also avoids extra copies when shifting a local value. The arena allocation policy is unchanged.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 6 / 7 / 0 | 8 / 5 / 0 | 6/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 26 / 0 / 15 | 21 / 0 / 20 | 20/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `hex_encode` | 0.7539 | 0.5872 | 0.3279 | 0.2037 | 0.1453 | 0.3487 |
| `hex_decode` | 0.5111 | 0.3966 | 0.9039 | 0.2185 | 0.3850 | 0.6394 |
| `str_push` | 0.1564 | 1.4282 | 1.1996 | 0.1527 | 1.0046 | 1.0055 |
| `str_join` | 29.4146 | 29.4372 | 30.1330 | 24.2084 | 34.1733 | 29.0021 |
| `bytes_push` | 0.8852 | 4.4804 | 3.4689 | 1.1435 | 3.1605 | 4.6913 |
| `vec_push` | 4.0882 | 4.8959 | 27.3891 | 4.1837 | 4.3310 | 25.1451 |
| `vec_push_pop` | 7.1220 | 6.4230 | 24.7629 | 8.2120 | 7.3650 | 27.5682 |
| `arena_alloc_20k` | 0.9104 | 0.5299 | 0.7788 | 0.4390 | 0.4894 | 0.6025 |
| `alloc_churn_mixed` | 29.8443 | 42.3956 | 40.4379 | 29.1112 | 46.7613 | 38.9300 |
| `nbody` | 79.7644 | 129.4466 | 174.9895 | 91.8884 | 125.2515 | 160.2544 |
| `json_parse` | 2.8563 | 11.7668 | 55.4511 | 3.0823 | 9.6423 | 48.4013 |

Vela led both rivals in both schedules on seven workloads. These were string growth, string joining, byte growth, vector growth, mixed allocation, N-body and JSON event parsing. String joining was especially close in the first run, with only 0.023 ms between Vela and Blood.

Arena allocation changed leaders. Vela trailed both rivals in the full run and led both on one CPU. Hex decoding also moved into the lead in the repeat. Blood beat Vela on the vector push/pop workload in both runs. Rust led hex encoding in the first run and Blood in the repeat.

The [complete JSON files](public/README.md) exercise a different task from `json_parse`. Blood had the lowest median on all three files. Vela recorded a lower median than Rust on all three, with a gap of less than 1% on the CITM catalog.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9968 | 3.8759 | 4.1603 | win | win |
| `lcg` | 0.3146 | 0.8905 | 0.9946 | win | win |
| `remainder` | 7.2085 | 8.5226 | 8.3429 | inconclusive | win |
| `hailstone` | 3.5421 | 3.0597 | 2.7925 | inconclusive | inconclusive |
| `strings` | 1.0383 | 5.1158 | 3.2550 | win | win |
| `structs` | 5.5975 | 6.6657 | 6.6262 | inconclusive | inconclusive |
| `heap` | 1.6155 | 4.2678 | 4.0267 | win | win |
| `modules` | 0.0948 | 0.8521 | 0.7636 | win | win |
| `signed` | 3.2127 | 3.0969 | 2.9089 | inconclusive | inconclusive |
| `smooth` | 4.0695 | 4.1773 | 3.8359 | inconclusive | inconclusive |
| `window` | 3.8898 | 3.7867 | 3.5760 | inconclusive | inconclusive |
| `counts` | 3.4476 | 4.3069 | 5.3875 | inconclusive | win |
| `packets` | 1.1795 | 2.3984 | 2.2337 | win | win |
| `vec_sum_i64` | 3.2388 | 3.5771 | 3.4864 | inconclusive | inconclusive |
| `u64_to_str` | 66.3764 | 164.2419 | 69.8460 | win | inconclusive |
| `vec_index_write` | 0.0132 | 1.9229 | 3.7225 | win | win |
| `textstat` | 14.2951 | 12.2355 | 15.5260 | inconclusive | inconclusive |
| `ledger` | 7.5021 | 10.7169 | 7.7289 | inconclusive | inconclusive |
| `manifest` | 4.0168 | 4.6805 | 4.6779 | inconclusive | inconclusive |
| `balance` | 32.6392 | 33.3837 | 32.4992 | inconclusive | inconclusive |
| `tokens` | 0.7231 | 1.8940 | 1.7399 | win | win |
| `expenses` | 28.0218 | 26.1799 | 22.2747 | inconclusive | inconclusive |
| `tokens-large` | 17.6125 | 20.9060 | 18.4240 | inconclusive | inconclusive |
| `tcp` | 1.7145 | 4.5690 | 4.0855 | win | win |
| `fanout` | 15.3830 | 23.9130 | 27.2835 | win | win |
| `http` | 26.3050 | 29.8500 | 28.5800 | inconclusive | inconclusive |
| `http-patch` | 37.4930 | 41.5770 | 40.3810 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 3.0105 | 4.1683 | 3.5796 | lead | lead |
| `bytes_eq` | 1.1643 | 1.2293 | 0.9640 | lead | behind |
| `str_split_lines` | 1.6403 | 2.1198 | 1.7527 | lead | lead |
| `u64_to_str` | 68.1154 | 73.9199 | 74.5556 | lead | lead |
| `str_to_u64` | 1.8495 | 4.6412 | 2.7979 | lead | lead |
| `hex_encode` | 0.7539 | 0.3279 | 0.5872 | behind | behind |
| `hex_decode` | 0.5111 | 0.9039 | 0.3966 | lead | behind |
| `json_parse` | 2.8563 | 55.4511 | 11.7668 | lead | lead |
| `blake3_16mb` | 6.6668 | 6.3773 | 8.9307 | behind | lead |
| `arena_alloc_20k` | 0.9104 | 0.7788 | 0.5299 | behind | behind |
| `interner_100k` | 41.1774 | 48.4066 | 4.5500 | lead | behind |
| `bitset_and` | 0.0472 | 0.0893 | 0.0756 | lead | lead |
| `map_u64_lookup` | 0.6816 | 2.8617 | 1.0360 | lead | lead |
| `map_str_insert` | 40.2426 | 26.6697 | 10.1771 | behind | behind |
| `diff_10k` | 17.8704 | 11.8487 | 7.6830 | behind | behind |
| `str_push` | 0.1564 | 1.1996 | 1.4282 | lead | lead |
| `map_count_words` | 50.7723 | 23.6473 | 25.6995 | behind | behind |
| `vec_sort_str` | 15.8795 | 5.9182 | 5.4790 | behind | behind |
| `str_join` | 29.4146 | 30.1330 | 29.4372 | lead | lead |
| `vec_sort_u64` | 6.7705 | 3.6321 | 1.4406 | behind | behind |
| `bytes_push` | 0.8852 | 3.4689 | 4.4804 | lead | lead |
| `map_insert_u64` | 61.4263 | 178.2628 | 54.9525 | lead | behind |
| `vec_index_write` | 0.0138 | 1.4140 | 1.3846 | lead | lead |
| `vec_push_pop` | 7.1220 | 24.7629 | 6.4230 | lead | behind |
| `vec_push` | 4.0882 | 27.3891 | 4.8959 | lead | lead |
| `heapsort` | 351.1846 | 612.4411 | 315.0637 | lead | behind |
| `nbody` | 79.7644 | 174.9895 | 129.4466 | lead | lead |
| `particles` | 126.9768 | 749.0279 | 174.3178 | lead | lead |
| `hashmap` | 66.8965 | 49.9180 | 46.3038 | behind | behind |
| `ast_enum_fold` | 19.6642 | 7.4499 | 11.5656 | behind | behind |
| `closure_hof_chain` | 0.9319 | 1.7070 | 1.8417 | lead | lead |
| `fails_propagate` | 18.2323 | 9.5057 | 14.2941 | behind | behind |
| `service_dispatch` | 12.9540 | 13.3618 | 14.0716 | lead | lead |
| `alloc_churn_mixed` | 29.8443 | 40.4379 | 42.3956 | lead | lead |
| `nested_map_vec_mut` | 50.7327 | 23.1968 | 22.6667 | behind | behind |
| `bytes_find_any` | 15.6070 | 24.0122 | 17.9822 | lead | lead |
| `utf8_validate_16mb` | 1.4118 | 1.6550 | 1.4847 | lead | lead |
| `f64_parse_and_fmt` | 17.7089 | 11.9080 | 9.5610 | behind | behind |
| `wire_varint_codec` | 92.3284 | 22.8070 | 19.9635 | behind | behind |
| `zstd_decompress` | 13.6967 | 8.3203 | 8.1340 | behind | behind |
| `sha256_16mb` | 15.9745 | 16.4475 | 16.4944 | lead | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-streams
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the eleven-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
