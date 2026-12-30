# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `2e03dd4`](https://github.com/xcrap/vela/commit/2e03dd48ebf75a394c26dd79f82f022913011683), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **9 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **5 of 41 workloads**.

The previous run recorded 8 strict wins and 7 elapsed leads against both rivals. The strict gate requires every workload to beat both languages. These are measurements on shared hardware, so use the paired runs below to compare Vela versions.

## What changed

- [Mixed allocations](https://github.com/xcrap/vela/commit/5023c6c9c98997a45a11b004e8b5aa3530a1efcd) exercise shorter vector append and checked read paths. On x86-64 the compiler moves growth handling out of the common path. It can forward a checked element into a call and omit a row length that the next exchange overwrites.
- [Arena allocation](https://github.com/xcrap/vela/commit/2e03dd48ebf75a394c26dd79f82f022913011683) can give a dead buffer’s space back to the next request sooner. For repeated requests of 256 KiB to 2 MiB the runtime can try one early collection if the used space is within 64 KiB of the request. A live buffer may incur an extra scan. The x86-64 linker also speeds up indexing, tracing and free-list insertion.
- [N-body](https://github.com/xcrap/vela/commit/8ecfe4dea53d0b6c53a7f8cda78379f65aa5294b) uses a general optimization for small fixed-size pair loops. After a capacity check, the compiler can expand the iterations in order. The larger block saves loop and address calculations. The x86-64 linker updates more partial sums directly in floating-point registers.
- [JSON events and streaming](https://github.com/xcrap/vela/commit/b85714331dfb5b667bb8dfbe951a05bf4637e3e3) use native paths for plain strings, integer boundaries and literal spellings on x86-64. The event reader stores the current container count locally. The stream worker reuses temporary storage while decoding escapes and skips a call when no whitespace is present. Every reader still visits all fields, including duplicate keys.

## Matched Vela builds

We compared the [previously published version](../v0.9-linux-mixed/README.md) with the new builds on identical inputs. The change is the percentage difference between the two elapsed medians. Negative values mean less time. The last column counts individual pairs where the new build took less time.

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 16.874 | 17.934 | +6.3% | 3/8 |
| Long decimals | 143.848 | 175.411 | +21.9% | 1/8 |
| JSON filter | 81.055 | 78.652 | -3.0% | 4/8 |
| GSoC 2018 | 10.124 | 9.179 | -9.3% | 7/12 |
| Canada JSON | 13.783 | 16.798 | +21.9% | 2/12 |
| CITM catalog | 4.812 | 4.846 | +0.7% | 4/12 |
| Source search | 188.387 | 209.622 | +11.3% | 6/20 |
| Folder count | 116.418 | 132.895 | +14.2% | 12/20 |
| Mixed allocations | 156.645 | 154.525 | -1.4% | 8/12 |
| 20,000 arena records | 1.745 | 1.589 | -8.9% | 9/12 |
| Nested collections | 47.247 | 49.591 | +5.0% | 4/12 |
| JSON events | 22.167 | 13.978 | -36.9% | 11/12 |
| N-body | 550.069 | 382.753 | -30.4% | 12/12 |

- The [decimal and filter trials](paired.json) alternate the old and new builds for eight pairs. Both decimal workers use the same conversion algorithm. They measure the effect of this compiler build and machine variation.
- The [stream trials](streams/paired.json) alternate the two builds for twelve pairs. Each time is per complete traversal. We divide each process time by 20 for GSoC and Canada and 30 for CITM.
- The [search trials](search/wall.json) include both builds in a rotation with three other commands. The source and folder algorithms did not change. Their variation helps put small differences on this machine in context.
- The [runtime trials](runtime/README.md) alternate two builds of the full suite for twelve pairs. These last five rows measure the work inside the process. Each observation is the median of five passes.

The other eight rows include starting the process and reading the input. The comparisons against other languages use separate samples for decimal parsing, the JSON filter, the three streams and the five native workloads.

### Reading the results

N-body took 30.4% less time and won all 12 pairs. In a [repeat on one logical CPU](runtime/README.md#repeat-on-one-logical-cpu) it took 26.5% less time and again won every pair. JSON event parsing took 36.9% less time in the first run and 41.5% less in the repeat. In the separate three-language run Vela still trailed Blood on JSON events and trailed both rivals on N-body.

Mixed allocations took 1.4% less time in the first run and 13.2% less in the repeat. The arena median fell by 8.9% and 6.0%, though the second run split the pairs evenly. Nested collections took 5.0% longer in the first run and 17.1% less time in the repeat. Both allocation workloads still trailed both rivals.

The [three JSON streams](streams/README.md#follow-up-on-the-json-streams) exercise a different reader from the event test. All three took longer in the repeat, by 1.9% to 7.0%. The [decimal tests](media/README.md#repeat-on-one-logical-cpu) also slowed down in both runs. Long decimals took 21.9% longer in the first run and 26.2% longer in the repeat. These comparisons measure whole builds and cannot isolate a single change.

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
| [Applications](apps.json) | 1 / 4 / 1 | 1 / 4 / 1 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 11 / 0 / 30 | 6 / 0 / 35 | 5/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `structs`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9992 | 3.4324 | 3.5460 | win | win |
| `lcg` | 0.3804 | 0.9498 | 1.0475 | win | win |
| `remainder` | 7.3424 | 7.7490 | 8.3041 | inconclusive | inconclusive |
| `hailstone` | 3.4291 | 3.0284 | 2.8086 | inconclusive | inconclusive |
| `strings` | 1.0316 | 4.9471 | 3.2024 | win | win |
| `structs` | 5.2208 | 7.3835 | 7.4757 | win | win |
| `heap` | 4.6879 | 4.0525 | 3.7328 | inconclusive | inconclusive |
| `modules` | 0.0861 | 0.7627 | 0.8520 | win | win |
| `signed` | 3.6581 | 3.2916 | 3.5296 | inconclusive | inconclusive |
| `smooth` | 4.2987 | 4.4453 | 4.0962 | inconclusive | inconclusive |
| `window` | 4.0727 | 3.7664 | 3.8074 | inconclusive | inconclusive |
| `counts` | 3.3124 | 5.3026 | 5.8794 | win | win |
| `packets` | 6.1893 | 2.3124 | 2.4129 | loss | loss |
| `vec_sum_i64` | 2.7786 | 3.3506 | 3.2277 | inconclusive | inconclusive |
| `u64_to_str` | 110.3810 | 169.4947 | 75.3642 | win | loss |
| `vec_index_write` | 0.1428 | 1.7638 | 3.7297 | win | win |
| `textstat` | 56.5497 | 10.0745 | 13.6790 | loss | loss |
| `ledger` | 12.8257 | 12.2221 | 11.7031 | inconclusive | inconclusive |
| `manifest` | 4.4075 | 7.0222 | 7.4937 | inconclusive | inconclusive |
| `balance` | 27.4777 | 30.1829 | 36.0442 | inconclusive | inconclusive |
| `tokens` | 1.1110 | 2.5323 | 2.0076 | win | win |
| `expenses` | 31.6595 | 27.2379 | 27.6181 | inconclusive | inconclusive |
| `tokens-large` | 28.7555 | 25.2315 | 19.9315 | inconclusive | loss |
| `tcp` | 1.9805 | 4.9155 | 4.2795 | win | win |
| `fanout` | 15.9765 | 20.6595 | 24.6410 | inconclusive | win |
| `http` | 41.7825 | 28.8785 | 28.5145 | loss | loss |
| `http-patch` | 44.6110 | 38.9645 | 39.0555 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `blake3_16mb`, `map_u64_lookup`, `map_insert_u64`, `vec_index_write`, `particles`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.7896 | 2.6271 | 3.1003 | behind | lead |
| `bytes_eq` | 0.9752 | 0.6839 | 0.8402 | behind | behind |
| `str_split_lines` | 2.0473 | 2.0362 | 2.0356 | behind | behind |
| `u64_to_str` | 89.3178 | 66.0516 | 72.0340 | behind | behind |
| `str_to_u64` | 4.4620 | 4.9225 | 2.0803 | lead | behind |
| `hex_encode` | 3.2924 | 0.5875 | 0.3020 | behind | behind |
| `hex_decode` | 2.6223 | 0.5317 | 0.4053 | behind | behind |
| `json_parse` | 11.7924 | 45.7437 | 9.1115 | lead | behind |
| `blake3_16mb` | 6.4813 | 7.3554 | 12.1935 | lead | lead |
| `arena_alloc_20k` | 1.4775 | 0.5812 | 0.4475 | behind | behind |
| `interner_100k` | 33.7126 | 15.5862 | 3.8660 | behind | behind |
| `bitset_and` | 4.7860 | 0.0930 | 0.0941 | behind | behind |
| `map_u64_lookup` | 0.9817 | 5.9909 | 2.4826 | lead | lead |
| `map_str_insert` | 54.2572 | 34.2629 | 11.4990 | behind | behind |
| `diff_10k` | 16.6197 | 7.9784 | 6.8414 | behind | behind |
| `str_push` | 10.1577 | 0.7356 | 1.0435 | behind | behind |
| `map_count_words` | 46.3633 | 15.6523 | 15.7266 | behind | behind |
| `vec_sort_str` | 20.2322 | 4.3856 | 3.6861 | behind | behind |
| `str_join` | 98.2962 | 23.8140 | 31.5178 | behind | behind |
| `vec_sort_u64` | 14.0545 | 4.1529 | 1.6365 | behind | behind |
| `bytes_push` | 4.2738 | 5.3772 | 3.1820 | lead | behind |
| `map_insert_u64` | 62.6011 | 194.8534 | 74.0420 | lead | lead |
| `vec_index_write` | 0.1734 | 3.1341 | 3.6188 | lead | lead |
| `vec_push_pop` | 22.2166 | 23.0327 | 5.6133 | lead | behind |
| `vec_push` | 19.5284 | 16.9596 | 3.4066 | behind | behind |
| `heapsort` | 882.4199 | 665.0470 | 328.9356 | behind | behind |
| `nbody` | 327.0725 | 159.3154 | 119.6450 | behind | behind |
| `particles` | 124.9044 | 691.1763 | 138.2931 | lead | lead |
| `hashmap` | 89.4422 | 42.1617 | 40.8244 | behind | behind |
| `ast_enum_fold` | 17.7685 | 5.9971 | 9.3612 | behind | behind |
| `closure_hof_chain` | 7.2908 | 1.9008 | 1.8743 | behind | behind |
| `fails_propagate` | 21.0786 | 6.9044 | 7.5853 | behind | behind |
| `service_dispatch` | 23.7104 | 8.0390 | 10.1145 | behind | behind |
| `alloc_churn_mixed` | 151.2003 | 36.6549 | 49.0153 | behind | behind |
| `nested_map_vec_mut` | 46.4924 | 17.8938 | 18.5275 | behind | behind |
| `bytes_find_any` | 24.3263 | 18.9519 | 12.6151 | behind | behind |
| `utf8_validate_16mb` | 1.2531 | 1.5653 | 1.1204 | lead | behind |
| `f64_parse_and_fmt` | 11.1765 | 9.6990 | 6.7037 | behind | behind |
| `wire_varint_codec` | 83.8782 | 16.9682 | 17.6345 | behind | behind |
| `zstd_decompress` | 14.4824 | 8.5742 | 7.8184 | behind | behind |
| `sha256_16mb` | 14.8136 | 15.5366 | 14.4412 | lead | behind |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `d12bfbc`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive d12bfbc | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
d=bench/results/v0.9-linux-vectors
python3 -B "$d/runtime/compare.py"
python3 -B "$d/runtime/compare.py" --replay "$d/runtime/pinned.json"
python3 -B "$d/streams/clocks.py"
for file in bench/results/v0.9-linux-vectors/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
