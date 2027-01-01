# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `8fec808`](https://github.com/xcrap/vela/commit/8fec80800aa304ab542771a0bd478ca7d4e99d21), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **11 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 13 wins, 14 inconclusive and 0 losses. Against Rust, it recorded 12 wins, 15 inconclusive and 0 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 19 workloads, Blood on 15 and Rust on 7. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## Compiler changes

- On x86-64 CPUs with AVX-512F and VL, the compiler groups up to four independent three-coordinate distance calculations. It preserves the order of the additions and rounds each square root, product and division separately. If a checked denominator is zero, the compiler replays the iteration in order before publishing any updates. Dependent calculations and machines without the required features keep the existing paths.
- For a short join whose result cannot escape, Vela can write into temporary storage in the register bank. This requires proof that the result is only measured or traversed and that the ordinary allocation would fit. The fast path handles up to 16 strings of four to eight bytes with a one- to four-byte separator. Longer inputs, other widths and uncertain lifetimes use the ordinary join.
- A fresh byte vector with a repeating fill can write 64 bytes at a time with a masked final store. A word vector initialized with a sequence of products can fill two groups of eight together. Both optimizations keep the checks on capacity, stack layout and CPU support.
- With AVX-512BW and the required OS support, the hex encoder can expand 64 input bytes into 128 digits in each iteration for inputs of at least 4,096 bytes. An overlapping final block stays within the input and the fresh output. Shorter inputs and other CPUs use the AVX2 or scalar paths.
- The full JSON stream trials included alternatives for string hashing, whitespace and number conversion. None established a consistent lead over both competitors. This revision keeps the existing parser and adds tests for high bytes at block boundaries.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 8 / 5 / 0 | 9 / 4 / 0 | 8/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 27 / 0 / 14 | 21 / 0 / 20 | 19/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `hex_encode` | 0.2045 | 0.1621 | 0.3924 | 0.2649 | 0.1782 | 0.6293 |
| `hex_decode` | 0.2131 | 0.4498 | 0.5725 | 0.4060 | 0.4768 | 0.8194 |
| `str_push` | 0.1491 | 1.0341 | 0.6178 | 0.1713 | 1.2173 | 1.0104 |
| `str_join` | 21.8505 | 26.2385 | 23.5101 | 23.0399 | 24.4943 | 23.9817 |
| `bytes_push` | 0.6816 | 2.9234 | 3.5987 | 0.6519 | 2.4072 | 3.2526 |
| `vec_push` | 5.6311 | 3.2687 | 18.7929 | 8.8228 | 3.5804 | 23.8523 |
| `arena_alloc_20k` | 0.6473 | 0.6417 | 0.7263 | 0.7060 | 0.6428 | 0.7880 |
| `alloc_churn_mixed` | 26.6408 | 45.0826 | 33.2227 | 29.2354 | 38.9959 | 36.4625 |
| `nbody` | 93.4544 | 130.8324 | 186.6835 | 76.9992 | 116.4384 | 149.3104 |
| `json_parse` | 2.5865 | 6.9822 | 39.2946 | 2.3404 | 6.7189 | 36.7104 |

