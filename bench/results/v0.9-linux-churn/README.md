# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `2459f8c`](https://github.com/xcrap/vela/commit/2459f8c94c316d4ee1252eaa1f5e55ce139f8947), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **11 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **8 of 41 workloads**.

The [previous native run](../v0.9-linux-lifetimes/counter/README.md) recorded 10 strict wins and 9 elapsed leads against both rivals. The strict gate requires a repeatable win over both languages on every workload. The shared host changes speed over time. The [paired results](runtime/README.md) compare Vela versions with the same inputs and alternating order.

## Packet reuse

After a mix of string, histogram, rolling window and dictionary work, median packet time per call went from 1.036 ms to 0.990 ms in two-call batches. The newer build took less CPU time in 15 of 24 pairs. Median minor page faults per batch went from 0 to 0. This experiment compares two Vela versions. The strict comparison with Rust and Blood rotates through all 13 kernels. See the [batch results](runtime/README.md#packet-batches) for one, two and seven calls at a time.

The [repeat on one logical CPU](runtime/README.md#all-kernels-on-one-logical-cpu) covered all 13 kernels. Vela beat both rivals on 8 of them. The original measurements determine the overall score.

## Changes in the two runs

The first two columns of measurements show the change in median elapsed time relative to the previous Vela build. The final column counts pairs across both schedules. A lower median can coincide with a split decision on individual pairs.

| Workload | Usual CPU affinity | One logical CPU | Lower after |
| --- | ---: | ---: | ---: |
| `bitset_and` | -36.0% | +0.9% | 14/24 |
| `arena_alloc_20k` | -9.9% | +6.6% | 13/24 |
| `alloc_churn_mixed` | -28.9% | -20.6% | 21/24 |
| `nbody` | -12.5% | -14.8% | 21/24 |
| `json_parse` | +6.2% | -0.7% | 11/24 |
| `str_split_lines` | +10.1% | -9.4% | 11/24 |

The new build took less time on mixed allocation in 21 of 24 pairs. The median number of minor page faults per process went from 2,624.5 to 2,022.0 under normal scheduling and from 2,624.0 to 2,022.5 on one CPU. The [memory report](runtime/README.md#minor-page-faults) includes both schedules for every runtime workload. Counts cover process startup, input generation and all five passes.

In the independent elapsed-time suite, new leads over both rivals were `blake3_16mb`, `bytes_eq`. Previous leads that did not repeat were `service_dispatch`, `str_split_lines`, `utf8_validate_16mb`. These results use different samples from the paired runs.

The [longer arena comparison](runtime/README.md#arena-allocation-over-96-pairs) measured 0.5897 ms before and 0.5905 ms after on one CPU. The newer build was quicker in 56 of 96 pairs.

The [load folding follow-up](fold/README.md) reruns all nine native suites and compares three Vela revisions on N-body.

The [tree walk and register update](speed/README.md) compares the next two Vela builds and reruns the native and public benchmarks.

The [allocation and arithmetic report](arrays/README.md) compares mixed allocation, N-body and JSON events on two schedules. It also covers the latest decimal and streaming JSON results.

## What changed

- [Arena tracing and sweeping](https://github.com/xcrap/vela/commit/b5f2f67f46164363ff1a87cb59af3df1f5a8ff59) check pointer bounds and process adjacent marked blocks on x86-64. The normal collector still handles gaps, mappings and unmatched code.
- [Local vector headers](https://github.com/xcrap/vela/commit/cc7882496a161c2dc542e090f97c85d38a80883c) can occupy a stack slot in hosted Linux builds. Word and byte vector payloads still use managed storage. Direct calls with 3 to 12 arguments can use register moves when all remaining reads are safe.
- [Fixed row arithmetic](https://github.com/xcrap/vela/commit/65d856109ecea1faca5dc9a5995b9c96b0b1ea11) pairs independent double-precision operations. The [counted loop](https://github.com/xcrap/vela/commit/c4b8d06d7b8e7e3aff2f5047108e1a66a804117d) can reuse an array length check when the outer cursor is unused. The [x86-64 linker](https://github.com/xcrap/vela/commit/f7d3ff1329ecdcf4cd94693ef4ca97e91bde1eda) keeps values in registers between iterations. It preserves pointer cleanup and resumes the original checked code for either sign of zero.
- [Three-operand instructions](https://github.com/xcrap/vela/commit/2459f8c94c316d4ee1252eaa1f5e55ce139f8947) avoid register copies in eligible long loops when the processor and operating system support AVX2. Short loops and machines without the required support use SSE2. In [N-body](https://xcrap.github.io/vela/benchmarks/#nbody), all ten interactions per step still use individually rounded square roots and checked divisions. Both schedules use two million steps and the same five bodies.

No timed workload, rival, threshold or reference answer changed.

## Matched Vela builds

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 19.294 | 15.995 | -17.1% | 6/8 |
| Long decimals | 149.193 | 153.049 | +2.6% | 3/8 |
| JSON filter | 145.535 | 152.509 | +4.8% | 4/8 |
| GSoC 2018 | 7.869 | 7.548 | -4.1% | 7/12 |
| Canada JSON | 13.858 | 12.834 | -7.4% | 8/12 |
| CITM catalog | 3.626 | 3.295 | -9.1% | 7/12 |
| Source search | 137.277 | 142.401 | +3.7% | 9/20 |
| Folder count | 124.437 | 120.884 | -2.9% | 10/20 |
| Bitset intersection | 0.094 | 0.060 | -36.0% | 9/12 |
| Service dispatch | 10.872 | 11.184 | +2.9% | 7/12 |
| Filter and fold | 2.396 | 1.872 | -21.9% | 6/12 |
| Error propagation | 24.541 | 20.850 | -15.0% | 8/12 |
| Format integers | 72.788 | 73.356 | +0.8% | 7/12 |
| Parse integers | 4.687 | 3.978 | -15.1% | 9/12 |
| Varint codec | 95.516 | 101.954 | +6.7% | 6/12 |
| Mixed allocations | 84.197 | 59.881 | -28.9% | 10/12 |
| 20,000 arena records | 0.496 | 0.447 | -9.9% | 9/12 |
| Nested collections | 45.564 | 44.650 | -2.0% | 5/12 |
| JSON events | 9.198 | 9.765 | +6.2% | 4/12 |
| N-body | 224.211 | 196.094 | -12.5% | 10/12 |
| Append text | 6.617 | 6.577 | -0.6% | 4/12 |
| Join strings | 34.625 | 37.510 | +8.3% | 4/12 |
| Split lines | 1.273 | 1.401 | +10.1% | 5/12 |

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
| [Kernels](kernels.json) | 8 / 5 / 0 | 8 / 5 / 0 | 8/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 4 / 1 | 1 / 4 / 1 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 14 / 0 / 27 | 11 / 0 / 30 | 8/41 |

## Strict CPU results

Vela beat both rivals on 11 workloads. Another 15 had at least one inconclusive result and no confirmed loss. Vela lost to both rivals on ledger. New wins over both rivals included http, structs. Earlier wins that did not repeat included tcp.

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `structs`, `heap`, `modules`, `counts`, `packets`, `vec_index_write`, `tokens`, `http`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9536 | 3.4118 | 3.6378 | win | win |
| `lcg` | 0.3377 | 0.9380 | 0.9395 | win | win |
| `remainder` | 6.8185 | 7.9820 | 7.8293 | inconclusive | inconclusive |
| `hailstone` | 2.9165 | 2.6233 | 2.9691 | inconclusive | inconclusive |
| `strings` | 1.0230 | 4.4408 | 2.9805 | win | win |
| `structs` | 5.5495 | 7.0904 | 7.1026 | win | win |
| `heap` | 1.4120 | 3.4421 | 3.4692 | win | win |
| `modules` | 0.0798 | 0.6897 | 0.7417 | win | win |
| `signed` | 3.2585 | 3.4260 | 2.8916 | inconclusive | inconclusive |
| `smooth` | 4.0678 | 4.1811 | 4.1220 | inconclusive | inconclusive |
| `window` | 3.5733 | 3.5410 | 3.6639 | inconclusive | inconclusive |
| `counts` | 2.9052 | 4.2872 | 4.7465 | win | win |
| `packets` | 0.9057 | 1.9705 | 2.1581 | win | win |
| `vec_sum_i64` | 3.5009 | 3.1126 | 3.1660 | inconclusive | inconclusive |
| `u64_to_str` | 75.7893 | 161.1714 | 71.8223 | win | inconclusive |
| `vec_index_write` | 0.0163 | 1.6953 | 3.5822 | win | win |
| `textstat` | 13.6773 | 12.0671 | 15.7105 | inconclusive | inconclusive |
| `ledger` | 6.1555 | 5.7394 | 5.5946 | loss | loss |
| `manifest` | 3.0650 | 4.1898 | 4.4840 | inconclusive | inconclusive |
| `balance` | 34.4256 | 33.4927 | 33.8913 | inconclusive | inconclusive |
| `tokens` | 0.7952 | 2.7029 | 2.6340 | win | win |
| `expenses` | 24.7340 | 28.5412 | 23.9151 | inconclusive | inconclusive |
| `tokens-large` | 18.3870 | 22.5380 | 20.9205 | inconclusive | inconclusive |
| `tcp` | 3.3920 | 7.3150 | 5.0115 | win | inconclusive |
| `fanout` | 10.5105 | 15.5500 | 21.3895 | inconclusive | win |
| `http` | 19.0305 | 23.5275 | 25.7520 | win | win |
| `http-patch` | 33.0115 | 34.5210 | 37.4235 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `bytes_eq`, `u64_to_str`, `blake3_16mb`, `bitset_and`, `map_u64_lookup`, `map_insert_u64`, `vec_index_write`, `particles`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.4267 | 2.3166 | 2.8200 | behind | lead |
| `bytes_eq` | 0.8698 | 1.2354 | 0.9229 | lead | lead |
| `str_split_lines` | 1.4182 | 1.8377 | 1.3655 | lead | behind |
| `u64_to_str` | 78.3193 | 81.9739 | 98.6203 | lead | lead |
| `str_to_u64` | 3.9489 | 5.6245 | 2.6526 | lead | behind |
| `hex_encode` | 4.1758 | 1.2125 | 0.6277 | behind | behind |
| `hex_decode` | 4.2193 | 0.4828 | 0.4927 | behind | behind |
| `json_parse` | 10.3984 | 47.8765 | 9.8025 | lead | behind |
| `blake3_16mb` | 6.8602 | 7.0992 | 11.4480 | lead | lead |
| `arena_alloc_20k` | 0.7458 | 0.6631 | 0.5001 | behind | behind |
| `interner_100k` | 45.5801 | 35.9158 | 5.2720 | behind | behind |
| `bitset_and` | 0.0724 | 0.6554 | 0.1189 | lead | lead |
| `map_u64_lookup` | 1.3909 | 7.7395 | 2.3620 | lead | lead |
| `map_str_insert` | 51.1185 | 40.6705 | 7.8846 | behind | behind |
| `diff_10k` | 15.2114 | 10.8264 | 9.3618 | behind | behind |
| `str_push` | 8.5464 | 0.8757 | 1.3675 | behind | behind |
| `map_count_words` | 58.8194 | 23.7439 | 21.7056 | behind | behind |
| `vec_sort_str` | 17.9565 | 7.7789 | 5.1825 | behind | behind |
| `str_join` | 35.5825 | 28.3345 | 29.9771 | behind | behind |
| `vec_sort_u64` | 7.2380 | 3.5818 | 1.6142 | behind | behind |
| `bytes_push` | 5.1956 | 4.1966 | 3.6482 | behind | behind |
| `map_insert_u64` | 59.7024 | 189.7978 | 65.9508 | lead | lead |
| `vec_index_write` | 0.0140 | 2.0591 | 2.2247 | lead | lead |
| `vec_push_pop` | 10.1650 | 27.7258 | 5.6744 | lead | behind |
| `vec_push` | 8.5530 | 22.2866 | 4.4653 | lead | behind |
| `heapsort` | 798.0535 | 559.0967 | 305.3026 | behind | behind |
| `nbody` | 170.9789 | 168.7541 | 128.5862 | behind | behind |
| `particles` | 149.3938 | 671.9979 | 164.9570 | lead | lead |
| `hashmap` | 67.6226 | 43.8498 | 45.0707 | behind | behind |
| `ast_enum_fold` | 21.6213 | 7.8941 | 8.0482 | behind | behind |
| `closure_hof_chain` | 1.7564 | 2.4195 | 1.4927 | lead | behind |
| `fails_propagate` | 17.0180 | 6.8419 | 6.9260 | behind | behind |
| `service_dispatch` | 10.4420 | 10.1604 | 11.6209 | behind | lead |
| `alloc_churn_mixed` | 50.8983 | 36.3239 | 40.8310 | behind | behind |
| `nested_map_vec_mut` | 34.6273 | 16.1729 | 11.8911 | behind | behind |
| `bytes_find_any` | 24.7187 | 20.7040 | 21.1119 | behind | behind |
| `utf8_validate_16mb` | 1.5361 | 1.4929 | 1.6793 | behind | lead |
| `f64_parse_and_fmt` | 11.0455 | 10.3241 | 7.4841 | behind | behind |
| `wire_varint_codec` | 100.6969 | 22.5250 | 19.7634 | behind | behind |
| `zstd_decompress` | 23.6204 | 12.8816 | 13.6908 | behind | behind |
| `sha256_16mb` | 15.8001 | 15.5827 | 14.9508 | behind | behind |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `dadc86d`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive dadc86d | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
d=bench/results/v0.9-linux-churn
python3 -B "$d/runtime/compare.py"
python3 -B "$d/runtime/compare.py" --replay "$d/runtime/pinned.json"
python3 -B "$d/runtime/compare.py" --arena-only --replay "$d/runtime/arena.json"
python3 -B "$d/streams/clocks.py"
python3 -B "$d/search/clocks.py"
python3 -B "$d/runtime/interleaved.py"
python3 -B "$d/runtime/pages.py"
python3 -B "$d/runtime/repeat.py"
for file in bench/results/v0.9-linux-churn/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
