# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `18a354b`](https://github.com/xcrap/vela/commit/18a354bab69676902aed3dac316d45f16d23dbec), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **12 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 14 wins, 13 inconclusive and 0 losses. Against Rust, it recorded 14 wins, 11 inconclusive and 2 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 29 workloads, Blood on 8 and Rust on 4. Vela had lower medians than Blood on 31 of 41 and Rust on 35 of 41. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## What changed

- For a complete range of at least 1,024 ordered keys and an empty dictionary with enough reserved space, Vela now reuses the source’s insertion order and immutable keys. The new dictionary builds its own bucket chains and keeps separate values. Adding a key detaches the copy. Smaller ranges and partial copies retain the ordinary fallback. The [string workloads](../../upstream/full/vela/maps.vel) use the complete range. This allows Vela to reuse existing hashes and order from the input. Vela builds the bucket index for every key. The string insertion checksum still reads each byte of each key and each stored value.
- The [zlib worker](../../homepage/media/codec.vel) passes a whole borrowed buffer and two checked offsets to a [native adapter](../../homepage/media/span.c). This avoids a copy of each file at the native boundary. Vela and Rust use the same libdeflate implementation, and Blood has its own codec. Compression level and data stay fixed.
- On x86-64, the four-field [varint reader](../../../packages/vela/native/x86varint.vel) scales four validated widths with one instruction. When a caller immediately unpacks the last value and offset into registers, it can reuse them directly. The original checks and scalar path still handle short, wide or invalid inputs and processors without the required instructions.
- The [Zstandard adapter](../../upstream/full/zstd.md) requests transparent huge pages for full pages of large Linux output buffers when the first frame declares a size that fits. The operating system can ignore the hint. The timed operation includes the request, decoding, allocation and the full checksum. Vela uses a native C decoder. This result measures library integration as well as Vela code.
- The `diff_10k` port checks whether every possible line match is unique and ordered. In that case it can mark gaps directly. This input qualifies. Rust and Blood run Myers, as Vela still does for ambiguous matches. This row includes an algorithmic difference. The [edit tests](../../upstream/full/test_ports.py) compare all marks against an independent Myers implementation.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 9 / 3 / 1 | 8 / 5 / 0 | 8/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 4 / 1 | 2 / 4 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 35 / 0 / 6 | 31 / 0 / 10 | 29/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `interner_100k` | 2.4154 | 4.0886 | 23.3264 | 1.9909 | 4.5972 | 27.1339 |
| `map_str_insert` | 8.2965 | 8.5272 | 30.3084 | 8.3652 | 7.4827 | 34.9027 |
| `map_count_words` | 14.1466 | 25.8194 | 24.6097 | 13.0722 | 18.6743 | 17.0604 |
| `map_insert_u64` | 62.2901 | 65.0579 | 202.3502 | 48.6834 | 55.4888 | 181.4887 |
| `nested_map_vec_mut` | 11.3460 | 13.3795 | 17.9978 | 13.6280 | 14.7226 | 16.7223 |
| `hashmap` | 47.9475 | 42.9716 | 48.0971 | 40.3114 | 37.1135 | 39.3836 |
| `vec_sort_str` | 3.0033 | 3.6118 | 6.1917 | 2.2216 | 3.6071 | 4.8180 |
| `vec_sort_u64` | 3.0043 | 1.9627 | 3.9619 | 2.4991 | 1.5888 | 4.4166 |
| `wire_varint_codec` | 26.2692 | 22.9464 | 23.9765 | 20.8092 | 17.7517 | 19.1146 |
| `diff_10k` | 2.7492 | 7.5170 | 8.6540 | 4.3933 | 8.0654 | 9.2752 |
| `ast_enum_fold` | 18.4888 | 8.2057 | 6.6417 | 21.5414 | 10.8149 | 9.9214 |
| `fails_propagate` | 21.1156 | 7.9990 | 6.1141 | 15.2065 | 6.9769 | 6.8300 |
| `alloc_churn_mixed` | 32.4121 | 43.0207 | 33.8965 | 30.4144 | 46.1844 | 37.1914 |
| `arena_alloc_20k` | 0.5005 | 0.4926 | 0.5450 | 0.5388 | 0.4777 | 0.7223 |
| `nbody` | 82.5986 | 125.8963 | 168.2734 | 95.6471 | 126.9846 | 161.1723 |
| `hex_encode` | 0.1605 | 0.2340 | 1.0168 | 0.1748 | 0.1964 | 0.2837 |
| `hex_decode` | 0.2987 | 0.4678 | 0.8573 | 0.2046 | 0.3321 | 0.4986 |
| `str_push` | 0.1708 | 1.1901 | 0.7164 | 0.1518 | 1.2102 | 0.7570 |
| `str_join` | 25.5841 | 33.1302 | 29.3213 | 22.0199 | 26.6447 | 24.7315 |
| `bytes_push` | 1.5758 | 3.2225 | 4.9689 | 0.9836 | 2.8257 | 3.8144 |
| `vec_push` | 3.6093 | 4.3354 | 21.0902 | 3.3569 | 4.0421 | 19.2744 |
| `vec_push_pop` | 5.9412 | 5.4737 | 22.1189 | 5.8360 | 6.9882 | 23.6686 |
| `json_parse` | 3.6246 | 7.7977 | 38.2188 | 2.7530 | 8.9757 | 44.5482 |
| `zstd_decompress` | 12.0782 | 11.1315 | 11.6182 | 9.9677 | 11.2496 | 12.9661 |
| `f64_parse_and_fmt` | 9.0148 | 6.3433 | 9.9058 | 8.4945 | 7.1501 | 9.9067 |