- [Seven of the ten repeated workloads](https://xcrap.github.io/vela/benchmarks/#repeat) recorded lower elapsed medians than both rivals on both schedules. They were N-body, mixed allocation, string joining, hex decoding, string growth, byte vector growth and JSON event parsing.
- N-body took 28.6% less time than the faster rival in the full run and 33.9% less in the repeat. Mixed allocation took 19.8% less on each schedule. String joining had smaller leads of 7.1% and 3.9%.
- Blood led on hex encoding and on the [three full JSON streams](public/README.md). Those files include string hashing, escape handling and number conversion. JSON event parsing writes into a supplied buffer.


## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.8131 | 3.2124 | 3.2158 | win | win |
| `lcg` | 0.2754 | 0.7393 | 0.7000 | win | win |
| `remainder` | 5.5594 | 6.1830 | 6.5866 | inconclusive | win |
| `hailstone` | 2.7732 | 2.4328 | 2.3146 | inconclusive | inconclusive |
| `strings` | 0.9011 | 3.7817 | 2.6947 | win | win |
| `structs` | 4.6097 | 5.9935 | 6.1416 | win | win |
| `heap` | 1.3012 | 3.3582 | 3.2893 | win | win |
| `modules` | 0.0690 | 0.6855 | 0.6845 | win | win |
| `signed` | 2.7128 | 2.6464 | 2.6855 | inconclusive | inconclusive |
| `smooth` | 3.7589 | 3.7804 | 3.5041 | inconclusive | inconclusive |
| `window` | 3.3097 | 3.1533 | 3.1134 | inconclusive | inconclusive |
| `counts` | 2.6900 | 4.0311 | 5.0048 | win | win |
| `packets` | 0.8967 | 1.8122 | 1.7626 | win | win |
| `vec_sum_i64` | 2.8459 | 2.8184 | 2.9296 | inconclusive | inconclusive |
| `u64_to_str` | 63.5046 | 150.9633 | 62.7462 | win | inconclusive |
| `vec_index_write` | 0.0071 | 1.5818 | 3.2724 | win | win |
| `textstat` | 12.8637 | 10.8204 | 13.4975 | inconclusive | inconclusive |
| `ledger` | 7.4251 | 7.5490 | 6.7109 | inconclusive | inconclusive |
| `manifest` | 4.7353 | 4.9771 | 5.6782 | inconclusive | inconclusive |
| `balance` | 24.8411 | 27.8036 | 26.9664 | inconclusive | inconclusive |
| `tokens` | 1.1056 | 2.8896 | 2.3256 | win | win |
| `expenses` | 23.4697 | 23.2094 | 20.9482 | inconclusive | inconclusive |
| `tokens-large` | 26.5555 | 28.6320 | 25.2935 | inconclusive | inconclusive |
| `tcp` | 1.5545 | 3.0595 | 2.5920 | win | win |
| `fanout` | 13.0140 | 20.4405 | 21.8215 | inconclusive | win |
| `http` | 23.3405 | 29.5110 | 25.7965 | inconclusive | inconclusive |
| `http-patch` | 31.1885 | 37.6135 | 33.0515 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.1679 | 2.3511 | 3.1670 | lead | lead |
| `bytes_eq` | 0.8417 | 0.8537 | 0.7587 | lead | behind |
| `str_split_lines` | 1.2205 | 1.7463 | 1.3545 | lead | lead |
| `u64_to_str` | 66.8401 | 70.0511 | 87.4282 | lead | lead |
| `str_to_u64` | 2.3254 | 6.4195 | 2.9662 | lead | lead |
| `hex_encode` | 0.2045 | 0.3924 | 0.1621 | lead | behind |
| `hex_decode` | 0.2131 | 0.5725 | 0.4498 | lead | lead |
| `json_parse` | 2.5865 | 39.2946 | 6.9822 | lead | lead |
| `blake3_16mb` | 6.2378 | 6.1760 | 7.9981 | behind | lead |
| `arena_alloc_20k` | 0.6473 | 0.7263 | 0.6417 | lead | behind |
| `interner_100k` | 31.3805 | 21.7440 | 2.6876 | behind | behind |
| `bitset_and` | 0.0591 | 0.0818 | 0.1025 | lead | lead |
| `map_u64_lookup` | 0.7905 | 4.6096 | 1.3705 | lead | lead |
| `map_str_insert` | 38.3706 | 26.9321 | 8.1083 | behind | behind |
| `diff_10k` | 11.0643 | 7.6472 | 7.4838 | behind | behind |
| `str_push` | 0.1491 | 0.6178 | 1.0341 | lead | lead |
| `map_count_words` | 42.8850 | 16.5009 | 17.4568 | behind | behind |
| `vec_sort_str` | 12.8511 | 4.3444 | 3.0734 | behind | behind |
| `str_join` | 21.8505 | 23.5101 | 26.2385 | lead | lead |
| `vec_sort_u64` | 9.3336 | 3.8320 | 2.0108 | behind | behind |
| `bytes_push` | 0.6816 | 3.5987 | 2.9234 | lead | lead |
| `map_insert_u64` | 52.1533 | 193.1189 | 53.3667 | lead | lead |
| `vec_index_write` | 0.0141 | 2.0710 | 2.1826 | lead | lead |
| `vec_push_pop` | 12.2097 | 24.8924 | 7.3729 | lead | behind |
| `vec_push` | 5.6311 | 18.7929 | 3.2687 | lead | behind |
| `heapsort` | 303.5567 | 575.2557 | 307.3128 | lead | lead |
| `nbody` | 93.4544 | 186.6835 | 130.8324 | lead | lead |
| `particles` | 118.8418 | 683.9056 | 141.3804 | lead | lead |
| `hashmap` | 51.9254 | 35.8488 | 41.6594 | behind | behind |
| `ast_enum_fold` | 19.9523 | 7.9933 | 9.4668 | behind | behind |
| `closure_hof_chain` | 0.9668 | 2.1574 | 1.7277 | lead | lead |
| `fails_propagate` | 19.6678 | 6.3495 | 6.6827 | behind | behind |
| `service_dispatch` | 10.9633 | 11.3283 | 10.2650 | lead | behind |
| `alloc_churn_mixed` | 26.6408 | 33.2227 | 45.0826 | lead | lead |
| `nested_map_vec_mut` | 49.9072 | 16.7907 | 13.8495 | behind | behind |
| `bytes_find_any` | 13.1604 | 21.4751 | 14.8490 | lead | lead |
| `utf8_validate_16mb` | 1.1858 | 1.2631 | 1.1221 | lead | behind |
| `f64_parse_and_fmt` | 12.1848 | 12.8292 | 7.1707 | lead | behind |
| `wire_varint_codec` | 96.6627 | 19.4270 | 17.1831 | behind | behind |
| `zstd_decompress` | 12.4252 | 10.6952 | 11.6341 | behind | behind |
| `sha256_16mb` | 14.4286 | 13.8963 | 16.0613 | behind | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-quad
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the ten-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
