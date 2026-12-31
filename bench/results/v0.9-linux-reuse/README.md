# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `92961a5`](https://github.com/xcrap/vela/commit/92961a5cf7fa82770bcc06679d0399e846fb580d), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **11 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **10 of 41 workloads**.

The [previous run](../v0.9-linux-bits/README.md) recorded 9 strict wins and 6 elapsed leads against both rivals. The strict gate requires a repeatable win over both languages on every workload. The shared host changes speed over time. The [paired results](runtime/README.md) compare Vela versions with the same inputs and alternating order.

## Changes in the two runs

Each cell shows the change in the median relative to the preceding compiler. The final column counts pairs across both schedules. A lower median can coincide with a split decision on individual pairs.

| Workload | Usual CPU affinity | One logical CPU | Lower after |
| --- | ---: | ---: | ---: |
| `bitset_and` | -98.1% | -93.1% | 24/24 |
| `arena_alloc_20k` | +27.2% | +2.9% | 10/24 |
| `alloc_churn_mixed` | -40.5% | -25.0% | 23/24 |
| `nbody` | -4.0% | -0.9% | 13/24 |
| `json_parse` | -17.8% | -16.6% | 20/24 |
| `str_split_lines` | -20.8% | +3.4% | 12/24 |

Mixed allocation took less time in 23 of 24 pairs. Both allocation workloads still trailed Rust and Blood in the full comparison and in the [three-language repeat](runtime/README.md#three-languages-on-one-cpu). The median number of minor page faults per process went from 10,141.0 to 2,623.0 under normal scheduling and from 10,141.0 to 2,623.5 on one CPU. The [memory report](runtime/README.md#minor-page-faults) includes both schedules for every runtime workload. Counts cover process startup, input generation and all five passes.

In the independent elapsed-time suite, Vela retained all six of its earlier leads. It also led both rivals on `bitset_and`, `json_parse`, `map_insert_u64` and `sha256_16mb`. These results use different samples from the paired runs.

## What changed

- The [arena allocator](https://github.com/xcrap/vela/commit/7cadea4) now counts physical bytes that survive collection. The 224 MiB arena starts with a 1.75 MiB window, previously 28 MiB. After a sweep, growth depends on the live objects, excluding free gaps and separate mappings. The pending request can raise the budget so a small allocation just after a large one can fit without an immediate second scan. The physical limit and zeroing rules are unchanged.
- The [x86-64 allocator](https://github.com/xcrap/vela/commit/4e1c3b0) can split a suitable free block for a small request without saving all collector roots. It updates the free lists and their bitmaps before returning cleared storage. During collection, the index builder can fill sixteen entries together for a long extent.
- [Bitset intersection](../../upstream/full/vela/numerics.vel) constructs a temporary word array and counts the set bits. The [x86-64 compiler](https://github.com/xcrap/vela/commit/92961a5) can fuse those loops for AND, OR, XOR, wrapping add and wrapping subtract. The generated code checks capacity and both input ranges. It computes the result directly when the temporary cannot escape. That removes a write and a read of 1,250,000 bytes in this case. The ordinary checked path remains available.
- The same compiler groups four updates of a byte histogram in order and reuses the register values of successful two-word results. The error branch and stack stores remain intact. None of the three languages’ workload sources changed.

## Matched Vela builds

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 27.700 | 21.008 | -24.2% | 6/8 |
| Long decimals | 238.321 | 200.716 | -15.8% | 6/8 |
| JSON filter | 73.120 | 82.157 | +12.4% | 3/8 |
| GSoC 2018 | 9.376 | 6.940 | -26.0% | 9/12 |
| Canada JSON | 13.067 | 14.466 | +10.7% | 7/12 |
| CITM catalog | 4.214 | 3.465 | -17.8% | 9/12 |
| Source search | 268.191 | 153.751 | -42.7% | 16/20 |
| Folder count | 133.283 | 115.899 | -13.0% | 13/20 |
| Bitset intersection | 4.553 | 0.084 | -98.1% | 12/12 |
| Service dispatch | 13.252 | 13.017 | -1.8% | 6/12 |
| Filter and fold | 1.877 | 1.810 | -3.6% | 6/12 |
| Error propagation | 23.460 | 26.617 | +13.5% | 4/12 |
| Format integers | 76.476 | 84.481 | +10.5% | 3/12 |
| Parse integers | 3.655 | 3.808 | +4.2% | 6/12 |
| Varint codec | 124.675 | 112.710 | -9.6% | 5/12 |
| Mixed allocations | 130.244 | 77.496 | -40.5% | 12/12 |
| 20,000 arena records | 0.731 | 0.930 | +27.2% | 3/12 |
| Nested collections | 52.950 | 44.788 | -15.4% | 9/12 |
| JSON events | 13.921 | 11.449 | -17.8% | 9/12 |
| N-body | 255.418 | 245.303 | -4.0% | 7/12 |
| Append text | 7.443 | 7.975 | +7.2% | 4/12 |
| Join strings | 39.522 | 33.688 | -14.8% | 10/12 |
| Split lines | 1.657 | 1.313 | -20.8% | 6/12 |

The first eight rows include startup and input loading. For the [JSON streams](streams/paired.json), each time is per complete traversal. The [CLI](search/wall.json) rotation includes both Vela builds. The [decimal inputs and JSON filter](paired.json) alternate which build goes first. The [last fifteen rows](runtime/README.md) time work within the process. A negative percentage means less time. The last column counts individual pairs where the new build took less time.

The [runtime report](runtime/README.md) also includes the separate 96-pair packet experiment, its C reference checks and the second run of all fifteen rows on one logical CPU. The three-language results below use their own samples.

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
| [Kernels](kernels.json) | 7 / 5 / 1 | 7 / 5 / 1 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 4 / 1 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 13 / 0 / 28 | 12 / 0 / 29 | 10/41 |

## Strict CPU results

The previous run recorded 9 strict wins over both rivals. Heap, structs and fanout joined the list this time. HTTP PATCH moved from a win to an inconclusive result. Packets, HTTP GET and the larger Tokens run lost to both rivals. Textstat lost to Rust. The other 12 workloads had no confirmed loss and at least one inconclusive result.

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `structs`, `heap`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`, `fanout`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9399 | 3.8185 | 3.8689 | win | win |
| `lcg` | 0.3099 | 0.8853 | 0.8994 | win | win |
| `remainder` | 6.7523 | 8.4613 | 7.6125 | inconclusive | inconclusive |
| `hailstone` | 2.6986 | 2.7725 | 3.0396 | inconclusive | inconclusive |
| `strings` | 0.9877 | 4.9369 | 3.4993 | win | win |
| `structs` | 5.1451 | 6.7819 | 7.7012 | win | win |
| `heap` | 1.6338 | 3.7161 | 3.4725 | win | win |
| `modules` | 0.0826 | 0.7462 | 0.8529 | win | win |
| `signed` | 3.6860 | 3.6497 | 2.7656 | inconclusive | inconclusive |
| `smooth` | 4.1371 | 4.2162 | 4.1241 | inconclusive | inconclusive |
| `window` | 4.0688 | 3.6395 | 3.8659 | inconclusive | inconclusive |
| `counts` | 3.6140 | 4.8740 | 6.3726 | win | win |
| `packets` | 14.0492 | 2.2024 | 1.9035 | loss | loss |
| `vec_sum_i64` | 2.9648 | 3.2066 | 3.1593 | inconclusive | inconclusive |
| `u64_to_str` | 76.7959 | 180.3008 | 74.8524 | win | inconclusive |
| `vec_index_write` | 0.0249 | 1.8538 | 3.7679 | win | win |
| `textstat` | 9.8487 | 8.0375 | 11.0108 | loss | inconclusive |
| `ledger` | 7.6977 | 7.0701 | 7.1988 | inconclusive | inconclusive |
| `manifest` | 11.1140 | 10.1446 | 13.3138 | inconclusive | inconclusive |
| `balance` | 51.1703 | 54.3317 | 54.5943 | inconclusive | inconclusive |
| `tokens` | 1.6764 | 4.0360 | 3.9589 | win | win |
| `expenses` | 29.7003 | 29.2434 | 33.4573 | inconclusive | inconclusive |
| `tokens-large` | 32.0130 | 28.1225 | 22.6530 | loss | loss |
| `tcp` | 2.4730 | 4.6070 | 4.2725 | win | win |
| `fanout` | 12.1725 | 20.2825 | 21.0065 | win | win |
| `http` | 41.9015 | 30.7110 | 30.0585 | loss | loss |
| `http-patch` | 48.8870 | 56.1050 | 54.5025 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `vec_sum_i64`, `str_split_lines`, `json_parse`, `blake3_16mb`, `bitset_and`, `map_u64_lookup`, `map_insert_u64`, `vec_index_write`, `particles`, `sha256_16mb`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.6920 | 3.4574 | 4.1266 | lead | lead |
| `bytes_eq` | 1.0212 | 0.9620 | 1.4640 | behind | lead |
| `str_split_lines` | 1.1952 | 1.7440 | 1.7093 | lead | lead |
| `u64_to_str` | 90.3678 | 90.4677 | 78.5807 | lead | behind |
| `str_to_u64` | 4.4128 | 3.7431 | 2.5683 | behind | behind |
| `hex_encode` | 3.3104 | 0.9534 | 0.2761 | behind | behind |
| `hex_decode` | 2.5147 | 0.6223 | 0.3465 | behind | behind |
| `json_parse` | 12.3692 | 44.8732 | 12.6611 | lead | lead |
| `blake3_16mb` | 6.0295 | 6.1044 | 8.8232 | lead | lead |
| `arena_alloc_20k` | 0.8440 | 0.6667 | 0.6260 | behind | behind |
| `interner_100k` | 27.2250 | 23.9034 | 3.1902 | behind | behind |
| `bitset_and` | 0.0567 | 0.1129 | 0.1089 | lead | lead |
| `map_u64_lookup` | 0.9003 | 5.1219 | 1.2541 | lead | lead |
| `map_str_insert` | 49.8011 | 52.7957 | 11.3520 | lead | behind |
| `diff_10k` | 15.5141 | 9.7487 | 9.0859 | behind | behind |
| `str_push` | 9.9312 | 0.7927 | 1.1318 | behind | behind |
| `map_count_words` | 51.4746 | 18.9979 | 21.0272 | behind | behind |
| `vec_sort_str` | 14.3295 | 4.6827 | 3.4122 | behind | behind |
| `str_join` | 34.0249 | 23.8202 | 24.3594 | behind | behind |
| `vec_sort_u64` | 9.5687 | 3.9163 | 1.9226 | behind | behind |
| `bytes_push` | 4.8017 | 4.0290 | 2.7189 | behind | behind |
| `map_insert_u64` | 53.5877 | 162.9691 | 55.1717 | lead | lead |
| `vec_index_write` | 0.0145 | 1.9346 | 2.1527 | lead | lead |
| `vec_push_pop` | 19.6717 | 23.6608 | 6.2241 | lead | behind |
| `vec_push` | 19.7019 | 19.3788 | 3.9711 | behind | behind |
| `heapsort` | 770.3193 | 574.4871 | 336.8114 | behind | behind |
| `nbody` | 247.0516 | 167.5246 | 128.6034 | behind | behind |
| `particles` | 124.8424 | 695.6113 | 163.5586 | lead | lead |
| `hashmap` | 79.9296 | 41.1387 | 37.1329 | behind | behind |
| `ast_enum_fold` | 24.5284 | 8.6114 | 14.3091 | behind | behind |
| `closure_hof_chain` | 3.2225 | 1.7776 | 1.6771 | behind | behind |
| `fails_propagate` | 25.5184 | 7.9654 | 9.4950 | behind | behind |
| `service_dispatch` | 13.1249 | 11.6060 | 12.6507 | behind | behind |
| `alloc_churn_mixed` | 78.2548 | 39.7977 | 47.9411 | behind | behind |
| `nested_map_vec_mut` | 53.3114 | 22.0191 | 17.6146 | behind | behind |
| `bytes_find_any` | 22.1587 | 19.5902 | 18.4023 | behind | behind |
| `utf8_validate_16mb` | 1.2933 | 1.2757 | 1.4384 | behind | lead |
| `f64_parse_and_fmt` | 13.3901 | 13.0069 | 9.5632 | behind | behind |
| `wire_varint_codec` | 102.1039 | 21.6935 | 18.4356 | behind | behind |
| `zstd_decompress` | 16.6354 | 13.8949 | 10.4502 | behind | behind |
| `sha256_16mb` | 23.2477 | 30.0112 | 24.9551 | lead | lead |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `28bc9be`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive 28bc9be | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
d=bench/results/v0.9-linux-reuse
python3 -B "$d/runtime/compare.py"
python3 -B "$d/runtime/compare.py" --replay "$d/runtime/pinned.json"
python3 -B "$d/streams/clocks.py"
python3 -B "$d/search/clocks.py"
python3 -B "$d/runtime/pages.py"
python3 -B "$d/runtime/repeat.py"
for file in bench/results/v0.9-linux-reuse/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
