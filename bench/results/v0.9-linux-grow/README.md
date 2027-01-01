# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `3175882`](https://github.com/xcrap/vela/commit/3175882af8eca9046db232429906b6af958dafa2), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **12 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 13 wins, 13 inconclusive and 1 loss. Against Rust, it recorded 15 wins, 10 inconclusive and 2 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 21 workloads, Blood on 14 and Rust on 6. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## Compiler changes

- For a fresh word vector that doubles from eight, the x86-64 compiler can reserve its final geometric capacity before an uninterrupted loop of appends. When the allocator can reclaim an exclusively owned block at the end of the arena, the loop can overwrite its payload directly. The allocator still clears spare words and padding. Other growth patterns keep the checked path.
- The x86-64 compiler keeps shifts, bitwise operations and low products in registers across more record loops. It can fold a word address into its load and use a copied operand directly after checking other entries and later uses. Frame access and fault exits keep the original register values.
- The JSON trials covered string hashing, whitespace, fixed-point digits, guarded reads and parser control flow. None showed a consistent lead over both rivals on the full files. The published run uses the existing JSON reader.
- We added `vec_push_pop` to the one-CPU repeat to check how vector writes affect immediate reads. All ten prior workloads remain in the repeat.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 9 / 3 / 1 | 8 / 4 / 1 | 8/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 2 / 3 / 1 | 2 / 4 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 25 / 0 / 16 | 21 / 0 / 20 | 21/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `hex_encode` | 0.1934 | 0.2121 | 0.3407 | 0.3663 | 0.2673 | 0.6055 |
| `hex_decode` | 0.2873 | 0.4554 | 0.7512 | 0.4192 | 0.5313 | 0.6691 |
| `str_push` | 0.1498 | 1.2163 | 0.8885 | 0.1698 | 1.5065 | 1.0481 |
| `str_join` | 22.9110 | 30.9375 | 29.1833 | 22.3867 | 29.9623 | 26.0449 |
| `bytes_push` | 1.2564 | 3.0858 | 3.6990 | 0.9705 | 2.7341 | 3.9585 |
| `vec_push` | 3.6057 | 4.6859 | 23.3874 | 3.4727 | 3.7691 | 22.4683 |
| `vec_push_pop` | 5.9373 | 5.6056 | 22.0248 | 6.3858 | 8.2539 | 25.5114 |
| `arena_alloc_20k` | 0.7444 | 0.5584 | 0.9128 | 0.4611 | 0.5705 | 0.8131 |
| `alloc_churn_mixed` | 26.3966 | 40.9345 | 32.2473 | 29.7352 | 48.0840 | 40.0573 |
| `nbody` | 92.1153 | 133.4267 | 180.1915 | 93.0939 | 130.6284 | 179.0654 |
| `json_parse` | 3.1702 | 12.2762 | 49.9720 | 2.9501 | 7.8678 | 38.9540 |