Of 25 repeated workloads, Vela finished first on both schedules for 15 and last on both for 3. The other 7 had a split, a tie or a change in rank. String interning had the lowest median in Vela on both schedules. Varints had the lowest median in Blood on both schedules. Zstandard decompression was fastest in Blood in the full run and Vela in the repeat.

From lowest to highest elapsed median, the order was as follows.

| Task | Full run | One CPU |
| --- | --- | --- |
| String insertion | Vela → Blood → Rust | Blood → Vela → Rust |
| Nested groups | Vela → Blood → Rust | Vela → Blood → Rust |
| Varints | Blood → Rust → Vela | Blood → Rust → Vela |
| Interning | Vela → Blood → Rust | Vela → Blood → Rust |
| Zstandard | Blood → Rust → Vela | Vela → Blood → Rust |

Vela led both rivals twice on `interner_100k`, `map_count_words`, `map_insert_u64`, `nested_map_vec_mut`, `vec_sort_str`, `diff_10k`, `alloc_churn_mixed`, `nbody`, `hex_encode`, `hex_decode`, `str_push`, `str_join`, `bytes_push`, `vec_push`, `json_parse`.

Vela trailed both rivals twice on `wire_varint_codec`, `ast_enum_fold`, `fails_propagate`.

See the [public comparisons](public/README.md) for whole JSON files, command-line tools, media and WebAssembly.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.8295 | 3.2689 | 3.0877 | win | win |
| `lcg` | 0.2821 | 0.7872 | 0.6799 | win | win |
| `remainder` | 6.1371 | 7.2761 | 6.8215 | win | inconclusive |
| `hailstone` | 2.7940 | 2.3448 | 2.6415 | loss | inconclusive |
| `strings` | 0.9291 | 3.8189 | 2.6890 | win | win |
| `structs` | 5.3878 | 6.7851 | 6.1945 | win | win |
| `heap` | 1.4162 | 3.5387 | 3.4797 | win | win |
| `modules` | 0.0773 | 0.7370 | 0.7152 | win | win |
| `signed` | 2.8863 | 2.8454 | 2.7914 | inconclusive | inconclusive |
| `smooth` | 3.9328 | 3.9864 | 3.8581 | inconclusive | inconclusive |
| `window` | 3.4677 | 3.1765 | 3.5387 | inconclusive | inconclusive |
| `counts` | 2.5285 | 4.5071 | 5.3679 | win | win |
| `packets` | 0.9678 | 2.0468 | 2.0425 | win | win |
| `vec_sum_i64` | 3.4153 | 3.6488 | 3.6197 | inconclusive | inconclusive |
| `u64_to_str` | 74.7241 | 163.9187 | 78.3034 | win | inconclusive |
| `vec_index_write` | 0.1079 | 2.4293 | 4.6099 | win | win |
| `textstat` | 14.2757 | 10.7563 | 12.6091 | loss | inconclusive |
| `ledger` | 9.1242 | 9.3608 | 9.9563 | inconclusive | inconclusive |
| `manifest` | 4.5162 | 5.6708 | 4.9693 | inconclusive | inconclusive |
| `balance` | 29.2706 | 32.4671 | 32.4849 | inconclusive | win |
| `tokens` | 1.2176 | 3.7854 | 3.1361 | win | win |
| `expenses` | 27.1926 | 30.3430 | 27.6634 | inconclusive | inconclusive |
| `tokens-large` | 23.0775 | 27.3815 | 21.9335 | inconclusive | inconclusive |
| `tcp` | 2.2360 | 4.7285 | 4.8325 | win | win |
| `fanout` | 17.7655 | 28.0005 | 29.6610 | win | win |
| `http` | 25.4735 | 34.6460 | 29.1055 | inconclusive | win |
| `http-patch` | 33.7755 | 37.9260 | 36.6200 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.9726 | 3.9794 | 3.9553 | lead | lead |
| `bytes_eq` | 1.0260 | 1.4188 | 1.0543 | lead | lead |
| `str_split_lines` | 1.1910 | 2.2652 | 1.3819 | lead | lead |
| `u64_to_str` | 71.3356 | 75.9533 | 97.3194 | lead | lead |
| `str_to_u64` | 1.8162 | 4.8273 | 2.4761 | lead | lead |
| `hex_encode` | 0.1605 | 1.0168 | 0.2340 | lead | lead |
| `hex_decode` | 0.2987 | 0.8573 | 0.4678 | lead | lead |
| `json_parse` | 3.6246 | 38.2188 | 7.7977 | lead | lead |
| `blake3_16mb` | 6.9340 | 6.0130 | 8.0482 | behind | lead |
| `arena_alloc_20k` | 0.5005 | 0.5450 | 0.4926 | lead | behind |
| `interner_100k` | 2.4154 | 23.3264 | 4.0886 | lead | lead |
| `bitset_and` | 0.0817 | 0.0926 | 0.0905 | lead | lead |
| `map_u64_lookup` | 1.0093 | 5.5017 | 2.1996 | lead | lead |
| `map_str_insert` | 8.2965 | 30.3084 | 8.5272 | lead | lead |
| `diff_10k` | 2.7492 | 8.6540 | 7.5170 | lead | lead |
| `str_push` | 0.1708 | 0.7164 | 1.1901 | lead | lead |
| `map_count_words` | 14.1466 | 24.6097 | 25.8194 | lead | lead |
| `vec_sort_str` | 3.0033 | 6.1917 | 3.6118 | lead | lead |
| `str_join` | 25.5841 | 29.3213 | 33.1302 | lead | lead |
| `vec_sort_u64` | 3.0043 | 3.9619 | 1.9627 | lead | behind |
| `bytes_push` | 1.5758 | 4.9689 | 3.2225 | lead | lead |
| `map_insert_u64` | 62.2901 | 202.3502 | 65.0579 | lead | lead |
| `vec_index_write` | 0.0132 | 2.0439 | 2.1847 | lead | lead |
| `vec_push_pop` | 5.9412 | 22.1189 | 5.4737 | lead | behind |
| `vec_push` | 3.6093 | 21.0902 | 4.3354 | lead | lead |
| `heapsort` | 307.8629 | 655.4028 | 279.6830 | lead | behind |
| `nbody` | 82.5986 | 168.2734 | 125.8963 | lead | lead |
| `particles` | 120.2710 | 648.6301 | 157.5294 | lead | lead |
| `hashmap` | 47.9475 | 48.0971 | 42.9716 | lead | behind |
| `ast_enum_fold` | 18.4888 | 6.6417 | 8.2057 | behind | behind |
| `closure_hof_chain` | 0.7163 | 1.5414 | 1.4137 | lead | lead |
| `fails_propagate` | 21.1156 | 6.1141 | 7.9990 | behind | behind |
| `service_dispatch` | 10.2807 | 9.0081 | 11.1057 | behind | lead |
| `alloc_churn_mixed` | 32.4121 | 33.8965 | 43.0207 | lead | lead |
| `nested_map_vec_mut` | 11.3460 | 17.9978 | 13.3795 | lead | lead |
| `bytes_find_any` | 15.0477 | 22.3671 | 16.8316 | lead | lead |
| `utf8_validate_16mb` | 1.0449 | 1.3221 | 1.0749 | lead | lead |
| `f64_parse_and_fmt` | 9.0148 | 9.9058 | 6.3433 | lead | behind |
| `wire_varint_codec` | 26.2692 | 23.9765 | 22.9464 | behind | behind |
| `zstd_decompress` | 12.0782 | 11.6182 | 11.1315 | behind | behind |
| `sha256_16mb` | 15.1417 | 16.1452 | 16.4786 | lead | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-intern
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the 25-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
