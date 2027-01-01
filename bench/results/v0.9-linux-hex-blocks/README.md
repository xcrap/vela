# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `ce88a2a`](https://github.com/xcrap/vela/commit/ce88a2aa9f916cef90c277ea60a71ef80f382ffe), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **12 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 13 wins, 14 inconclusive and 0 losses. Against Rust, it recorded 14 wins, 13 inconclusive and 0 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 14 workloads, Blood on 21 and Rust on 6. Elapsed times describe these runs only. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

The [earlier run](../v0.9-linux-extensions/README.md) includes the full measurements that prompted a closer look at hex decoding.

## Compiler changes

- On x86-64 CPUs with AVX-512 VBMI and the required OS support, the decoder converts 128 hex digits into 64 bytes per iteration for outputs of at least 4,096 bytes. It rejects non-ASCII bytes and invalid digits, then clears the output on failure. Shorter inputs and other CPUs retain the existing AVX2 or scalar paths.
- A byte or word sum leaves a cursor just past the last element. That address can fall inside the mapping’s padding. The compiler now clears the temporary register so the collector can reuse a dead mapping. Other live references still protect the buffer. This matters when repeatedly decoding hex into a fresh buffer and summing its bytes.
- The x86-64 vector initializer checks whether a saved frame slot lies entirely below the arena. When it does, the compiler can combine allocation and initialization. Even a one-byte overlap takes the ordinary path.
- When joining strings, the x86-64 copy loop can load a two- to four-byte separator once and reuse it across four- to eight-byte fields. It resumes the general copy loop at the first other width.
- The JSON reader can scan up to 32 spaces at a time after a space or newline. Short string tails are hashed in groups of eight, four, two and one byte. Generated code can also branch directly on a comparison and use constant indices in checked reads.
- For eligible three-coordinate updates on CPUs with AVX-512F and VL, the compiler keeps three values in vector registers and can process two independent distances together. The additions stay in source order. A failed division check retries the uncommitted iteration in the ordinary path. Other CPUs keep the existing code.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 8 / 5 / 0 | 8 / 5 / 0 | 8/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 2 / 4 / 0 | 2 / 4 / 0 | 2/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 25 / 0 / 16 | 15 / 0 / 26 | 14/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `hex_encode` | 0.2398 | 0.2103 | 0.8287 | 0.3107 | 0.2558 | 0.6397 |
| `hex_decode` | 0.2903 | 0.6477 | 0.8181 | 0.2206 | 0.4114 | 0.6370 |
| `str_push` | 0.1570 | 0.9722 | 0.8155 | 0.1489 | 0.9764 | 0.7337 |
| `str_join` | 30.0575 | 20.9741 | 19.6021 | 31.1765 | 27.3327 | 26.2757 |
| `bytes_push` | 0.8760 | 2.3065 | 3.7144 | 0.5210 | 2.4048 | 3.0067 |
| `vec_push` | 6.6888 | 4.3332 | 21.0476 | 5.9977 | 3.5875 | 20.6753 |
| `arena_alloc_20k` | 0.6846 | 0.5391 | 0.6725 | 0.6126 | 0.6132 | 0.6438 |
| `alloc_churn_mixed` | 26.8043 | 42.0506 | 33.2319 | 37.1261 | 54.3728 | 36.4410 |
| `nbody` | 114.3845 | 112.7643 | 149.0714 | 108.4948 | 117.6014 | 156.1076 |
| `json_parse` | 2.5475 | 5.9118 | 36.5638 | 2.7863 | 6.1483 | 38.1622 |

