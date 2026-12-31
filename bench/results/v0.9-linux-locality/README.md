# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `1d1dc25`](https://github.com/xcrap/vela/commit/1d1dc25063f1105b85c48547ee368b071791bd97), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **10 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **9 of 41 workloads**.

The [previous run](../v0.9-linux-reuse/README.md) recorded 11 strict wins and 10 elapsed leads against both rivals. The strict gate requires a repeatable win over both languages on every workload. The shared host changes speed over time. The [paired results](runtime/README.md) compare Vela versions with the same inputs and alternating order.

## Packet reuse

After string and dictionary work, median packet time per call fell from 7.994 ms to 1.388 ms in two-call batches. The newer build took less CPU time in 23 of 24 pairs. Median minor page faults per batch fell from 514 to 0. Packets still lost to both rivals in the strict suite, which rotates through all 13 kernels. See the [batch results](runtime/README.md#packet-batches) for one, two and seven calls at a time.

## Changes in the two runs

The two timing columns show changes in median elapsed time relative to the preceding compiler. The final column counts pairs across both schedules. A lower median can coincide with a split decision on individual pairs.

| Workload | Usual CPU affinity | One logical CPU | Lower after |
| --- | ---: | ---: | ---: |
| `bitset_and` | -5.4% | -15.5% | 14/24 |
| `arena_alloc_20k` | +15.6% | +28.1% | 7/24 |
| `alloc_churn_mixed` | +8.2% | +6.0% | 8/24 |
| `nbody` | -2.8% | -10.4% | 16/24 |
| `json_parse` | -4.4% | -10.0% | 14/24 |
| `str_split_lines` | -24.5% | -11.1% | 15/24 |

The new build took less time on mixed allocation in 8 of 24 pairs. The median number of minor page faults per process went from 2,625.0 to 2,624.0 under normal scheduling and from 2,625.0 to 2,623.0 on one CPU. The [memory report](runtime/README.md#minor-page-faults) includes both schedules for every runtime workload. Counts cover process startup, input generation and all five passes.

In the independent elapsed-time suite, new leads over both rivals were `u64_to_str`, `utf8_validate_16mb`. Previous leads that did not repeat were `blake3_16mb`, `map_insert_u64`, `sha256_16mb`. These results use different samples from the paired runs.

The [longer arena comparison](runtime/README.md#arena-allocation-over-96-pairs) measured 0.6269 ms before and 0.6418 ms after on one CPU. The newer build was quicker in 44 of 96 pairs.

## What changed

- The [Linux allocator](https://github.com/xcrap/vela/commit/7a00aeb) can hold one unreachable byte mapping up to 2 MiB across collections. A matching request gets cleared storage. A different size releases the spare before allocating. A repeat probe can scan an ordinary arena no larger than the requested extent. The 4 GiB mapping limit still applies.
- The [x86-64 loop pass](https://github.com/xcrap/vela/commit/3d07466) counts masked byte matches in groups of 16. The scalar tail preserves the final byte, registers and flags. In register loops it can use a value just written to a frame slot while keeping the store visible to other accesses.
- The [floating-point emitter](https://github.com/xcrap/vela/commit/8af4ff0) updates two adjacent, independent fields using SSE2. Both lanes retain their original operand order and separate rounding. The n-body test compared all 252 energy and body values bit for bit over seven step counts through two million steps.
- [Long word scans and JSON](https://github.com/xcrap/vela/commit/1d1dc25) can take new paths on x86-64. Word counting can use 64-byte vectors on supported CPUs. Repeated JSON fields can follow a checked layout for plain strings and numbers. Unmatched records use the existing parser. None of the workload sources changed.

## Matched Vela builds

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 18.816 | 23.154 | +23.1% | 2/8 |
| Long decimals | 211.497 | 192.235 | -9.1% | 6/8 |
| JSON filter | 73.290 | 81.706 | +11.5% | 2/8 |
| GSoC 2018 | 9.662 | 10.866 | +12.5% | 4/12 |
| Canada JSON | 12.168 | 11.707 | -3.8% | 7/12 |
| CITM catalog | 4.059 | 3.433 | -15.4% | 11/12 |
| Source search | 144.472 | 166.574 | +15.3% | 10/20 |
| Folder count | 118.779 | 121.514 | +2.3% | 9/20 |
| Bitset intersection | 0.054 | 0.051 | -5.4% | 6/12 |
| Service dispatch | 9.763 | 10.257 | +5.1% | 2/12 |
| Filter and fold | 2.388 | 2.151 | -9.9% | 7/12 |
| Error propagation | 22.708 | 21.615 | -4.8% | 6/12 |
| Format integers | 92.606 | 82.824 | -10.6% | 7/12 |
| Parse integers | 4.779 | 4.280 | -10.5% | 10/12 |
| Varint codec | 113.713 | 112.318 | -1.2% | 5/12 |
| Mixed allocations | 76.906 | 83.210 | +8.2% | 4/12 |
| 20,000 arena records | 1.114 | 1.287 | +15.6% | 4/12 |
| Nested collections | 44.693 | 43.497 | -2.7% | 5/12 |
| JSON events | 9.658 | 9.237 | -4.4% | 5/12 |
| N-body | 256.559 | 249.257 | -2.8% | 7/12 |
| Append text | 8.147 | 8.774 | +7.7% | 5/12 |
| Join strings | 38.784 | 37.153 | -4.2% | 6/12 |
| Split lines | 1.804 | 1.361 | -24.5% | 9/12 |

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
| [Kernels](kernels.json) | 7 / 5 / 1 | 7 / 5 / 1 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 2 / 4 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 13 / 0 / 28 | 11 / 0 / 30 | 9/41 |

## Strict CPU results

Vela beat both rivals on 10 workloads. Another 16 had at least one inconclusive result and no confirmed loss. Vela lost to both rivals on packets. In TCP fanout, Vela retained its win over Blood and the comparison with Rust became inconclusive.

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `structs`, `heap`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 1.0912 | 3.6805 | 3.7365 | win | win |
| `lcg` | 0.3555 | 1.0903 | 1.1128 | win | win |
| `remainder` | 7.8922 | 9.7346 | 9.2421 | inconclusive | inconclusive |
| `hailstone` | 4.0912 | 3.8391 | 3.4521 | inconclusive | inconclusive |
| `strings` | 1.1946 | 5.4462 | 3.6194 | win | win |
| `structs` | 6.2273 | 8.0862 | 8.4503 | win | win |
| `heap` | 1.9483 | 4.4494 | 4.0515 | win | win |
| `modules` | 0.0944 | 0.8135 | 0.9421 | win | win |
| `signed` | 4.0661 | 3.7857 | 3.9434 | inconclusive | inconclusive |
| `smooth` | 5.4103 | 5.0945 | 4.8042 | inconclusive | inconclusive |
| `window` | 4.9630 | 4.0837 | 3.8642 | inconclusive | inconclusive |
| `counts` | 3.3985 | 5.3681 | 5.9877 | win | win |
| `packets` | 8.8027 | 2.5805 | 2.5606 | loss | loss |
| `vec_sum_i64` | 2.6219 | 3.3227 | 3.4492 | inconclusive | inconclusive |
| `u64_to_str` | 79.2894 | 185.6491 | 75.5596 | win | inconclusive |
| `vec_index_write` | 0.0094 | 1.8955 | 3.9316 | win | win |
| `textstat` | 13.9859 | 11.4431 | 14.1028 | inconclusive | inconclusive |
| `ledger` | 8.7948 | 7.9280 | 7.5737 | inconclusive | inconclusive |
| `manifest` | 4.0152 | 4.1451 | 5.6507 | inconclusive | win |
| `balance` | 39.7247 | 49.2064 | 45.7966 | inconclusive | inconclusive |
| `tokens` | 1.3551 | 3.5629 | 3.0833 | win | win |
| `expenses` | 28.1839 | 27.4753 | 25.1144 | inconclusive | inconclusive |
| `tokens-large` | 18.7230 | 27.6540 | 20.9015 | win | inconclusive |
| `tcp` | 1.4710 | 4.2300 | 4.2050 | win | win |
| `fanout` | 11.7700 | 11.6295 | 16.6420 | inconclusive | win |
| `http` | 25.3170 | 29.0260 | 27.5395 | inconclusive | inconclusive |
| `http-patch` | 34.4930 | 37.5910 | 38.3945 | inconclusive | win |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `vec_sum_i64`, `str_split_lines`, `u64_to_str`, `json_parse`, `bitset_and`, `map_u64_lookup`, `vec_index_write`, `particles`, `utf8_validate_16mb`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 3.6579 | 4.2965 | 4.6898 | lead | lead |
| `bytes_eq` | 1.1434 | 0.8189 | 1.1961 | behind | lead |
| `str_split_lines` | 1.0267 | 1.8221 | 1.6460 | lead | lead |
| `u64_to_str` | 72.2568 | 73.7081 | 85.0092 | lead | lead |
| `str_to_u64` | 6.1102 | 6.1778 | 3.4415 | lead | behind |
| `hex_encode` | 3.7669 | 0.9609 | 0.5541 | behind | behind |
| `hex_decode` | 3.0179 | 0.8541 | 0.2978 | behind | behind |
| `json_parse` | 9.8053 | 41.6891 | 10.4679 | lead | lead |
| `blake3_16mb` | 6.4881 | 5.6312 | 7.0801 | behind | lead |
| `arena_alloc_20k` | 1.5735 | 1.2133 | 1.0577 | behind | behind |
| `interner_100k` | 26.6724 | 25.3184 | 3.9145 | behind | behind |
| `bitset_and` | 0.0645 | 0.1349 | 0.1541 | lead | lead |
| `map_u64_lookup` | 0.8465 | 7.1039 | 1.9138 | lead | lead |
| `map_str_insert` | 42.0709 | 31.8931 | 8.7014 | behind | behind |
| `diff_10k` | 14.8987 | 14.4933 | 8.9051 | behind | behind |
| `str_push` | 7.2415 | 0.9104 | 1.0454 | behind | behind |
| `map_count_words` | 47.8432 | 17.4657 | 22.4666 | behind | behind |
| `vec_sort_str` | 15.5165 | 4.5445 | 3.3733 | behind | behind |
| `str_join` | 38.1377 | 30.8393 | 34.0872 | behind | behind |
| `vec_sort_u64` | 15.0440 | 5.3283 | 2.9484 | behind | behind |
| `bytes_push` | 7.6450 | 4.7208 | 3.5568 | behind | behind |
| `map_insert_u64` | 77.6361 | 185.3569 | 55.1278 | lead | behind |
| `vec_index_write` | 0.0134 | 1.6912 | 1.7479 | lead | lead |
| `vec_push_pop` | 38.4138 | 25.5280 | 10.0920 | behind | behind |
| `vec_push` | 22.9692 | 21.4403 | 5.5218 | behind | behind |
| `heapsort` | 775.0247 | 677.7976 | 301.3991 | behind | behind |
| `nbody` | 233.5151 | 174.8713 | 124.9524 | behind | behind |
| `particles` | 125.8253 | 663.6587 | 148.7418 | lead | lead |
| `hashmap` | 80.4534 | 41.3517 | 43.0889 | behind | behind |
| `ast_enum_fold` | 21.8362 | 6.4511 | 9.2759 | behind | behind |
| `closure_hof_chain` | 2.3554 | 1.7932 | 1.8385 | behind | behind |
| `fails_propagate` | 21.7663 | 7.8297 | 7.8288 | behind | behind |
| `service_dispatch` | 11.2030 | 10.2611 | 10.1701 | behind | behind |
| `alloc_churn_mixed` | 83.2761 | 37.0742 | 45.6528 | behind | behind |
| `nested_map_vec_mut` | 50.2491 | 22.3474 | 16.9967 | behind | behind |
| `bytes_find_any` | 22.1697 | 23.4575 | 18.0235 | lead | behind |
| `utf8_validate_16mb` | 1.3617 | 1.5773 | 1.4368 | lead | lead |
| `f64_parse_and_fmt` | 14.0116 | 13.2792 | 10.0392 | behind | behind |
| `wire_varint_codec` | 92.2765 | 21.3813 | 19.3315 | behind | behind |
| `zstd_decompress` | 17.4926 | 17.1179 | 8.8695 | behind | behind |
| `sha256_16mb` | 16.2088 | 16.3476 | 15.7985 | lead | behind |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `92961a5`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive 92961a5 | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
d=bench/results/v0.9-linux-locality
python3 -B "$d/runtime/compare.py"
python3 -B "$d/runtime/compare.py" --replay "$d/runtime/pinned.json"
python3 -B "$d/streams/clocks.py"
python3 -B "$d/search/clocks.py"
python3 -B "$d/runtime/interleaved.py"
python3 -B "$d/runtime/pages.py"
python3 -B "$d/runtime/repeat.py"
for file in bench/results/v0.9-linux-locality/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
