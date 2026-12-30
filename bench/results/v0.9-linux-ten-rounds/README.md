# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at `d3d18e7`](https://github.com/xcrap/vela/commit/d3d18e72691981ece2a3d16c0635611ddf3b3fef) ran all nine suites in sequence on a shared AMD EPYC 9V74 80-Core Processor with Rust 1.101.0 and Blood 0.0.24. Each run checked program output. The JSON files below contain input details, compiler identities and individual samples.

Vela beat both Rust and Blood on **10 of 27 strict CPU workloads**. The strict performance gate failed. In a separate comparison, Vela recorded a lower elapsed median than both on **5 of 41 workloads**.

## Results by suite

The CPU rows count wins, inconclusive results and losses in that order. The elapsed row counts lower, equal and higher medians. The last column requires a lead over both competitors on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 6 / 1 | 6 / 7 / 0 | 6/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 3 / 2 | 2 / 2 / 2 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 10 / 0 / 31 | 8 / 0 / 33 | 5/41 |

## Ten optimization rounds

Vela reduced temporary loads and stores in numeric expressions, shortened the in-range path for rows of records and delayed a stack adjustment until a checked access fails. The runtime changed how it clears reused allocations, appends vector elements and reads decimal prefixes.

In isolated comparisons against [`446c963`](https://github.com/xcrap/vela/commit/446c9633ca280080672731e73aca147750aacdb3), Window used less CPU in 17 of 24 pairs and N-body in 11 of 12. The median paired reductions were 15.9% and 15.6%. Mixed allocation finished faster in 9 of 20 pairs and used 0.5% more CPU in the median pair. We dropped two byte-update variants and a short byte-sum rewrite after measurements failed to show a consistent gain.

Textstat and Manifest lost to both rivals. Heap and HTTP GET lost to Rust. Large Tokens and unsigned decimal formatting lost to Blood. The standard Tokens fixture beat both. Overall there were 22 wins, 24 inconclusive comparisons and 8 losses across the 54 individual CPU comparisons.

The [scalar loop](scalar/README.md), [numeric](numeric/README.md) and [allocator](allocator/README.md) reports track experiments against earlier Vela builds. They include changes we decided to leave out. The [preceding five rounds](../v0.9-linux-compiler-scans/README.md) used a different starting compiler.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `structs`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`, `fanout`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.8807 | 4.0573 | 3.6823 | win | win |
| `lcg` | 0.3339 | 0.9004 | 0.8554 | win | win |
| `remainder` | 6.3068 | 8.5692 | 8.2377 | inconclusive | inconclusive |
| `hailstone` | 2.7022 | 2.4019 | 2.6828 | inconclusive | inconclusive |
| `strings` | 1.0815 | 5.1106 | 2.8355 | win | win |
| `structs` | 4.6169 | 5.8306 | 6.3332 | win | win |
| `heap` | 3.9623 | 3.1952 | 3.4771 | loss | inconclusive |
| `modules` | 0.0788 | 0.8421 | 0.7745 | win | win |
| `signed` | 3.1427 | 3.3440 | 3.1317 | inconclusive | inconclusive |
| `smooth` | 4.4271 | 4.0890 | 3.8613 | inconclusive | inconclusive |
| `window` | 3.6953 | 3.3918 | 3.1945 | inconclusive | inconclusive |
| `counts` | 2.9246 | 4.3816 | 4.7565 | win | win |
| `packets` | 4.5240 | 2.2842 | 2.4011 | inconclusive | inconclusive |
| `vec_sum_i64` | 3.2646 | 4.0266 | 4.1391 | inconclusive | inconclusive |
| `u64_to_str` | 114.2025 | 197.4236 | 75.7117 | win | loss |
| `vec_index_write` | 0.0146 | 2.2747 | 4.3773 | win | win |
| `textstat` | 62.9559 | 11.7016 | 14.8749 | loss | loss |
| `ledger` | 9.2260 | 7.7414 | 7.5855 | inconclusive | inconclusive |
| `manifest` | 34.9880 | 5.5008 | 6.5242 | loss | loss |
| `balance` | 28.3289 | 29.6137 | 36.4286 | inconclusive | win |
| `tokens` | 1.7763 | 4.1703 | 2.9623 | win | win |
| `expenses` | 32.1895 | 29.8370 | 28.5449 | inconclusive | inconclusive |
| `tokens-large` | 32.4235 | 26.9220 | 22.0965 | inconclusive | loss |
| `tcp` | 2.6460 | 4.7435 | 5.0770 | win | win |
| `fanout` | 29.4965 | 46.4935 | 46.0750 | win | win |
| `http` | 52.2425 | 33.8745 | 42.7470 | loss | inconclusive |
| `http-patch` | 39.1675 | 40.1470 | 35.4940 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians. A lead here describes this run only. The `json_parse` workload uses a generated array of 20,000 objects. The [homepage coverage table](../../homepage/README.md#scope) explains how that differs from streaming JSON with simdjson. Vela led both rivals on `map_u64_lookup`, `vec_index_write`, `particles`, `utf8_validate_16mb`, `sha256_16mb`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.3326 | 2.1284 | 2.6713 | behind | lead |
| `bytes_eq` | 0.7148 | 0.6703 | 0.8771 | behind | lead |
| `str_split_lines` | 2.4812 | 2.6652 | 1.6733 | lead | behind |
| `u64_to_str` | 103.0140 | 81.4686 | 79.2131 | behind | behind |
| `str_to_u64` | 7.5108 | 5.1097 | 2.6227 | behind | behind |
| `hex_encode` | 3.0161 | 0.2327 | 0.2643 | behind | behind |
| `hex_decode` | 1.6582 | 0.7368 | 0.7820 | behind | behind |
| `json_parse` | 22.0007 | 37.2353 | 7.9769 | lead | behind |
| `blake3_16mb` | 7.1558 | 6.8610 | 9.0434 | behind | lead |
| `arena_alloc_20k` | 2.9178 | 0.5794 | 0.4811 | behind | behind |
| `interner_100k` | 12.9775 | 23.6422 | 3.5156 | lead | behind |
| `bitset_and` | 4.2738 | 0.1159 | 0.0997 | behind | behind |
| `map_u64_lookup` | 0.8185 | 4.4109 | 1.2924 | lead | lead |
| `map_str_insert` | 34.1888 | 31.1270 | 8.2764 | behind | behind |
| `diff_10k` | 21.7144 | 11.3494 | 8.2385 | behind | behind |
| `str_push` | 12.6446 | 0.9542 | 0.9764 | behind | behind |
| `map_count_words` | 54.2970 | 25.7957 | 29.7092 | behind | behind |
| `vec_sort_str` | 12.6396 | 5.1849 | 2.9188 | behind | behind |
| `str_join` | 132.6628 | 33.8732 | 36.8443 | behind | behind |
| `vec_sort_u64` | 20.2242 | 5.7284 | 2.2870 | behind | behind |
| `bytes_push` | 4.2011 | 4.2008 | 3.1413 | behind | behind |
| `map_insert_u64` | 79.5973 | 206.7599 | 61.5012 | lead | behind |
| `vec_index_write` | 0.0126 | 2.4653 | 2.0664 | lead | lead |
| `vec_push_pop` | 26.4067 | 23.0383 | 5.2221 | behind | behind |
| `vec_push` | 32.5189 | 16.7113 | 3.4132 | behind | behind |
| `heapsort` | 1014.2913 | 759.4214 | 371.8707 | behind | behind |
| `nbody` | 673.3998 | 179.9680 | 157.9886 | behind | behind |
| `particles` | 125.2173 | 764.5043 | 163.7777 | lead | lead |
| `hashmap` | 91.1661 | 38.0038 | 38.5262 | behind | behind |
| `ast_enum_fold` | 18.6221 | 6.5659 | 7.6145 | behind | behind |
| `closure_hof_chain` | 5.5001 | 1.7028 | 1.7170 | behind | behind |
| `fails_propagate` | 23.6947 | 8.8456 | 8.0559 | behind | behind |
| `service_dispatch` | 24.1057 | 15.6613 | 14.7525 | behind | behind |
| `alloc_churn_mixed` | 184.6763 | 40.6145 | 48.6439 | behind | behind |
| `nested_map_vec_mut` | 68.4326 | 27.6982 | 19.6250 | behind | behind |
| `bytes_find_any` | 23.5256 | 23.7217 | 16.6740 | lead | behind |
| `utf8_validate_16mb` | 1.1857 | 2.0683 | 1.3208 | lead | lead |
| `f64_parse_and_fmt` | 14.9157 | 13.4597 | 11.6532 | behind | behind |
| `wire_varint_codec` | 108.2729 | 20.9933 | 18.8411 | behind | behind |
| `zstd_decompress` | 16.4341 | 8.4121 | 7.1133 | behind | behind |
| `sha256_16mb` | 13.7549 | 14.4505 | 14.2425 | lead | lead |

## Verification

From the repository root, replay the raw samples with the [native report checker](../../replay_native.py).

```sh
for report in bench/results/v0.9-linux-ten-rounds/*.json
do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```