- [Four of the ten workloads](https://xcrap.github.io/vela/benchmarks/#repeat) had lower medians than both rivals on both schedules. They were hex decoding, JSON event parsing, string growth and byte vector growth.
- Hex decoding took 55% less time than the faster rival in the full run and 46% less in the repeat. JSON event parsing took 57% and 55% less. The [JSON streams](public/README.md) include hashing strings, handling escapes and converting numbers. Blood led Vela on all three files.
- N-body trailed Blood by 1.4% in the full run and beat both rivals in the repeat. Mixed allocation led both in the full run and trailed Rust by 1.9% in the repeat.
- String joining trailed the faster rival by 53% in the full run and 19% in the repeat. Vela finished behind at least one rival in all 18 process comparisons.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.8728 | 3.2493 | 3.2766 | win | win |
| `lcg` | 0.2732 | 0.8576 | 0.7892 | win | win |
| `remainder` | 6.1086 | 7.1116 | 7.0370 | win | win |
| `hailstone` | 2.7496 | 2.5431 | 2.5132 | inconclusive | inconclusive |
| `strings` | 0.8961 | 4.2710 | 2.7969 | win | win |
| `structs` | 4.7723 | 6.0204 | 6.2680 | win | win |
| `heap` | 1.4699 | 3.3130 | 3.4109 | win | win |
| `modules` | 0.0763 | 0.6792 | 0.6795 | win | win |
| `signed` | 2.8536 | 2.8019 | 2.7049 | inconclusive | inconclusive |
| `smooth` | 3.7223 | 3.5123 | 3.5569 | inconclusive | inconclusive |
| `window` | 3.5752 | 2.9821 | 3.2150 | inconclusive | inconclusive |
| `counts` | 2.5798 | 4.1013 | 4.6893 | win | win |
| `packets` | 1.0266 | 1.8821 | 1.6442 | inconclusive | inconclusive |
| `vec_sum_i64` | 3.1254 | 3.1981 | 2.7285 | inconclusive | inconclusive |
| `u64_to_str` | 62.9858 | 157.2557 | 66.3751 | win | inconclusive |
| `vec_index_write` | 0.0107 | 1.7753 | 3.3921 | win | win |
| `textstat` | 13.2099 | 10.7948 | 13.0893 | inconclusive | inconclusive |
| `ledger` | 8.0156 | 8.2324 | 8.1574 | inconclusive | inconclusive |
| `manifest` | 3.0149 | 3.5620 | 3.7048 | win | win |
| `balance` | 23.5767 | 26.2771 | 24.8940 | inconclusive | inconclusive |
| `tokens` | 1.3277 | 3.1181 | 3.0948 | win | win |
| `expenses` | 39.3615 | 36.9882 | 34.8669 | inconclusive | inconclusive |
| `tokens-large` | 21.9330 | 27.5365 | 22.1200 | inconclusive | inconclusive |
| `tcp` | 1.6870 | 4.0715 | 3.9065 | win | win |
| `fanout` | 8.9285 | 9.7500 | 16.0220 | inconclusive | win |
| `http` | 27.6085 | 29.2460 | 30.3780 | inconclusive | inconclusive |
| `http-patch` | 34.4115 | 37.4970 | 36.8075 | win | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.5535 | 3.3252 | 3.2007 | lead | lead |
| `bytes_eq` | 0.9792 | 0.8652 | 0.8439 | behind | behind |
| `str_split_lines` | 1.2743 | 1.4436 | 1.6566 | lead | lead |
| `u64_to_str` | 58.9353 | 67.5312 | 58.1082 | lead | behind |
| `str_to_u64` | 1.8218 | 4.5504 | 2.0647 | lead | lead |
| `hex_encode` | 0.2398 | 0.8287 | 0.2103 | lead | behind |
| `hex_decode` | 0.2903 | 0.8181 | 0.6477 | lead | lead |
| `json_parse` | 2.5475 | 36.5638 | 5.9118 | lead | lead |
| `blake3_16mb` | 6.1008 | 5.8350 | 9.4082 | behind | lead |
| `arena_alloc_20k` | 0.6846 | 0.6725 | 0.5391 | behind | behind |
| `interner_100k` | 34.2710 | 22.6494 | 2.7893 | behind | behind |
| `bitset_and` | 0.0463 | 0.0829 | 0.0824 | lead | lead |
| `map_u64_lookup` | 0.8155 | 3.3278 | 1.3063 | lead | lead |
| `map_str_insert` | 28.9407 | 38.4008 | 7.0203 | lead | behind |
| `diff_10k` | 13.4694 | 8.0625 | 7.1611 | behind | behind |
| `str_push` | 0.1570 | 0.8155 | 0.9722 | lead | lead |
| `map_count_words` | 43.4401 | 17.2897 | 17.5351 | behind | behind |
| `vec_sort_str` | 13.4337 | 4.6072 | 3.6162 | behind | behind |
| `str_join` | 30.0575 | 19.6021 | 20.9741 | behind | behind |
| `vec_sort_u64` | 8.8863 | 4.5063 | 1.7781 | behind | behind |
| `bytes_push` | 0.8760 | 3.7144 | 2.3065 | lead | lead |
| `map_insert_u64` | 51.4619 | 155.0830 | 50.2839 | lead | behind |
| `vec_index_write` | 0.0658 | 1.6064 | 1.3705 | lead | lead |
| `vec_push_pop` | 7.8782 | 21.2329 | 6.0254 | lead | behind |
| `vec_push` | 6.6888 | 21.0476 | 4.3332 | lead | behind |
| `heapsort` | 323.4952 | 521.4989 | 281.9179 | lead | behind |
| `nbody` | 114.3845 | 149.0714 | 112.7643 | lead | behind |
| `particles` | 126.7507 | 658.8276 | 150.7775 | lead | lead |
| `hashmap` | 53.3097 | 36.2224 | 36.9366 | behind | behind |
| `ast_enum_fold` | 19.1595 | 9.0086 | 9.9638 | behind | behind |
| `closure_hof_chain` | 0.9782 | 1.8341 | 1.8009 | lead | lead |
| `fails_propagate` | 16.7129 | 7.6256 | 6.8601 | behind | behind |
| `service_dispatch` | 9.5917 | 9.8252 | 9.3548 | lead | behind |
| `alloc_churn_mixed` | 26.8043 | 33.2319 | 42.0506 | lead | lead |
| `nested_map_vec_mut` | 39.0036 | 17.7129 | 14.9762 | behind | behind |
| `bytes_find_any` | 16.4264 | 21.5639 | 17.4653 | lead | lead |
| `utf8_validate_16mb` | 1.2920 | 1.4665 | 1.2149 | lead | behind |
| `f64_parse_and_fmt` | 8.7195 | 9.8820 | 6.5953 | lead | behind |
| `wire_varint_codec` | 93.1261 | 21.9307 | 18.2296 | behind | behind |
| `zstd_decompress` | 14.6324 | 14.2235 | 9.5038 | behind | behind |
| `sha256_16mb` | 15.2874 | 14.0017 | 14.9518 | behind | behind |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-hex-blocks
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the ten-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