- Vela led 10 of 11 workloads on one CPU. [Eight led on both schedules](https://xcrap.github.io/vela/benchmarks/#repeat) — hex decoding, string growth, string joining, byte vector growth, word vector growth, mixed allocation, N-body and JSON event parsing.
- Word vector growth took 23.1% less time than the faster rival in the full run and 7.9% less in the repeat. Blood took the lead in the full run on push-and-pop and arena allocation. Vela led both of those in the repeat. Hex encoding switched in the opposite direction.
- Blood led all [three full JSON streams](public/README.md). Vela finished ahead of Rust on GSoC and CITM. Those files include string hashing, escape handling and number conversion. JSON event parsing writes into a supplied buffer.


## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9267 | 3.0806 | 3.4553 | win | win |
| `lcg` | 0.3016 | 0.7253 | 0.7882 | win | win |
| `remainder` | 5.6691 | 7.8037 | 7.4318 | win | win |
| `hailstone` | 2.9475 | 2.7513 | 2.5863 | loss | loss |
| `strings` | 0.9402 | 4.9309 | 2.8425 | win | win |
| `structs` | 4.5456 | 6.2285 | 5.9415 | win | inconclusive |
| `heap` | 1.3936 | 3.0640 | 3.1947 | win | win |
| `modules` | 0.0758 | 0.6600 | 0.6722 | win | win |
| `signed` | 3.0818 | 2.9597 | 2.8426 | inconclusive | inconclusive |
| `smooth` | 4.1179 | 3.9131 | 3.9149 | inconclusive | inconclusive |
| `window` | 3.7781 | 3.3544 | 3.4059 | inconclusive | inconclusive |
| `counts` | 2.9076 | 4.4605 | 4.9396 | win | win |
| `packets` | 1.3755 | 2.0937 | 2.3568 | win | win |
| `vec_sum_i64` | 3.0684 | 3.2077 | 3.1120 | inconclusive | inconclusive |
| `u64_to_str` | 62.6736 | 163.8802 | 68.1069 | win | inconclusive |
| `vec_index_write` | 0.0077 | 1.8172 | 3.9135 | win | win |
| `textstat` | 13.5013 | 9.6862 | 12.5463 | loss | inconclusive |
| `ledger` | 8.4250 | 8.4847 | 7.9694 | inconclusive | inconclusive |
| `manifest` | 4.2783 | 5.2591 | 5.6018 | inconclusive | win |
| `balance` | 23.7789 | 27.2590 | 26.5764 | win | inconclusive |
| `tokens` | 1.0339 | 3.2040 | 3.1473 | win | win |
| `expenses` | 30.8021 | 26.8360 | 25.4288 | inconclusive | inconclusive |
| `tokens-large` | 14.7170 | 18.4415 | 14.5945 | inconclusive | inconclusive |
| `tcp` | 1.3615 | 2.8875 | 3.3195 | win | win |
| `fanout` | 12.6055 | 19.6120 | 24.3655 | win | win |
| `http` | 26.9625 | 29.5765 | 30.7085 | inconclusive | inconclusive |
| `http-patch` | 43.2840 | 49.3160 | 49.6195 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 3.9375 | 3.1231 | 3.4567 | behind | behind |
| `bytes_eq` | 1.1162 | 0.7516 | 0.8412 | behind | behind |
| `str_split_lines` | 0.9444 | 1.5653 | 1.0804 | lead | lead |
| `u64_to_str` | 58.5948 | 78.7443 | 74.3775 | lead | lead |
| `str_to_u64` | 2.0281 | 4.2993 | 2.4953 | lead | lead |
| `hex_encode` | 0.1934 | 0.3407 | 0.2121 | lead | lead |
| `hex_decode` | 0.2873 | 0.7512 | 0.4554 | lead | lead |
| `json_parse` | 3.1702 | 49.9720 | 12.2762 | lead | lead |
| `blake3_16mb` | 5.5264 | 7.1998 | 10.0966 | lead | lead |
| `arena_alloc_20k` | 0.7444 | 0.9128 | 0.5584 | lead | behind |
| `interner_100k` | 35.6074 | 28.1202 | 3.2126 | behind | behind |
| `bitset_and` | 0.0658 | 0.1470 | 0.1101 | lead | lead |
| `map_u64_lookup` | 0.8069 | 2.9612 | 1.1090 | lead | lead |
| `map_str_insert` | 35.8389 | 28.0149 | 6.3916 | behind | behind |
| `diff_10k` | 11.6703 | 8.8718 | 6.0830 | behind | behind |
| `str_push` | 0.1498 | 0.8885 | 1.2163 | lead | lead |
| `map_count_words` | 49.7496 | 20.9894 | 19.0730 | behind | behind |
| `vec_sort_str` | 17.4570 | 8.0024 | 4.6876 | behind | behind |
| `str_join` | 22.9110 | 29.1833 | 30.9375 | lead | lead |
| `vec_sort_u64` | 7.8632 | 4.1195 | 1.6908 | behind | behind |
| `bytes_push` | 1.2564 | 3.6990 | 3.0858 | lead | lead |
| `map_insert_u64` | 56.6725 | 198.3251 | 61.3925 | lead | lead |
| `vec_index_write` | 0.0141 | 1.5596 | 1.4064 | lead | lead |
| `vec_push_pop` | 5.9373 | 22.0248 | 5.6056 | lead | behind |
| `vec_push` | 3.6057 | 23.3874 | 4.6859 | lead | lead |
| `heapsort` | 350.1853 | 538.8203 | 288.9800 | lead | behind |
| `nbody` | 92.1153 | 180.1915 | 133.4267 | lead | lead |
| `particles` | 109.9511 | 710.7849 | 174.3132 | lead | lead |
| `hashmap` | 52.3333 | 37.2446 | 38.3575 | behind | behind |
| `ast_enum_fold` | 15.5344 | 5.4178 | 8.0050 | behind | behind |
| `closure_hof_chain` | 0.7638 | 1.3808 | 1.4798 | lead | lead |
| `fails_propagate` | 17.1289 | 6.4044 | 8.1687 | behind | behind |
| `service_dispatch` | 11.3759 | 10.1171 | 11.1800 | behind | behind |
| `alloc_churn_mixed` | 26.3966 | 32.2473 | 40.9345 | lead | lead |
| `nested_map_vec_mut` | 42.5508 | 19.6132 | 19.5717 | behind | behind |
| `bytes_find_any` | 13.2286 | 17.4536 | 14.8489 | lead | lead |
| `utf8_validate_16mb` | 1.1693 | 1.5156 | 1.0707 | lead | behind |
| `f64_parse_and_fmt` | 10.3038 | 9.5135 | 7.2163 | behind | behind |
| `wire_varint_codec` | 87.9674 | 20.8045 | 15.7532 | behind | behind |
| `zstd_decompress` | 13.2779 | 9.7826 | 8.0027 | behind | behind |
| `sha256_16mb` | 13.5860 | 14.1188 | 16.1579 | lead | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-grow
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the eleven-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
