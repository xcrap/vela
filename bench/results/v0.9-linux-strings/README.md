# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `f77b4de`](https://github.com/xcrap/vela/commit/f77b4de54eace6578871fc3ae66c4b794c2b3d54), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **11 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **7 of 41 workloads**.

The previous run recorded 8 strict wins and 6 elapsed leads against both rivals. The strict gate requires every workload to beat both languages. These are measurements on shared hardware, so use the paired runs below to compare Vela versions.

## What changed

- [Byte counting](https://github.com/xcrap/vela/commit/96fb5debd3c2e73d7899db9981f992fa3cf02225) uses SSE2 to compare 16 bytes at once for equality or inequality with a constant. It reduces the byte counters after at most 255 groups. The optimized loop leaves at least one ordinary iteration to write the final byte, index and comparison flags.
- [Streaming JSON](https://github.com/xcrap/vela/commit/d14aaddc5925c43e44fdbd8e3d7cc82282292432) hashes each checked block before moving to the next. The walker reuses a single four-byte buffer across Unicode escapes and handles simple escapes directly. It still visits every field and hashes decoded bytes in order.
- [Mixed allocation](https://github.com/xcrap/vela/commit/06bf0ee6c3712b66e5f973a546e3ea133315e9ff) clears reused memory in groups of up to 64 bytes and handles a single index entry directly. The collector can walk unmarked blocks in registers. For a batch of at least eight word products, the first two groups of stores can overlap within the checked extent. The overlapping words receive identical values.
- [String operations](https://github.com/xcrap/vela/commit/f77b4de54eace6578871fc3ae66c4b794c2b3d54) count transitions from separators to other bytes across SSE2 blocks. Append and join check lengths before copying. Line counting groups up to 128 bytes before adding the partial counts. The same application and native workload sources run on both Vela builds.

## Matched Vela builds

We compared the [previously published version](../v0.9-linux-collect/README.md) with the new builds on identical inputs. The change is the percentage difference between the two elapsed medians. Negative values mean less time. The last column counts individual pairs where the new build took less time.

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 24.869 | 21.500 | -13.5% | 4/8 |
| Long decimals | 197.152 | 209.077 | +6.0% | 4/8 |
| JSON filter | 91.235 | 85.044 | -6.8% | 5/8 |
| GSoC 2018 | 9.032 | 8.884 | -1.6% | 9/12 |
| Canada JSON | 12.049 | 12.505 | +3.8% | 6/12 |
| CITM catalog | 3.806 | 3.425 | -10.0% | 9/12 |
| Source search | 187.323 | 168.526 | -10.0% | 10/20 |
| Folder count | 128.875 | 145.164 | +12.6% | 7/20 |
| Mixed allocations | 139.157 | 141.170 | +1.4% | 7/12 |
| 20,000 arena records | 2.036 | 2.239 | +10.0% | 6/12 |
| Nested collections | 49.361 | 56.662 | +14.8% | 5/12 |
| JSON events | 15.059 | 14.646 | -2.7% | 8/12 |
| N-body | 283.508 | 276.605 | -2.4% | 6/12 |
| Append text | 13.448 | 6.723 | -50.0% | 12/12 |
| Join strings | 111.413 | 93.887 | -15.7% | 9/12 |
| Split lines | 1.843 | 1.587 | -13.9% | 7/12 |

- The [decimal and filter trials](paired.json) alternate the old and new builds for eight pairs. Both versions convert the same coordinates and long decimals to binary64 and select the same IDs from the JSON input. The decimal reader is unchanged.
- The [stream trials](streams/paired.json) alternate the two builds for twelve pairs. Each time is per complete traversal. We divide each process time by 20 for GSoC and Canada and 30 for CITM.
- The [search trials](search/wall.json) include both builds in a rotation with three other commands. The source and folder algorithms did not change. Their variation helps put small differences on this machine in context.
- The [runtime trials](runtime/README.md) alternate two builds of the full suite for twelve pairs. These last eight rows measure the work inside the process. Each observation is the median of five passes.

The first eight rows include starting the process and reading the input. The comparisons against other languages use separate samples for decimal parsing, the JSON filter, the three streams and the eight native workloads.

### Reading the results

Appending text took 50.0% less time in the first run and 35.3% less in the [second run](runtime/README.md#repeat-on-one-logical-cpu). The new build won all 24 pairs. Joins took 15.7% and 29.1% less time. Splitting lines took 13.9% and 8.7% less. Only line splitting led both rivals in the three-language run.

In a [separate Textstat comparison](runtime/README.md#textstat-process-cpu-time), process CPU time fell from 64.149 ms to 15.396 ms. The new build won all 40 pairs. In the application suite Textstat still lost to Rust, and its result against Blood was inconclusive.

On GSoC, the new reader took less time in 9 of 12 pairs in each run. Its median dropped 1.6% in the first run and 13.3% in the [stream repeat](streams/README.md#follow-up-on-the-json-streams). In the four-way comparison Vela took 8.070 ms per traversal, behind Blood at 6.684 ms and ahead of simdjson at 8.988 ms and Rust at 10.169 ms. The changes on Canada and CITM reversed direction between runs.

Mixed allocation took 1.4% longer in the first run and 4.5% less time in the repeat. Arena allocation took 10.0% and 2.7% longer, with each build winning six pairs per run. Both workloads remain slower than Rust and Blood.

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
| [Kernels](kernels.json) | 7 / 5 / 1 | 7 / 5 / 1 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 4 / 1 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 12 / 0 / 29 | 7 / 0 / 34 | 7/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `remainder`, `strings`, `structs`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`, `fanout`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9326 | 3.3864 | 3.3434 | win | win |
| `lcg` | 0.3294 | 0.8915 | 0.8824 | win | win |
| `remainder` | 6.9719 | 8.2697 | 8.5088 | win | win |
| `hailstone` | 3.1895 | 2.7841 | 2.8064 | inconclusive | inconclusive |
| `strings` | 1.0688 | 4.5707 | 3.2551 | win | win |
| `structs` | 5.2853 | 6.7878 | 6.5668 | win | win |
| `heap` | 4.2854 | 4.2009 | 4.1604 | inconclusive | inconclusive |
| `modules` | 0.0903 | 0.7663 | 0.8695 | win | win |
| `signed` | 3.6585 | 3.2594 | 3.1100 | inconclusive | inconclusive |
| `smooth` | 3.9623 | 4.1507 | 4.1407 | inconclusive | inconclusive |
| `window` | 3.7002 | 3.6267 | 3.7551 | inconclusive | inconclusive |
| `counts` | 3.3895 | 4.4842 | 5.2571 | win | win |
| `packets` | 10.9315 | 2.0263 | 2.0413 | loss | loss |
| `vec_sum_i64` | 3.4788 | 3.4202 | 3.1447 | inconclusive | inconclusive |
| `u64_to_str` | 102.0438 | 161.6507 | 75.6568 | win | loss |
| `vec_index_write` | 0.0340 | 1.8426 | 4.0203 | win | win |
| `textstat` | 13.4953 | 10.6989 | 14.0999 | loss | inconclusive |
| `ledger` | 8.8718 | 7.8349 | 7.8992 | inconclusive | inconclusive |
| `manifest` | 5.5964 | 5.3528 | 6.3587 | inconclusive | inconclusive |
| `balance` | 37.2012 | 38.1301 | 35.9411 | inconclusive | inconclusive |
| `tokens` | 1.0917 | 2.2084 | 2.5795 | win | win |
| `expenses` | 29.0151 | 26.9814 | 28.0123 | inconclusive | inconclusive |
| `tokens-large` | 25.1380 | 21.4595 | 19.6970 | inconclusive | loss |
| `tcp` | 1.6910 | 4.7755 | 4.8045 | win | win |
| `fanout` | 12.6185 | 22.0020 | 20.5940 | win | win |
| `http` | 39.8930 | 26.8410 | 26.7145 | loss | loss |
| `http-patch` | 34.9225 | 34.6980 | 37.4330 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `vec_sum_i64`, `str_split_lines`, `blake3_16mb`, `map_u64_lookup`, `vec_index_write`, `particles`, `sha256_16mb`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.3205 | 2.9536 | 3.0746 | lead | lead |
| `bytes_eq` | 1.6601 | 1.0230 | 1.1399 | behind | behind |
| `str_split_lines` | 1.5970 | 1.9162 | 1.7190 | lead | lead |
| `u64_to_str` | 89.4082 | 78.1736 | 70.1548 | behind | behind |
| `str_to_u64` | 4.9061 | 4.7747 | 2.3010 | behind | behind |
| `hex_encode` | 4.3581 | 0.5196 | 0.3162 | behind | behind |
| `hex_decode` | 1.2601 | 0.5417 | 0.3204 | behind | behind |
| `json_parse` | 13.3476 | 40.5439 | 8.9171 | lead | behind |
| `blake3_16mb` | 5.8543 | 6.7519 | 8.7070 | lead | lead |
| `arena_alloc_20k` | 1.7041 | 0.6979 | 0.5840 | behind | behind |
| `interner_100k` | 43.2087 | 17.8934 | 2.6873 | behind | behind |
| `bitset_and` | 4.3172 | 0.1057 | 0.0925 | behind | behind |
| `map_u64_lookup` | 1.0263 | 6.6064 | 1.5600 | lead | lead |
| `map_str_insert` | 67.7891 | 28.9392 | 6.9304 | behind | behind |
| `diff_10k` | 18.0992 | 8.2674 | 8.0680 | behind | behind |
| `str_push` | 10.6560 | 0.9674 | 1.5427 | behind | behind |
| `map_count_words` | 47.2056 | 20.2591 | 18.4764 | behind | behind |
| `vec_sort_str` | 18.7845 | 5.5521 | 4.7888 | behind | behind |
| `str_join` | 92.3340 | 30.1512 | 29.7611 | behind | behind |
| `vec_sort_u64` | 12.5779 | 4.5649 | 2.1836 | behind | behind |
| `bytes_push` | 3.6119 | 4.9579 | 2.5156 | lead | behind |
| `map_insert_u64` | 67.5573 | 163.0433 | 50.2456 | lead | behind |
| `vec_index_write` | 0.0137 | 1.8321 | 1.7751 | lead | lead |
| `vec_push_pop` | 27.2829 | 24.9851 | 7.6377 | behind | behind |
| `vec_push` | 16.7715 | 21.7478 | 6.3443 | lead | behind |
| `heapsort` | 885.5122 | 584.9580 | 300.6214 | behind | behind |
| `nbody` | 252.0299 | 162.9665 | 134.2963 | behind | behind |
| `particles` | 119.1183 | 705.8172 | 168.4094 | lead | lead |
| `hashmap` | 94.9146 | 47.7509 | 44.6604 | behind | behind |
| `ast_enum_fold` | 21.1369 | 7.8482 | 9.7470 | behind | behind |
| `closure_hof_chain` | 5.7316 | 1.3346 | 1.5178 | behind | behind |
| `fails_propagate` | 24.8550 | 8.2677 | 6.5726 | behind | behind |
| `service_dispatch` | 26.6917 | 11.9685 | 11.2514 | behind | behind |
| `alloc_churn_mixed` | 166.1674 | 36.2343 | 48.4335 | behind | behind |
| `nested_map_vec_mut` | 42.3924 | 20.3491 | 16.5518 | behind | behind |
| `bytes_find_any` | 22.5551 | 24.0668 | 18.4342 | lead | behind |
| `utf8_validate_16mb` | 1.4721 | 1.2275 | 1.1582 | behind | behind |
| `f64_parse_and_fmt` | 14.6363 | 11.1413 | 9.9889 | behind | behind |
| `wire_varint_codec` | 111.3411 | 23.8319 | 19.0415 | behind | behind |
| `zstd_decompress` | 14.1601 | 11.0063 | 7.8033 | behind | behind |
| `sha256_16mb` | 15.7984 | 17.5856 | 15.9466 | lead | lead |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `c085ebd`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive c085ebd | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
d=bench/results/v0.9-linux-strings
python3 -B "$d/runtime/compare.py"
python3 -B "$d/runtime/compare.py" --replay "$d/runtime/pinned.json"
python3 -B "$d/streams/clocks.py"
python3 -B "$d/runtime/textstat.py"
for file in bench/results/v0.9-linux-strings/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
