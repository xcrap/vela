# Vela, Blood and Rust on Linux x86-64

We ran [self-hosted Vela `b594d5a`](https://github.com/xcrap/vela/commit/b594d5a0d2ac138c1155d317d5429d6c992998e3), Blood 0.0.24 and Rust 1.101.0 on a shared AMD EPYC 9V74. All three used optimized native builds. Each comparison used the same inputs and checked the answers. Timing suites ran one at a time.

Vela beat both rivals on **13 of 27** strict CPU workloads. The gate failed. Against Blood, Vela recorded 14 wins, 13 inconclusive and 0 losses. Against Rust, it recorded 15 wins, 12 inconclusive and 0 losses.

In the separate 41-workload run, Vela had the lowest elapsed median on 26 workloads, Blood on 11 and Rust on 4. These are elapsed times on one shared host. The [21 public comparisons](public/README.md) include specialist tools, native library adapters and compressed module sizes.

## What changed

- For a checked range of distinct keys and an empty dictionary with enough reserved space, Vela can copy each key and hash into the new dictionary in batches. This avoids repeating a lookup for each new key. It still builds the index, collision chains, values and insertion order. Other cases use the usual operations. Entry batches grow on demand up to 1,024 entries, so a partially filled batch can leave up to 40 KiB unused per large dictionary.
- The [hash table port](../../upstream/full/vela/compute.vel) issues two independent bucket reads before following their chains. The nested collection port calls the interner directly. Both preserve the original keys, probes and updates.
- The x86-64 backend forwards checked varint arguments and unpacked fields through registers. On supported CPUs it derives the encoded width from the deposited bits and masks the store to exactly that many bytes. Wide values and unsupported CPUs keep the scalar path.
- The compiler uses a single division for decimal ratios when both operands are exact in binary64. The file reader scans short coefficients and exponents together and still checks ambiguous values against the rounding midpoint. The [native adapter](../../upstream/full/native/decimal.hpp) has a separate formatting and parsing path for `f64_parse_and_fmt`.
- The [Zstandard comparison](../../upstream/full/zstd.md) selects the pinned decoder’s prefetch path on Linux x86-64. The compiler can fold consecutive checked little-endian words in registers while preserving the original final iteration. This comparison includes library and compiler changes.
- The `diff_10k` port checks whether every possible line match is unique and ordered. In that case it can mark gaps directly. This input qualifies. Rust and Blood run Myers, as Vela still does for ambiguous matches. This row includes an algorithmic difference. The [edit tests](../../upstream/full/test_ports.py) compare all marks against an independent Myers implementation.

No benchmark input, competitor implementation, validation rule or threshold changed.

## All nine suites

The CPU rows count wins / inconclusive / losses. The elapsed row counts lower / equal / higher medians. The last column requires a lead over each rival in that row.

| Raw samples | vs Rust | vs Blood | Ahead of both |
| --- | --- | --- | ---: |
| [Kernels](kernels.json) | 9 / 4 / 0 | 9 / 4 / 0 | 9/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 2 / 1 / 0 | 2/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 34 / 0 / 7 | 27 / 0 / 14 | 26/41 |

## Repeat on one logical CPU

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU and rotates all orders twice. Each process reports the median of five passes. Values below are medians of those process results in milliseconds. Both schedules include losses. Small gaps on a shared host can reverse.

| Workload | Vela | Blood | Rust | Vela (repeat) | Blood (repeat) | Rust (repeat) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `interner_100k` | 12.6649 | 3.8402 | 30.4300 | 7.3228 | 3.8660 | 22.6066 |
| `map_str_insert` | 18.0389 | 8.0570 | 27.0538 | 11.4127 | 7.0677 | 27.7139 |
| `map_count_words` | 15.3169 | 18.7541 | 20.3397 | 14.5111 | 19.4026 | 20.2907 |
| `map_insert_u64` | 64.1144 | 51.2503 | 182.8555 | 49.0507 | 59.3719 | 166.8218 |
| `nested_map_vec_mut` | 29.4824 | 16.4560 | 18.0000 | 26.3975 | 14.9692 | 18.2824 |
| `hashmap` | 44.9373 | 36.1805 | 34.9720 | 40.8450 | 37.6270 | 37.5418 |
| `vec_sort_str` | 2.9994 | 3.3377 | 4.4630 | 2.6226 | 4.0184 | 5.0776 |
| `vec_sort_u64` | 2.6042 | 1.7544 | 4.0523 | 2.8752 | 2.1771 | 4.4453 |
| `wire_varint_codec` | 38.3683 | 23.3673 | 25.5387 | 19.6350 | 16.9870 | 19.1461 |
| `diff_10k` | 3.9091 | 5.6116 | 7.9717 | 4.0899 | 7.5909 | 8.6136 |
| `ast_enum_fold` | 19.4995 | 5.9620 | 7.0365 | 18.9974 | 9.3942 | 7.7453 |
| `fails_propagate` | 17.0052 | 7.8754 | 7.0403 | 14.3462 | 6.2721 | 5.9439 |
| `alloc_churn_mixed` | 28.2240 | 39.1720 | 33.5657 | 27.4778 | 39.3161 | 35.4121 |
| `arena_alloc_20k` | 0.5476 | 0.5675 | 0.5577 | 0.4798 | 0.5252 | 0.5227 |
| `nbody` | 80.5182 | 122.5621 | 179.7711 | 81.3305 | 128.3171 | 158.7042 |
| `hex_encode` | 0.2544 | 0.2184 | 0.3965 | 0.1840 | 0.1595 | 0.3693 |
| `hex_decode` | 0.2105 | 0.3435 | 0.6596 | 0.3108 | 0.3817 | 0.6198 |
| `str_push` | 0.1457 | 0.9436 | 0.9399 | 0.1736 | 1.0771 | 0.8968 |
| `str_join` | 26.9826 | 31.0589 | 28.9122 | 25.1202 | 26.3042 | 24.8373 |
| `bytes_push` | 1.5635 | 3.4411 | 4.8470 | 0.6877 | 3.0501 | 4.3538 |
| `vec_push` | 4.4377 | 4.7173 | 23.9186 | 3.8132 | 3.8171 | 21.1234 |
| `vec_push_pop` | 5.0583 | 7.5800 | 25.3414 | 5.5391 | 5.6362 | 22.9213 |
| `json_parse` | 2.9507 | 11.9897 | 48.5456 | 3.0602 | 7.1845 | 40.4481 |
| `zstd_decompress` | 13.0348 | 13.3223 | 13.2384 | 8.0417 | 6.5648 | 7.9931 |
| `f64_parse_and_fmt` | 11.6293 | 10.5480 | 10.4014 | 8.5653 | 6.4719 | 8.9695 |

Across 25 workloads, Vela finished first in both runs on 12 and last in both runs on 5. The order changed on the other 8 workloads or Vela finished between the two rivals. Word counting led twice. String interning and string key insertion beat Rust both times, while Blood finished first. Vela finished last twice on hash lookups, nested map updates and varints. Decimal conversion overtook Rust on the repeat. Zstandard decompression moved from first to last.

Vela led both rivals twice on `map_count_words`, `vec_sort_str`, `diff_10k`, `alloc_churn_mixed`, `arena_alloc_20k`, `nbody`, `hex_decode`, `str_push`, `bytes_push`, `vec_push`, `vec_push_pop`, `json_parse`.

Vela trailed both rivals twice on `nested_map_vec_mut`, `hashmap`, `wire_varint_codec`, `ast_enum_fold`, `fails_propagate`.

See the [public comparisons](public/README.md) for whole JSON files, command-line tools, media and WebAssembly.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds. The suite files include the per-process observations, compiler options and machine details.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.8718 | 3.5557 | 3.1242 | win | win |
| `lcg` | 0.3030 | 0.8539 | 0.7765 | win | win |
| `remainder` | 6.0795 | 7.0819 | 7.6333 | win | win |
| `hailstone` | 2.7821 | 3.0333 | 2.7986 | inconclusive | inconclusive |
| `strings` | 1.0430 | 4.6201 | 3.1793 | win | win |
| `structs` | 5.4148 | 6.5930 | 7.2951 | win | win |
| `heap` | 1.4802 | 3.6687 | 3.6282 | win | win |
| `modules` | 0.0766 | 0.6177 | 0.7914 | win | win |
| `signed` | 3.0807 | 2.9873 | 2.9179 | inconclusive | inconclusive |
| `smooth` | 3.9159 | 4.1549 | 4.0163 | inconclusive | inconclusive |
| `window` | 3.5877 | 3.6014 | 3.4334 | inconclusive | inconclusive |
| `counts` | 2.9843 | 4.2930 | 4.9903 | win | win |
| `packets` | 1.1527 | 1.9417 | 1.8381 | win | win |
| `vec_sum_i64` | 3.3844 | 3.2048 | 2.9574 | inconclusive | inconclusive |
| `u64_to_str` | 59.7639 | 158.6173 | 70.8354 | win | win |
| `vec_index_write` | 0.0063 | 1.6805 | 3.5832 | win | win |
| `textstat` | 12.9648 | 9.7781 | 12.5972 | inconclusive | inconclusive |
| `ledger` | 7.8977 | 8.1250 | 8.3573 | inconclusive | inconclusive |
| `manifest` | 5.0911 | 6.4576 | 7.5807 | inconclusive | inconclusive |
| `balance` | 29.0299 | 30.9279 | 36.9717 | inconclusive | inconclusive |
| `tokens` | 0.8952 | 2.6255 | 2.1097 | win | win |
| `expenses` | 26.2464 | 24.2657 | 23.2494 | inconclusive | inconclusive |
| `tokens-large` | 19.8085 | 23.7345 | 20.5335 | win | inconclusive |
| `tcp` | 1.9585 | 4.7930 | 4.4230 | win | win |
| `fanout` | 12.1470 | 18.3205 | 17.1455 | inconclusive | win |
| `http` | 22.6815 | 27.0195 | 25.6730 | win | inconclusive |
| `http-patch` | 38.5225 | 38.2880 | 40.7245 | inconclusive | inconclusive |

## Elapsed results

There is no pass threshold for elapsed medians. Each workload uses the [pinned Blood suite](../../upstream/full/README.md).

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.5871 | 3.3376 | 3.8607 | lead | lead |
| `bytes_eq` | 1.2471 | 1.5173 | 1.1395 | lead | behind |
| `str_split_lines` | 1.4878 | 1.6658 | 1.7937 | lead | lead |
| `u64_to_str` | 68.3584 | 75.7815 | 72.4222 | lead | lead |
| `str_to_u64` | 1.6153 | 3.9547 | 2.0271 | lead | lead |
| `hex_encode` | 0.2544 | 0.3965 | 0.2184 | lead | behind |
| `hex_decode` | 0.2105 | 0.6596 | 0.3435 | lead | lead |
| `json_parse` | 2.9507 | 48.5456 | 11.9897 | lead | lead |
| `blake3_16mb` | 6.0771 | 9.0304 | 9.9585 | lead | lead |
| `arena_alloc_20k` | 0.5476 | 0.5577 | 0.5675 | lead | lead |
| `interner_100k` | 12.6649 | 30.4300 | 3.8402 | lead | behind |
| `bitset_and` | 0.0555 | 0.3803 | 0.1010 | lead | lead |
| `map_u64_lookup` | 0.9918 | 4.6116 | 1.9092 | lead | lead |
| `map_str_insert` | 18.0389 | 27.0538 | 8.0570 | lead | behind |
| `diff_10k` | 3.9091 | 7.9717 | 5.6116 | lead | lead |
| `str_push` | 0.1457 | 0.9399 | 0.9436 | lead | lead |
| `map_count_words` | 15.3169 | 20.3397 | 18.7541 | lead | lead |
| `vec_sort_str` | 2.9994 | 4.4630 | 3.3377 | lead | lead |
| `str_join` | 26.9826 | 28.9122 | 31.0589 | lead | lead |
| `vec_sort_u64` | 2.6042 | 4.0523 | 1.7544 | lead | behind |
| `bytes_push` | 1.5635 | 4.8470 | 3.4411 | lead | lead |
| `map_insert_u64` | 64.1144 | 182.8555 | 51.2503 | lead | behind |
| `vec_index_write` | 0.0157 | 3.0153 | 2.6754 | lead | lead |
| `vec_push_pop` | 5.0583 | 25.3414 | 7.5800 | lead | lead |
| `vec_push` | 4.4377 | 23.9186 | 4.7173 | lead | lead |
| `heapsort` | 338.5230 | 575.4311 | 291.9492 | lead | behind |
| `nbody` | 80.5182 | 179.7711 | 122.5621 | lead | lead |
| `particles` | 118.4223 | 662.3669 | 165.5465 | lead | lead |
| `hashmap` | 44.9373 | 34.9720 | 36.1805 | behind | behind |
| `ast_enum_fold` | 19.4995 | 7.0365 | 5.9620 | behind | behind |
| `closure_hof_chain` | 1.0720 | 2.0286 | 2.1195 | lead | lead |
| `fails_propagate` | 17.0052 | 7.0403 | 7.8754 | behind | behind |
| `service_dispatch` | 14.2616 | 15.4222 | 12.6685 | lead | behind |
| `alloc_churn_mixed` | 28.2240 | 33.5657 | 39.1720 | lead | lead |
| `nested_map_vec_mut` | 29.4824 | 18.0000 | 16.4560 | behind | behind |
| `bytes_find_any` | 13.5725 | 19.0272 | 17.4284 | lead | lead |
| `utf8_validate_16mb` | 1.3488 | 1.2822 | 1.4141 | behind | lead |
| `f64_parse_and_fmt` | 11.6293 | 10.4014 | 10.5480 | behind | behind |
| `wire_varint_codec` | 38.3683 | 25.5387 | 23.3673 | behind | behind |
| `zstd_decompress` | 13.0348 | 13.2384 | 13.3223 | lead | lead |
| `sha256_16mb` | 13.4516 | 15.7502 | 17.6953 | lead | lead |

## Reproduce

See the [Linux instructions](../../README.md#native-linux-x86-64). Replay every native verdict, median and repeat from the repository root.

```sh
d=bench/results/v0.9-linux-codecs
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
```

To rerun the 25-workload repeat, use `python3 -B "$d/check.py" --run WORKERS --report FRESH.json` with the `vx`, `bvr` and `rs` executables from the full run. The script checks their SHA-256 digests and the pinned checksums before recording any results.
