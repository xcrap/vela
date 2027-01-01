# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `d72a0a1`](https://github.com/xcrap/vela/commit/d72a0a180c9173348528a281cb8dba41265d8e55), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **12 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 13 wins, 14 inconclusive and 0 losses. Against Rust, it recorded 13 wins, 14 inconclusive and 0 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 18 workloads, Blood on 21 and Rust on 2. Elapsed times describe these runs only. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

The [next full run](../v0.9-linux-hex-blocks/README.md) includes the wide hex decoder. Each run compares Vela directly with the same two languages.

## Compiler changes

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
| [Kernels](kernels.json) | 7 / 6 / 0 | 7 / 6 / 0 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 2 / 4 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 25 / 0 / 16 | 19 / 0 / 22 | 18/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `hex_encode` | 0.4328 | 0.2139 | 0.5334 | 0.1951 | 0.1658 | 0.4945 |
| `hex_decode` | 0.4237 | 0.5061 | 0.8073 | 0.3224 | 0.2934 | 0.6000 |
| `str_push` | 0.1683 | 1.3872 | 1.0989 | 0.1470 | 0.8504 | 0.5960 |
| `str_join` | 32.0436 | 25.4861 | 24.4851 | 30.8565 | 26.9693 | 24.7110 |
| `bytes_push` | 1.0246 | 2.2804 | 4.4558 | 0.5130 | 2.2686 | 3.7243 |
| `vec_push` | 7.1442 | 3.8612 | 21.4426 | 7.2462 | 3.4265 | 21.5789 |
| `arena_alloc_20k` | 0.4732 | 0.4331 | 0.4745 | 0.4301 | 0.4053 | 0.5031 |
| `alloc_churn_mixed` | 35.1109 | 46.4990 | 38.5071 | 31.1977 | 42.7132 | 38.3003 |
| `nbody` | 114.1771 | 123.7704 | 155.6736 | 125.4764 | 135.1898 | 156.7060 |
| `json_parse` | 4.6363 | 9.3866 | 44.9806 | 2.2799 | 6.9701 | 32.2363 |

