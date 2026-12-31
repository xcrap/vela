# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `d6c3b3f`](https://github.com/xcrap/vela/commit/d6c3b3fe0a3a689adaee521d9f850b49a61262c4), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **8 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **6 of 41 workloads**.

The previous run recorded 9 strict wins and 5 elapsed leads against both rivals. The strict gate requires every workload to beat both languages. These are measurements on shared hardware, so use the paired runs below to compare Vela versions.

## What changed

- [Vector pushes](https://github.com/xcrap/vela/commit/d6c3b3fe0a3a689adaee521d9f850b49a61262c4) can share a capacity check and a count update when both values come from registers and both pushes use the same local. A possible growth or overlap with the header returns to the ordinary push. Counted product loops on x86-64 can write eight words per branch.
- [Arena collection](https://github.com/xcrap/vela/commit/e2da2115fb9bb6425ab32a506283c8bccb3a0e65) can write four index entries together. When no mapped blocks are live, one unsigned offset check rules out words outside the arena. The runtime forwards a new vector’s capacity from its input register.
- [Floating-point loops](https://github.com/xcrap/vela/commit/8903869a72e78bb820b6cb027f4091e42526fbc8) can read and write a row directly from a local register. The [linker](https://github.com/xcrap/vela/commit/d6c3b3fe0a3a689adaee521d9f850b49a61262c4) can keep a computed divisor in a floating-point register while checking for both signs of zero. The expanded N-body block shrank from 953 to 768 x86 instructions. It still performs all ten square roots and checked divides in the same order.
- [Decimal conversion](https://github.com/xcrap/vela/commit/8e11795f52ef5de568266afff914dd8421ea1dbf) shortens the rounding decision. The file reader can use bounded loads for short prefixes and full groups of digits for the tail.
- [Streaming JSON](https://github.com/xcrap/vela/commit/42631ed574e9835436b8de5138e0948b4f684c10) handles unescaped strings and fixed-point numbers directly in the traversal. On x86-64, a checked load can process four fractional digits. The reader still visits all fields and hashes the decoded bytes, including duplicate keys.

## Matched Vela builds

We compared the [previously published version](../v0.9-linux-vectors/README.md) with the new builds on identical inputs. The change is the percentage difference between the two elapsed medians. Negative values mean less time. The last column counts individual pairs where the new build took less time.

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 20.414 | 19.228 | -5.8% | 4/8 |
| Long decimals | 153.609 | 127.417 | -17.1% | 6/8 |
| JSON filter | 56.431 | 64.823 | +14.9% | 3/8 |
| GSoC 2018 | 11.805 | 12.437 | +5.4% | 4/12 |
| Canada JSON | 16.836 | 12.655 | -24.8% | 10/12 |
| CITM catalog | 5.790 | 4.087 | -29.4% | 12/12 |
| Source search | 145.210 | 148.437 | +2.2% | 9/20 |
| Folder count | 108.517 | 103.573 | -4.6% | 13/20 |
| Mixed allocations | 180.039 | 161.824 | -10.1% | 8/12 |
| 20,000 arena records | 2.919 | 2.523 | -13.6% | 7/12 |
| Nested collections | 59.145 | 46.467 | -21.4% | 9/12 |
| JSON events | 16.402 | 16.106 | -1.8% | 7/12 |
| N-body | 414.864 | 269.336 | -35.1% | 12/12 |

- The [decimal and filter trials](paired.json) alternate the old and new builds for eight pairs. Both versions convert the coordinate and long decimal inputs to binary64 and select the same IDs from the JSON input. These trials include the file reader, compiler and decimal library changes.
- The [stream trials](streams/paired.json) alternate the two builds for twelve pairs. Each time is per complete traversal. We divide each process time by 20 for GSoC and Canada and 30 for CITM.
- The [search trials](search/wall.json) include both builds in a rotation with three other commands. The source and folder algorithms did not change. Their variation helps put small differences on this machine in context.
- The [runtime trials](runtime/README.md) alternate two builds of the full suite for twelve pairs. These last five rows measure the work inside the process. Each observation is the median of five passes.

The other eight rows include starting the process and reading the input. The comparisons against other languages use separate samples for decimal parsing, the JSON filter, the three streams and the five native workloads.

### Reading the results

N-body took less time in all 24 pairs. Its median fell by 35.1% in the first run and 31.2% in the [second run](runtime/README.md#repeat-on-one-logical-cpu) on one logical CPU. In the separate three-language run Vela still took 360 ms, compared with 207 ms for Rust and 158 ms for Blood. Arena allocation took 13.6% and 5.7% less time across the two runs, with smaller majorities of 7 and 8 pairs out of 12.

The Canada and CITM streams took about a quarter less time in both runs. GSoC took 5.4% longer in the first comparison and 11.7% longer in the [stream repeat](streams/README.md#follow-up-on-the-json-streams). Its CPU time also rose by 11.5%. Vela still trailed both Rust and Blood on all three streams.

Mixed allocation and nested collections had lower medians in the first run and higher medians in the second. The [decimal and filter repeat](media/README.md#repeat-on-one-logical-cpu) also reversed the direction for long decimals and the JSON filter. These results leave the effect on those four workloads uncertain.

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
| [Upstream CPU](upstream.json) | 1 / 2 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 4 / 1 | 0 / 4 / 2 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 11 / 0 / 30 | 8 / 0 / 33 | 6/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `structs`, `modules`, `counts`, `vec_index_write`, `tcp`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 1.2015 | 4.3473 | 4.4500 | win | win |
| `lcg` | 0.3480 | 1.1536 | 1.1848 | win | win |
| `remainder` | 8.6000 | 9.2493 | 10.0726 | inconclusive | inconclusive |
| `hailstone` | 3.3235 | 3.9253 | 3.4582 | inconclusive | inconclusive |
| `strings` | 1.2694 | 6.0980 | 3.9669 | win | win |
| `structs` | 6.7104 | 9.8069 | 9.5432 | win | win |
| `heap` | 6.4231 | 4.9598 | 5.6601 | inconclusive | inconclusive |
| `modules` | 0.1313 | 1.0400 | 1.1615 | win | win |
| `signed` | 4.2867 | 4.6171 | 3.6827 | inconclusive | inconclusive |
| `smooth` | 5.5644 | 5.4142 | 5.1471 | inconclusive | inconclusive |
| `window` | 5.3240 | 5.0389 | 5.1867 | inconclusive | inconclusive |
| `counts` | 4.1584 | 6.2498 | 6.3248 | win | win |
| `packets` | 9.2716 | 3.2359 | 2.5845 | loss | loss |
| `vec_sum_i64` | 3.0387 | 3.1538 | 3.0667 | inconclusive | inconclusive |
| `u64_to_str` | 138.2426 | 198.2127 | 97.6349 | inconclusive | loss |
| `vec_index_write` | 0.1018 | 2.2413 | 4.1688 | win | win |
| `textstat` | 56.8057 | 11.0555 | 12.2063 | loss | loss |
| `ledger` | 10.1067 | 8.2702 | 8.4371 | inconclusive | inconclusive |
| `manifest` | 5.2981 | 6.3458 | 6.3784 | inconclusive | inconclusive |
| `balance` | 29.6146 | 33.6556 | 31.4475 | inconclusive | inconclusive |
| `tokens` | 1.2050 | 2.3637 | 1.8371 | win | inconclusive |
| `expenses` | 27.3190 | 24.7875 | 21.9725 | inconclusive | loss |
| `tokens-large` | 23.8030 | 18.8280 | 19.1065 | inconclusive | inconclusive |
| `tcp` | 2.0075 | 5.0085 | 5.4560 | win | win |
| `fanout` | 11.0620 | 13.6760 | 17.9665 | inconclusive | win |
| `http` | 37.1100 | 25.7590 | 25.5465 | loss | loss |
| `http-patch` | 59.9535 | 67.7660 | 56.4335 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `vec_sum_i64`, `map_u64_lookup`, `vec_index_write`, `particles`, `utf8_validate_16mb`, `sha256_16mb`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 1.8953 | 2.0999 | 2.5698 | lead | lead |
| `bytes_eq` | 0.7554 | 0.5806 | 1.0930 | behind | lead |
| `str_split_lines` | 1.4182 | 1.2121 | 1.2627 | behind | behind |
| `u64_to_str` | 129.6612 | 118.5606 | 90.7358 | behind | behind |
| `str_to_u64` | 5.8008 | 8.5750 | 2.8036 | lead | behind |
| `hex_encode` | 4.4963 | 0.6092 | 0.4815 | behind | behind |
| `hex_decode` | 2.2302 | 0.5407 | 0.4981 | behind | behind |
| `json_parse` | 23.3586 | 74.6433 | 16.3813 | lead | behind |
| `blake3_16mb` | 9.3402 | 7.8111 | 14.9207 | behind | lead |
| `arena_alloc_20k` | 2.3486 | 0.8296 | 0.5946 | behind | behind |
| `interner_100k` | 64.3487 | 24.2378 | 5.2890 | behind | behind |
| `bitset_and` | 15.0648 | 0.2771 | 0.2550 | behind | behind |
| `map_u64_lookup` | 1.9832 | 5.0829 | 2.6240 | lead | lead |
| `map_str_insert` | 77.7132 | 49.8953 | 11.9581 | behind | behind |
| `diff_10k` | 35.4374 | 21.2806 | 16.1007 | behind | behind |
| `str_push` | 18.8848 | 1.1251 | 1.0865 | behind | behind |
| `map_count_words` | 75.9971 | 28.4618 | 27.4459 | behind | behind |
| `vec_sort_str` | 19.3559 | 9.5153 | 7.5032 | behind | behind |
| `str_join` | 193.1092 | 37.6430 | 32.0969 | behind | behind |
| `vec_sort_u64` | 29.9121 | 5.4093 | 3.6690 | behind | behind |
| `bytes_push` | 4.4864 | 7.6001 | 3.5759 | lead | behind |
| `map_insert_u64` | 124.2803 | 268.7523 | 84.7507 | lead | behind |
| `vec_index_write` | 0.1174 | 1.9121 | 1.7871 | lead | lead |
| `vec_push_pop` | 30.0376 | 27.1192 | 6.5978 | behind | behind |
| `vec_push` | 21.3089 | 27.8491 | 7.3967 | lead | behind |
| `heapsort` | 1044.3206 | 579.3357 | 401.3936 | behind | behind |
| `nbody` | 359.5390 | 207.0790 | 157.7784 | behind | behind |
| `particles` | 145.2463 | 679.9542 | 190.6790 | lead | lead |
| `hashmap` | 65.6568 | 29.9323 | 33.5913 | behind | behind |
| `ast_enum_fold` | 20.6601 | 8.1230 | 5.7795 | behind | behind |
| `closure_hof_chain` | 6.0458 | 1.5599 | 1.4548 | behind | behind |
| `fails_propagate` | 19.2227 | 7.3323 | 6.0335 | behind | behind |
| `service_dispatch` | 27.3013 | 11.2520 | 12.2698 | behind | behind |
| `alloc_churn_mixed` | 147.1257 | 36.3185 | 54.6220 | behind | behind |
| `nested_map_vec_mut` | 54.9211 | 17.8158 | 13.8399 | behind | behind |
| `bytes_find_any` | 24.0397 | 20.0651 | 15.1345 | behind | behind |
| `utf8_validate_16mb` | 1.1843 | 1.9429 | 1.2310 | lead | lead |
| `f64_parse_and_fmt` | 11.1502 | 9.8234 | 7.5764 | behind | behind |
| `wire_varint_codec` | 133.6432 | 21.7114 | 20.5776 | behind | behind |
| `zstd_decompress` | 19.1237 | 14.2351 | 7.5292 | behind | behind |
| `sha256_16mb` | 14.8573 | 15.4439 | 18.4000 | lead | lead |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `1934510`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive 1934510 | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
d=bench/results/v0.9-linux-collect
python3 -B "$d/runtime/compare.py"
python3 -B "$d/runtime/compare.py" --replay "$d/runtime/pinned.json"
python3 -B "$d/streams/clocks.py"
for file in bench/results/v0.9-linux-collect/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
