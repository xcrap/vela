# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `dadc86d`](https://github.com/xcrap/vela/commit/dadc86d2896a9be53ceafa82b24f49b98641b936), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **10 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **9 of 41 workloads**.

The [previous run](../v0.9-linux-locality/README.md) recorded 10 strict wins and 9 elapsed leads against both rivals. The strict gate requires a repeatable win over both languages on every workload. The shared host changes speed over time. The [paired results](runtime/README.md) compare Vela versions with the same inputs and alternating order.

The [follow-up on 3d3ed28](counter/README.md) fixes the heap regression and repeats all nine native suites. It includes a [second set of mixed packet tests](counter/README.md#mixed-packets). All numbers below refer to the first build.

## Packet reuse

After a mix of string, histogram, rolling window and dictionary work, median packet time per call went from 6.185 ms to 1.104 ms in two-call batches. The newer build took less CPU time in 22 of 24 pairs. Median minor page faults per batch went from 514 to 0. This experiment compares two Vela versions. The strict comparison with Rust and Blood rotates through all 13 kernels. See the [batch results](runtime/README.md#packet-batches) for one, two and seven calls at a time.

The [repeat on one logical CPU](runtime/README.md#all-kernels-on-one-logical-cpu) covered all 13 kernels. Vela beat both rivals on 7 of them. The original measurements determine the overall score.

## Changes in the two runs

The first two columns of measurements show the change in median elapsed time relative to the previous Vela build. The final column counts pairs across both schedules. A lower median can coincide with a split decision on individual pairs.

| Workload | Usual CPU affinity | One logical CPU | Lower after |
| --- | ---: | ---: | ---: |
| `bitset_and` | +23.3% | -1.7% | 12/24 |
| `arena_alloc_20k` | -28.0% | -25.7% | 21/24 |
| `alloc_churn_mixed` | -9.4% | -2.7% | 16/24 |
| `nbody` | +1.3% | -6.9% | 14/24 |
| `json_parse` | +2.2% | -10.2% | 13/24 |
| `str_split_lines` | +32.8% | -8.5% | 14/24 |

The new build took less time on mixed allocation in 16 of 24 pairs. The median number of minor page faults per process went from 2,625.0 to 2,623.0 under normal scheduling and from 2,625.0 to 2,623.0 on one CPU. The [memory report](runtime/README.md#minor-page-faults) includes both schedules for every runtime workload. Counts cover process startup, input generation and all five passes.

In the independent elapsed-time suite, Vela gained a lead over both rivals on `blake3_16mb` and lost its lead on `json_parse`. These results use different samples from the paired runs.

The [longer arena comparison](runtime/README.md#arena-allocation-over-96-pairs) measured 0.7205 ms before and 0.5894 ms after on one CPU. The newer build was quicker in 78 of 96 pairs.

## What changed

- The [array allocator and loop optimizer](https://github.com/xcrap/vela/commit/6660cb9) can reuse storage when a temporary array grows slightly. A completed row loop clears its private cursor so a pointer into padding cannot keep a dead array alive. A regression test runs two 64 KiB arrays in a 70,000-byte arena and checks the result against the scalar loop.
- The [hosted Linux compiler](https://github.com/xcrap/vela/commit/32cb217) can return a sole mapped byte buffer to the allocator as its local owner leaves scope. A matching request gets cleared storage. Other paths retain the collector, which can also check a single medium mapping for references without building an index of all ordinary allocations. The cache is still limited to one mapping of at most 2 MiB.
- The [x86-64 linker](https://github.com/xcrap/vela/commit/dadc86d) skips register writes when the next instructions replace their values before use. Checked division keeps the original operations for either sign of zero. The unrolled n-body calculation went from 709 to 654 instructions with all ten square roots and divisions intact. The body states and energy matched bit for bit through two million steps.

No timed workload, rival, threshold or reference answer changed.

## Matched Vela builds

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 18.301 | 16.001 | -12.6% | 5/8 |
| Long decimals | 174.894 | 168.960 | -3.4% | 5/8 |
| JSON filter | 91.797 | 89.773 | -2.2% | 5/8 |
| GSoC 2018 | 9.441 | 9.202 | -2.5% | 7/12 |
| Canada JSON | 14.001 | 12.540 | -10.4% | 9/12 |
| CITM catalog | 3.117 | 3.141 | +0.8% | 6/12 |
| Source search | 113.508 | 132.407 | +16.6% | 10/20 |
| Folder count | 123.091 | 114.879 | -6.7% | 11/20 |
| Bitset intersection | 0.071 | 0.088 | +23.3% | 6/12 |
| Service dispatch | 10.652 | 10.149 | -4.7% | 6/12 |
| Filter and fold | 2.424 | 2.465 | +1.7% | 5/12 |
| Error propagation | 21.650 | 19.247 | -11.1% | 7/12 |
| Format integers | 78.443 | 68.973 | -12.1% | 10/12 |
| Parse integers | 3.756 | 3.766 | +0.3% | 5/12 |
| Varint codec | 106.186 | 94.974 | -10.6% | 9/12 |
| Mixed allocations | 78.970 | 71.567 | -9.4% | 9/12 |
| 20,000 arena records | 0.612 | 0.441 | -28.0% | 10/12 |
| Nested collections | 47.058 | 46.829 | -0.5% | 9/12 |
| JSON events | 8.837 | 9.029 | +2.2% | 5/12 |
| N-body | 225.667 | 228.612 | +1.3% | 5/12 |
| Append text | 7.057 | 6.789 | -3.8% | 7/12 |
| Join strings | 44.181 | 45.816 | +3.7% | 6/12 |
| Split lines | 1.607 | 2.134 | +32.8% | 5/12 |

The first eight rows include startup and input loading. For the [JSON streams](streams/paired.json), each time is per complete traversal. The [CLI](search/wall.json) rotation includes both Vela builds. The [decimal inputs and JSON filter](paired.json) alternate which build goes first. The [last fifteen rows](runtime/README.md) time work within the process. A negative percentage means less time. The last column counts individual pairs where the new build took less time.

The [runtime report](runtime/README.md) includes the 96-pair packet experiment and a second run of all fifteen workloads on one logical CPU. The [packet batch experiment](runtime/README.md#packet-batches) varies the number of calls and the allocations between them. The three-language results below use their own samples.

The [directory scan repeat](search/README.md#directory-scans-on-one-cpu), [decimal and filter repeat](media/README.md#repeat-on-one-logical-cpu) and [JSON stream repeat](streams/README.md#follow-up-on-the-json-streams) ran on one logical CPU.

## Other comparisons

- [Decimal parsing, compression and images](media/README.md) includes a bit-for-bit audit of every Vela decimal. Vela and Rust use shared native libraries for the codecs.
- [Streaming JSON](streams/README.md) compares Vela with Blood Pull, serde_json and simdjson On Demand on three full inputs.
- [Search and tools](search/README.md) covers a 50 MB pattern scan, two directory searches, a JSON filter and a TSV sum.
- [WebAssembly](size/README.md) compares whole modules, including the Rust provider used by Vela, after six workload checks with two settings per build.

## Native results

CPU counts show wins / inconclusive / losses. The elapsed row shows lower / equal / higher medians. The last column counts workloads that beat both rivals.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 7 / 0 | 6 / 7 / 0 | 6/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 4 / 1 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 16 / 0 / 25 | 10 / 0 / 31 | 9/41 |

## Strict CPU results

Vela beat both rivals on 10 workloads. Another 16 had at least one inconclusive result and no confirmed loss. Rust beat Vela on textstat. TCP fanout gained a win over both rivals. The earlier heap win became inconclusive.

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `structs`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`, `fanout`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9103 | 3.3153 | 3.4823 | win | win |
| `lcg` | 0.2946 | 0.7895 | 0.8302 | win | win |
| `remainder` | 5.9348 | 7.6326 | 7.1466 | inconclusive | inconclusive |
| `hailstone` | 2.6556 | 2.4798 | 2.5010 | inconclusive | inconclusive |
| `strings` | 0.9992 | 4.2205 | 2.7390 | win | win |
| `structs` | 4.8845 | 6.4102 | 6.5894 | win | win |
| `heap` | 4.5026 | 3.5512 | 4.1702 | inconclusive | inconclusive |
| `modules` | 0.0856 | 0.6818 | 0.7310 | win | win |
| `signed` | 3.1137 | 2.9827 | 2.6659 | inconclusive | inconclusive |
| `smooth` | 3.8842 | 3.6181 | 4.0916 | inconclusive | inconclusive |
| `window` | 3.3893 | 3.3884 | 3.6893 | inconclusive | inconclusive |
| `counts` | 3.0611 | 4.1144 | 4.9379 | win | win |
| `packets` | 1.0447 | 2.0110 | 1.9267 | inconclusive | inconclusive |
| `vec_sum_i64` | 2.9676 | 3.2568 | 3.1426 | inconclusive | inconclusive |
| `u64_to_str` | 70.5770 | 152.0872 | 64.7017 | win | inconclusive |
| `vec_index_write` | 0.0371 | 1.8991 | 3.6573 | win | win |
| `textstat` | 12.5754 | 10.6647 | 13.4091 | loss | inconclusive |
| `ledger` | 9.8788 | 8.4442 | 7.9137 | inconclusive | inconclusive |
| `manifest` | 5.1524 | 6.5707 | 5.5246 | inconclusive | inconclusive |
| `balance` | 30.5939 | 34.1915 | 34.0251 | inconclusive | inconclusive |
| `tokens` | 1.2576 | 3.1426 | 2.7303 | win | win |
| `expenses` | 30.8713 | 31.4431 | 31.4972 | inconclusive | inconclusive |
| `tokens-large` | 19.2555 | 20.8345 | 17.0540 | inconclusive | inconclusive |
| `tcp` | 1.4740 | 3.3680 | 3.0190 | win | win |
| `fanout` | 12.8135 | 22.7785 | 27.3160 | win | win |
| `http` | 22.8355 | 24.8950 | 24.3970 | inconclusive | inconclusive |
| `http-patch` | 34.6570 | 35.0835 | 35.2310 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `vec_sum_i64`, `str_split_lines`, `u64_to_str`, `blake3_16mb`, `bitset_and`, `map_u64_lookup`, `vec_index_write`, `particles`, `utf8_validate_16mb`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 1.7009 | 2.3824 | 3.3948 | lead | lead |
| `bytes_eq` | 0.8575 | 0.6421 | 0.7919 | behind | behind |
| `str_split_lines` | 1.1190 | 2.0371 | 1.6498 | lead | lead |
| `u64_to_str` | 80.5616 | 90.9472 | 82.4438 | lead | lead |
| `str_to_u64` | 9.0099 | 11.1687 | 5.1176 | lead | behind |
| `hex_encode` | 5.0806 | 1.7260 | 0.2146 | behind | behind |
| `hex_decode` | 3.2505 | 0.9903 | 0.5853 | behind | behind |
| `json_parse` | 13.3439 | 64.2527 | 13.1819 | lead | behind |
| `blake3_16mb` | 7.3494 | 8.0830 | 10.8368 | lead | lead |
| `arena_alloc_20k` | 0.6675 | 0.6973 | 0.6095 | lead | behind |
| `interner_100k` | 35.5390 | 24.0933 | 4.6797 | behind | behind |
| `bitset_and` | 0.0628 | 0.1332 | 0.1034 | lead | lead |
| `map_u64_lookup` | 0.7591 | 4.6514 | 1.6989 | lead | lead |
| `map_str_insert` | 30.5178 | 23.5017 | 6.8303 | behind | behind |
| `diff_10k` | 16.5981 | 10.8011 | 8.6095 | behind | behind |
| `str_push` | 7.9113 | 0.9444 | 0.9402 | behind | behind |
| `map_count_words` | 47.2216 | 19.0895 | 16.9281 | behind | behind |
| `vec_sort_str` | 12.3554 | 5.9055 | 3.9706 | behind | behind |
| `str_join` | 32.5140 | 21.5934 | 22.6744 | behind | behind |
| `vec_sort_u64` | 10.1660 | 4.1864 | 1.8850 | behind | behind |
| `bytes_push` | 4.5685 | 4.6717 | 2.9243 | lead | behind |
| `map_insert_u64` | 71.9094 | 172.5864 | 55.8996 | lead | behind |
| `vec_index_write` | 0.0142 | 1.5285 | 1.5089 | lead | lead |
| `vec_push_pop` | 21.5597 | 20.9602 | 6.0828 | behind | behind |
| `vec_push` | 15.9120 | 18.6046 | 4.0509 | lead | behind |
| `heapsort` | 709.1825 | 602.9285 | 293.0830 | behind | behind |
| `nbody` | 237.9029 | 171.5883 | 126.3641 | behind | behind |
| `particles` | 128.1242 | 695.9982 | 157.8165 | lead | lead |
| `hashmap` | 84.0668 | 44.2200 | 48.0628 | behind | behind |
| `ast_enum_fold` | 22.5948 | 7.2316 | 13.4254 | behind | behind |
| `closure_hof_chain` | 3.1129 | 2.1648 | 2.1375 | behind | behind |
| `fails_propagate` | 25.3215 | 7.0941 | 8.6644 | behind | behind |
| `service_dispatch` | 13.3358 | 12.1509 | 13.7685 | behind | lead |
| `alloc_churn_mixed` | 86.1788 | 38.9307 | 50.2796 | behind | behind |
| `nested_map_vec_mut` | 52.9392 | 23.1670 | 15.8517 | behind | behind |
| `bytes_find_any` | 20.9686 | 18.5264 | 16.3606 | behind | behind |
| `utf8_validate_16mb` | 1.3360 | 1.6451 | 1.6599 | lead | lead |
| `f64_parse_and_fmt` | 11.5558 | 11.6635 | 7.7185 | lead | behind |
| `wire_varint_codec` | 100.0762 | 22.9206 | 18.9046 | behind | behind |
| `zstd_decompress` | 9.5095 | 6.2449 | 4.9277 | behind | behind |
| `sha256_16mb` | 18.2788 | 16.1796 | 18.0412 | behind | behind |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `92961a5`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive 1d1dc25 | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
d=bench/results/v0.9-linux-lifetimes
python3 -B "$d/runtime/compare.py"
python3 -B "$d/runtime/compare.py" --replay "$d/runtime/pinned.json"
python3 -B "$d/runtime/compare.py" --arena-only --replay "$d/runtime/arena.json"
python3 -B "$d/streams/clocks.py"
python3 -B "$d/search/clocks.py"
python3 -B "$d/runtime/interleaved.py"
python3 -B "$d/runtime/pages.py"
python3 -B "$d/runtime/repeat.py"
for file in bench/results/v0.9-linux-lifetimes/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