- Mixed allocation and N-body had lower medians than both rivals in both schedules. On one CPU, mixed allocation took 31.20 ms against Blood’s 42.71 and Rust’s 38.30. N-body took 125.48 ms against 135.19 and 156.71.
- Hex decoding led both rivals in the full run. In the repeat, Blood finished in 0.2934 ms, Vela in 0.3224 and Rust in 0.6000. Neither schedule put Vela ahead of both rivals on string joining.
- JSON event parsing led both rivals in both schedules. It writes into a supplied buffer. The [full JSON streams](public/README.md) include string hashing, escape handling and number conversion. Blood led Vela on all three files.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9116 | 3.3977 | 3.4795 | win | win |
| `lcg` | 0.3081 | 0.9018 | 0.8656 | win | win |
| `remainder` | 6.3481 | 7.6214 | 7.2959 | inconclusive | inconclusive |
| `hailstone` | 3.0556 | 2.6732 | 2.5364 | inconclusive | inconclusive |
| `strings` | 0.9239 | 4.4506 | 3.1269 | win | win |
| `structs` | 5.6359 | 6.5555 | 6.5112 | inconclusive | inconclusive |
| `heap` | 1.4732 | 3.7004 | 3.8068 | win | win |
| `modules` | 0.0830 | 0.7797 | 0.7253 | win | win |
| `signed` | 3.1624 | 3.0792 | 3.0293 | inconclusive | inconclusive |
| `smooth` | 3.9553 | 3.6468 | 3.8815 | inconclusive | inconclusive |
| `window` | 3.4180 | 3.3169 | 3.5671 | inconclusive | inconclusive |
| `counts` | 3.2952 | 4.4641 | 5.1320 | win | win |
| `packets` | 1.0880 | 2.0927 | 2.0457 | win | win |
| `vec_sum_i64` | 3.4732 | 3.8552 | 3.6144 | inconclusive | inconclusive |
| `u64_to_str` | 65.4032 | 150.6850 | 70.2135 | win | inconclusive |
| `vec_index_write` | 0.0247 | 1.8885 | 4.0316 | win | win |
| `textstat` | 15.5821 | 13.0365 | 15.4123 | inconclusive | inconclusive |
| `ledger` | 7.0495 | 7.0818 | 6.9770 | inconclusive | inconclusive |
| `manifest` | 3.5254 | 4.5923 | 5.5841 | inconclusive | win |
| `balance` | 28.8721 | 35.5958 | 36.9489 | inconclusive | inconclusive |
| `tokens` | 0.9943 | 2.5958 | 2.3739 | win | win |
| `expenses` | 26.0076 | 21.3100 | 22.6353 | inconclusive | inconclusive |
| `tokens-large` | 18.8065 | 21.6195 | 17.5090 | inconclusive | inconclusive |
| `tcp` | 1.5085 | 3.0700 | 3.5475 | win | win |
| `fanout` | 12.0395 | 18.1720 | 21.5175 | win | win |
| `http` | 20.1205 | 22.2960 | 23.3795 | win | win |
| `http-patch` | 31.7590 | 32.5840 | 32.2095 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.0267 | 2.9609 | 4.0709 | lead | lead |
| `bytes_eq` | 0.9243 | 1.2784 | 0.7826 | lead | behind |
| `str_split_lines` | 1.1591 | 1.4008 | 1.2050 | lead | lead |
| `u64_to_str` | 72.7482 | 72.6774 | 71.8487 | behind | behind |
| `str_to_u64` | 2.1266 | 5.1977 | 2.5536 | lead | lead |
| `hex_encode` | 0.4328 | 0.5334 | 0.2139 | lead | behind |
| `hex_decode` | 0.4237 | 0.8073 | 0.5061 | lead | lead |
| `json_parse` | 4.6363 | 44.9806 | 9.3866 | lead | lead |
| `blake3_16mb` | 6.7626 | 7.0798 | 9.5551 | lead | lead |
| `arena_alloc_20k` | 0.4732 | 0.4745 | 0.4331 | lead | behind |
| `interner_100k` | 41.5785 | 30.2183 | 3.8539 | behind | behind |
| `bitset_and` | 0.0737 | 0.1152 | 0.0852 | lead | lead |
| `map_u64_lookup` | 0.7604 | 2.5307 | 1.0374 | lead | lead |
| `map_str_insert` | 46.3964 | 29.1423 | 7.4729 | behind | behind |
| `diff_10k` | 19.7428 | 11.4043 | 10.3212 | behind | behind |
| `str_push` | 0.1683 | 1.0989 | 1.3872 | lead | lead |
| `map_count_words` | 53.7000 | 21.6693 | 18.5526 | behind | behind |
| `vec_sort_str` | 12.8665 | 4.9641 | 4.3067 | behind | behind |
| `str_join` | 32.0436 | 24.4851 | 25.4861 | behind | behind |
| `vec_sort_u64` | 8.3083 | 4.2202 | 1.4716 | behind | behind |
| `bytes_push` | 1.0246 | 4.4558 | 2.2804 | lead | lead |
| `map_insert_u64` | 84.6987 | 193.6290 | 84.4645 | lead | behind |
| `vec_index_write` | 0.0138 | 1.6261 | 1.9820 | lead | lead |
| `vec_push_pop` | 10.3081 | 26.4051 | 7.8393 | lead | behind |
| `vec_push` | 7.1442 | 21.4426 | 3.8612 | lead | behind |
| `heapsort` | 306.3783 | 671.5822 | 298.2447 | lead | behind |
| `nbody` | 114.1771 | 155.6736 | 123.7704 | lead | lead |
| `particles` | 122.2800 | 639.6485 | 148.5238 | lead | lead |
| `hashmap` | 57.8945 | 44.0585 | 41.5351 | behind | behind |
| `ast_enum_fold` | 14.4096 | 7.7273 | 6.5770 | behind | behind |
| `closure_hof_chain` | 0.8483 | 1.6448 | 1.6769 | lead | lead |
| `fails_propagate` | 19.8961 | 9.2129 | 8.7346 | behind | behind |
| `service_dispatch` | 11.2519 | 12.4347 | 11.5686 | lead | lead |
| `alloc_churn_mixed` | 35.1109 | 38.5071 | 46.4990 | lead | lead |
| `nested_map_vec_mut` | 44.2813 | 17.3276 | 15.8683 | behind | behind |
| `bytes_find_any` | 13.2413 | 21.2854 | 19.5540 | lead | lead |
| `utf8_validate_16mb` | 1.2046 | 1.5698 | 1.6240 | lead | lead |
| `f64_parse_and_fmt` | 12.5799 | 11.2897 | 9.3856 | behind | behind |
| `wire_varint_codec` | 88.5301 | 20.6554 | 15.5995 | behind | behind |
| `zstd_decompress` | 9.9322 | 8.5936 | 7.2890 | behind | behind |
| `sha256_16mb` | 14.5460 | 14.3388 | 14.6905 | behind | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-extensions
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the ten-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
