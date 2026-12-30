# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `0c3a7cf`](https://github.com/xcrap/vela/commit/0c3a7cf89b8ca84ef35ba3534d1d584842dfd364), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **10 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **4 of 41 workloads**.

The previous run recorded 9 strict wins and 4 elapsed leads against both rivals. TCP fanout moved from inconclusive against Rust to a win. The strict gate still requires every workload to beat both languages. These are measurements on shared hardware, so use the paired runs below to compare Vela versions.

## What changed

- [JSON scanning](https://github.com/xcrap/vela/commit/4ef2abb6ad085b26d17f16501fbe34dd901eb0e2) uses SSE2 on x86-64 Linux for 16-byte spans of strings, digits and whitespace. The [stream reader](https://github.com/xcrap/vela/commit/b88f68fd9ba80453e2ae2cd6b8cb36b327fc237c) reuses the bounded scans. The [filter](https://github.com/xcrap/vela/commit/40d9444154c45878f8efcd269d2f02172772cf8e) packs short prefixes on repeated rows.
- [Decimal conversion](https://github.com/xcrap/vela/commit/bd3073807f3e68f0f1ff3121f5c9f39d5b220a4d) checks groups of digits from the original bytes and uses the exact midpoint when rounding is close. All 611,126 corpus values matched Python bit for bit.
- [Managed allocation](https://github.com/xcrap/vela/commit/068bd3e16ebe2e2b69cff7ad8e15f6ad8add08b6) shares the x86-64 arena’s reuse and clearing routines between arrays and byte buffers. The allocation workloads also exercise other operations, including vector mutation and hashing.

## Matched Vela builds

We compared the [previously published version](../v0.9-linux-decimal/README.md) with the new builds on identical inputs. The change is the percentage difference between the two elapsed medians. Negative values mean less time. The last column counts individual pairs where the new build took less time.

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 35.816 | 26.461 | -26.1% | 8/8 |
| Long decimals | 468.304 | 294.696 | -37.1% | 7/8 |
| JSON filter | 92.188 | 73.611 | -20.2% | 8/8 |
| GSoC 2018 | 13.879 | 12.231 | -11.9% | 9/12 |
| Canada JSON | 30.632 | 19.355 | -36.8% | 12/12 |
| CITM catalog | 8.672 | 4.675 | -46.1% | 12/12 |
| Source search | 212.492 | 213.790 | +0.6% | 10/20 |
| Folder count | 144.299 | 133.661 | -7.4% | 13/20 |
| Mixed allocations | 180.672 | 174.480 | -3.4% | 6/12 |
| 20,000 arena records | 2.666 | 2.101 | -21.2% | 7/12 |
| Nested collections | 47.811 | 46.914 | -1.9% | 7/12 |
| JSON events | 23.958 | 19.986 | -16.6% | 10/12 |

- The [decimal and filter trials](paired.json) alternate the old and new builds for eight pairs. Vela now reads digits from the original byte buffer and packs short prefixes for repeated JSON records.
- The [stream trials](streams/paired.json) alternate the two builds for twelve pairs. Each time is per complete traversal. We divide each process time by 20 for GSoC and Canada and 30 for CITM.
- The [search trials](search/wall.json) include both builds in a rotation with three other commands. The source and folder algorithms did not change. Their variation helps put small differences on this machine in context.
- The [allocation trials](allocation/README.md) alternate two builds of the same suite for twelve pairs. These last four rows measure the work inside the process. Each observation is the median of five passes.

The other eight rows include starting the process and reading the input. The comparisons against other languages use separate samples for decimal parsing, the JSON filter and the three streams.

The clearest improvements were the Canada and CITM streams, which took less time in every pair. In the separate four-way runs, Blood still had the lowest median on all three streams and both decimal files. Vela beat Rust on GSoC. For the [JSON filter](search/README.md), Vela took 81.35 ms against 54.37 ms in Rust and 61.65 ms in Blood.

Allocation results were less consistent. The arena median fell by 21.2%, with seven faster pairs out of twelve. Mixed allocations split evenly. In the three-language run, mixed allocations still took 253.89 ms in Vela, 51.02 ms in Blood and 46.29 ms in Rust. See the [interactive before-and-after charts](https://xcrap.github.io/vela/benchmarks/#builds) for all twelve comparisons.

## Comparisons by category

The [interactive dashboard](https://xcrap.github.io/vela/benchmarks/) covers all 21 rows across seven categories. The filter and column sum each share their language measurements across two specialist comparisons. The reports include the sampling order, exact inputs and checks.

- [Decimal parsing, compression and images](media/README.md) includes a bit-for-bit audit of every Vela decimal. Vela and Rust use shared native libraries for the codecs.
- [Streaming JSON](streams/README.md) compares Vela with Blood Pull, serde_json and simdjson On Demand on three full inputs.
- [Search and tools](search/README.md) covers a 50 MB pattern scan, two directory searches, a JSON filter and a TSV sum.
- [WebAssembly](size/README.md) compares whole modules, including the Rust provider used by Vela, after six workload checks with two settings per build.

## Native results

CPU counts show wins / inconclusive / losses. The elapsed row shows lower / equal / higher medians. The last column counts workloads that beat both rivals.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 6 / 1 | 6 / 6 / 1 | 6/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 2 / 3 | 1 / 2 / 3 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 8 / 0 / 33 | 6 / 0 / 35 | 4/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `structs`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`, `fanout`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9825 | 3.7030 | 3.2381 | win | win |
| `lcg` | 0.3427 | 0.8910 | 0.8928 | win | win |
| `remainder` | 7.1891 | 8.4661 | 8.2855 | inconclusive | inconclusive |
| `hailstone` | 3.2428 | 3.1015 | 3.4071 | inconclusive | inconclusive |
| `strings` | 1.0932 | 5.1993 | 3.3840 | win | win |
| `structs` | 5.0516 | 7.3865 | 7.3667 | win | win |
| `heap` | 4.8043 | 3.7068 | 4.1699 | inconclusive | inconclusive |
| `modules` | 0.0989 | 0.7538 | 0.7771 | win | win |
| `signed` | 3.1192 | 3.0174 | 3.0682 | inconclusive | inconclusive |
| `smooth` | 4.2322 | 4.2169 | 4.1162 | inconclusive | inconclusive |
| `window` | 3.8996 | 3.6436 | 3.6068 | inconclusive | inconclusive |
| `counts` | 2.8109 | 4.2792 | 5.6109 | win | win |
| `packets` | 4.8739 | 2.1708 | 2.4213 | loss | loss |
| `vec_sum_i64` | 2.7749 | 3.0166 | 3.2148 | inconclusive | inconclusive |
| `u64_to_str` | 100.5075 | 153.8296 | 69.4513 | win | loss |
| `vec_index_write` | 0.0573 | 1.8949 | 3.6563 | win | win |
| `textstat` | 56.3330 | 10.0375 | 13.1401 | loss | loss |
| `ledger` | 6.1188 | 5.4575 | 5.2743 | loss | loss |
| `manifest` | 18.8214 | 5.9974 | 7.2029 | loss | loss |
| `balance` | 31.8282 | 39.4677 | 36.9339 | inconclusive | inconclusive |
| `tokens` | 1.5253 | 3.5306 | 3.0181 | win | win |
| `expenses` | 29.4827 | 25.9344 | 25.3958 | inconclusive | inconclusive |
| `tokens-large` | 26.7990 | 20.6310 | 17.4415 | loss | loss |
| `tcp` | 1.8485 | 3.9215 | 3.4505 | win | win |
| `fanout` | 16.6570 | 24.9365 | 28.4790 | win | win |
| `http` | 58.1515 | 35.6785 | 43.4485 | loss | inconclusive |
| `http-patch` | 47.9570 | 43.4960 | 42.0290 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `vec_sum_i64`, `map_u64_lookup`, `vec_index_write`, `particles`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.4650 | 3.4182 | 3.0972 | lead | lead |
| `bytes_eq` | 1.4339 | 1.4144 | 1.2373 | behind | behind |
| `str_split_lines` | 2.4173 | 1.5678 | 2.7554 | behind | lead |
| `u64_to_str` | 96.0176 | 80.7344 | 72.0980 | behind | behind |
| `str_to_u64` | 5.8886 | 4.5024 | 2.1357 | behind | behind |
| `hex_encode` | 3.2751 | 0.5009 | 0.1785 | behind | behind |
| `hex_decode` | 2.5459 | 0.8893 | 0.3908 | behind | behind |
| `json_parse` | 23.4933 | 51.5274 | 7.4788 | lead | behind |
| `blake3_16mb` | 6.3666 | 6.2557 | 7.9657 | behind | lead |
| `arena_alloc_20k` | 2.1657 | 0.5793 | 0.5571 | behind | behind |
| `interner_100k` | 31.0861 | 42.3339 | 4.1579 | lead | behind |
| `bitset_and` | 3.2650 | 0.1010 | 0.1087 | behind | behind |
| `map_u64_lookup` | 0.6973 | 4.3548 | 1.2601 | lead | lead |
| `map_str_insert` | 38.7188 | 29.2333 | 9.0540 | behind | behind |
| `diff_10k` | 27.5843 | 9.6985 | 7.8946 | behind | behind |
| `str_push` | 15.3233 | 0.8374 | 1.2088 | behind | behind |
| `map_count_words` | 51.7311 | 22.8562 | 23.8425 | behind | behind |
| `vec_sort_str` | 22.0799 | 6.6826 | 4.9185 | behind | behind |
| `str_join` | 139.9193 | 27.2438 | 26.5525 | behind | behind |
| `vec_sort_u64` | 16.9298 | 6.5418 | 3.0117 | behind | behind |
| `bytes_push` | 12.7266 | 7.9741 | 4.3069 | behind | behind |
| `map_insert_u64` | 92.8561 | 226.2705 | 65.9397 | lead | behind |
| `vec_index_write` | 0.0140 | 1.9744 | 1.8929 | lead | lead |
| `vec_push_pop` | 29.0216 | 22.6604 | 5.5735 | behind | behind |
| `vec_push` | 31.3440 | 19.8783 | 5.4707 | behind | behind |
| `heapsort` | 761.2436 | 633.2398 | 308.7303 | behind | behind |
| `nbody` | 696.6095 | 184.8339 | 139.8561 | behind | behind |
| `particles` | 136.9177 | 705.5580 | 150.3475 | lead | lead |
| `hashmap` | 89.6694 | 43.1000 | 40.1738 | behind | behind |
| `ast_enum_fold` | 19.7415 | 8.1545 | 11.6964 | behind | behind |
| `closure_hof_chain` | 4.9697 | 1.8884 | 1.4948 | behind | behind |
| `fails_propagate` | 22.9811 | 6.4868 | 7.6703 | behind | behind |
| `service_dispatch` | 30.3688 | 14.6735 | 10.3823 | behind | behind |
| `alloc_churn_mixed` | 253.8938 | 46.2873 | 51.0195 | behind | behind |
| `nested_map_vec_mut` | 73.3371 | 22.5542 | 19.1104 | behind | behind |
| `bytes_find_any` | 29.7250 | 23.7961 | 26.8523 | behind | behind |
| `utf8_validate_16mb` | 1.9406 | 1.7625 | 1.4915 | behind | behind |
| `f64_parse_and_fmt` | 13.2961 | 13.4269 | 11.1547 | lead | behind |
| `wire_varint_codec` | 118.2279 | 22.5692 | 18.7302 | behind | behind |
| `zstd_decompress` | 38.0123 | 18.5283 | 14.2697 | behind | behind |
| `sha256_16mb` | 15.9119 | 14.3867 | 14.8011 | behind | behind |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `c65a370`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive c65a370 | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
python3 -B bench/results/v0.9-linux-simd/allocation/compare.py
for file in bench/results/v0.9-linux-simd/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
