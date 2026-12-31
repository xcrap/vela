# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `28bc9be`](https://github.com/xcrap/vela/commit/28bc9bed65e727b7545818859f5833a7e687269f), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **9 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **6 of 41 workloads**.

The [previous run](../v0.9-linux-inline/README.md) recorded 9 strict wins and 6 elapsed leads against both rivals. The strict gate requires a repeatable win over both languages on every workload. The shared host changes speed over time. The [paired results](runtime/README.md) compare Vela versions with the same inputs and alternating order.

## Changes in the two runs

Each cell shows the change in the median relative to the preceding compiler. The final column counts pairs across both schedules. A lower median can coincide with a split decision on individual pairs.

| Workload | Usual CPU affinity | One logical CPU | Lower after |
| --- | ---: | ---: | ---: |
| `bitset_and` | -73.5% | -69.4% | 20/24 |
| `arena_alloc_20k` | -40.9% | -31.9% | 19/24 |
| `alloc_churn_mixed` | -8.3% | -12.0% | 20/24 |
| `nbody` | +2.0% | +2.4% | 12/24 |
| `json_parse` | +5.0% | +3.8% | 11/24 |
| `str_split_lines` | +12.7% | -4.1% | 11/24 |

Bitset intersection, arena records and mixed allocations all took less time with both schedules. All three still trailed both Rust and Blood in the full run and in the [one-CPU repeat](runtime/README.md#three-languages-on-one-cpu). The bitset timings were particularly variable. The six Vela processes in the full comparison reported medians between 0.851 and 11.419 ms.

The new build had higher medians for N-body and JSON events with both schedules. Individual pairs were close to evenly split. Appending, joining and splitting text took longer with normal scheduling and less time on one CPU. We cannot conclude that the compiler consistently sped up or slowed down those operations from this run.

In the independent elapsed-time suite, new leads over both rivals were `map_u64_lookup`, `str_split_lines`. Previous leads that did not repeat were `closure_hof_chain`, `service_dispatch`. These results use different samples from the paired runs.

## What changed

- [Checked word loops](https://github.com/xcrap/vela/commit/28bc9be) validate three buffer lengths and the overlap conditions before processing multiple words at a time. This covers AND, OR, XOR, wrapping addition and subtraction. Unsafe ranges and shifted overlaps retain the original checked loop. An ordinary final iteration preserves the visible registers and flags.
- [Population counts](https://github.com/xcrap/vela/commit/28bc9be) can use AVX-512 VPOPCNTDQ when supported by the CPU and operating system. There are also POPCNT and software paths. [Bitset intersection](../../upstream/full/vela/numerics.vel) still allocates a result array, writes every word and reads it back to count set bits. The [page fault experiment](runtime/README.md#memory-use-during-bitset-intersection) counts faults across repeated calls.
- The [arena workload](../../upstream/full/vela/vectors.vel) places 20,000 records in a single array. The compiler now [inlines arithmetic helpers](https://github.com/xcrap/vela/commit/badc106) that use the first argument twice before reading other local values. Checked register loops also handle frame loads and stores, including when a temporary borrows the frame pointer.
- In [mixed allocation](https://github.com/xcrap/vela/commit/0ee80a1), Vela indexes an arena when it collects dead objects. Rust and Blood can release old buffers as they replace them. The x86-64 collector now asks for cache lines 512, 1024, 2048 and 4096 bytes ahead when all four addresses are within the used region. This leaves the collection schedule, allocation sizes and ownership rules unchanged.

## Matched Vela builds

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 23.081 | 24.837 | +7.6% | 3/8 |
| Long decimals | 166.874 | 164.388 | -1.5% | 5/8 |
| JSON filter | 69.479 | 73.078 | +5.2% | 4/8 |
| GSoC 2018 | 8.981 | 9.085 | +1.2% | 4/12 |
| Canada JSON | 11.489 | 12.266 | +6.8% | 5/12 |
| CITM catalog | 3.964 | 4.453 | +12.3% | 2/12 |
| Source search | 227.146 | 287.074 | +26.4% | 10/20 |
| Folder count | 124.749 | 139.539 | +11.9% | 6/20 |
| Bitset intersection | 3.065 | 0.814 | -73.5% | 10/12 |
| Service dispatch | 10.814 | 10.848 | +0.3% | 5/12 |
| Filter and fold | 3.430 | 2.299 | -33.0% | 7/12 |
| Error propagation | 26.658 | 27.319 | +2.5% | 7/12 |
| Format integers | 83.862 | 83.136 | -0.9% | 6/12 |
| Parse integers | 3.914 | 4.019 | +2.7% | 5/12 |
| Varint codec | 108.544 | 110.741 | +2.0% | 7/12 |
| Mixed allocations | 117.005 | 107.294 | -8.3% | 10/12 |
| 20,000 arena records | 1.539 | 0.909 | -40.9% | 9/12 |
| Nested collections | 55.910 | 55.435 | -0.9% | 7/12 |
| JSON events | 14.256 | 14.975 | +5.0% | 6/12 |
| N-body | 261.692 | 266.910 | +2.0% | 6/12 |
| Append text | 6.622 | 7.717 | +16.5% | 4/12 |
| Join strings | 41.890 | 46.014 | +9.8% | 4/12 |
| Split lines | 1.178 | 1.328 | +12.7% | 5/12 |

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
| [Kernels](kernels.json) | 5 / 6 / 2 | 6 / 5 / 2 | 5/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 4 / 1 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [Upstream elapsed](full.json) | 13 / 0 / 28 | 9 / 0 / 32 | 6/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`, `http-patch`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9565 | 3.3573 | 3.8191 | win | win |
| `lcg` | 0.3359 | 0.8443 | 0.8786 | win | win |
| `remainder` | 6.4653 | 7.7562 | 7.8812 | inconclusive | inconclusive |
| `hailstone` | 3.0179 | 3.1115 | 2.6468 | inconclusive | inconclusive |
| `strings` | 0.9973 | 4.5594 | 3.1727 | win | win |
| `structs` | 5.2279 | 6.1762 | 6.5409 | inconclusive | win |
| `heap` | 5.0479 | 3.7479 | 3.8341 | loss | loss |
| `modules` | 0.0824 | 0.7448 | 0.7926 | win | win |
| `signed` | 2.8573 | 2.8942 | 2.8296 | inconclusive | inconclusive |
| `smooth` | 3.6243 | 3.5808 | 3.9092 | inconclusive | inconclusive |
| `window` | 3.6303 | 3.6476 | 3.3062 | inconclusive | inconclusive |
| `counts` | 2.9480 | 4.0422 | 4.6675 | win | win |
| `packets` | 5.1431 | 1.9033 | 1.9575 | loss | loss |
| `vec_sum_i64` | 2.9333 | 3.1787 | 3.2238 | inconclusive | inconclusive |
| `u64_to_str` | 70.0609 | 166.5082 | 72.0059 | win | inconclusive |
| `vec_index_write` | 0.0285 | 1.7678 | 3.6659 | win | win |
| `textstat` | 17.0354 | 13.0767 | 15.7564 | loss | inconclusive |
| `ledger` | 10.7518 | 8.9859 | 9.6053 | inconclusive | inconclusive |
| `manifest` | 4.4065 | 5.9056 | 6.1368 | inconclusive | inconclusive |
| `balance` | 31.3151 | 35.3023 | 31.8661 | inconclusive | inconclusive |
| `tokens` | 1.5417 | 3.3060 | 3.3660 | win | win |
| `expenses` | 25.0409 | 24.9430 | 25.7410 | inconclusive | inconclusive |
| `tokens-large` | 24.7795 | 19.8085 | 18.1380 | loss | loss |
| `tcp` | 1.3675 | 5.4070 | 4.2210 | win | win |
| `fanout` | 15.3315 | 17.4880 | 19.8375 | inconclusive | win |
| `http` | 34.7275 | 24.5450 | 26.1385 | loss | loss |
| `http-patch` | 31.2000 | 34.1135 | 33.3115 | win | win |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `vec_sum_i64`, `str_split_lines`, `blake3_16mb`, `map_u64_lookup`, `vec_index_write`, `particles`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.6266 | 2.7112 | 3.1019 | lead | lead |
| `bytes_eq` | 1.0265 | 0.9263 | 0.8972 | behind | behind |
| `str_split_lines` | 1.2810 | 1.7287 | 2.0774 | lead | lead |
| `u64_to_str` | 86.9871 | 78.6164 | 79.1767 | behind | behind |
| `str_to_u64` | 3.9164 | 4.5495 | 2.4999 | lead | behind |
| `hex_encode` | 4.1756 | 0.3987 | 0.2292 | behind | behind |
| `hex_decode` | 1.5356 | 0.4628 | 0.4002 | behind | behind |
| `json_parse` | 13.1923 | 42.2933 | 9.9925 | lead | behind |
| `blake3_16mb` | 6.8242 | 7.6181 | 9.1131 | lead | lead |
| `arena_alloc_20k` | 0.9949 | 0.6067 | 0.4293 | behind | behind |
| `interner_100k` | 45.4148 | 35.1252 | 4.0395 | behind | behind |
| `bitset_and` | 2.9575 | 0.1126 | 0.0943 | behind | behind |
| `map_u64_lookup` | 0.8402 | 1.6115 | 1.1419 | lead | lead |
| `map_str_insert` | 41.5545 | 32.2538 | 5.7204 | behind | behind |
| `diff_10k` | 17.3097 | 11.0151 | 8.8332 | behind | behind |
| `str_push` | 8.2171 | 0.7695 | 1.3580 | behind | behind |
| `map_count_words` | 47.6279 | 17.3769 | 17.0392 | behind | behind |
| `vec_sort_str` | 14.4691 | 5.3337 | 3.2811 | behind | behind |
| `str_join` | 35.3961 | 22.9625 | 24.5173 | behind | behind |
| `vec_sort_u64` | 14.6434 | 4.1459 | 1.8725 | behind | behind |
| `bytes_push` | 4.4388 | 5.0529 | 3.1127 | lead | behind |
| `map_insert_u64` | 86.9707 | 192.1910 | 58.4816 | lead | behind |
| `vec_index_write` | 0.0125 | 1.4134 | 1.4311 | lead | lead |
| `vec_push_pop` | 19.4460 | 19.0936 | 4.6975 | behind | behind |
| `vec_push` | 16.6329 | 18.2523 | 4.9342 | lead | behind |
| `heapsort` | 776.2855 | 604.9463 | 348.0134 | behind | behind |
| `nbody` | 257.6492 | 176.0674 | 132.4846 | behind | behind |
| `particles` | 116.2798 | 748.7774 | 190.0587 | lead | lead |
| `hashmap` | 95.5871 | 46.2310 | 55.9603 | behind | behind |
| `ast_enum_fold` | 19.3750 | 8.6351 | 9.9944 | behind | behind |
| `closure_hof_chain` | 2.1786 | 1.9143 | 1.5575 | behind | behind |
| `fails_propagate` | 23.8110 | 7.4537 | 8.9867 | behind | behind |
| `service_dispatch` | 10.4446 | 9.6601 | 12.9270 | behind | lead |
| `alloc_churn_mixed` | 108.0566 | 34.1286 | 36.9428 | behind | behind |
| `nested_map_vec_mut` | 57.4656 | 19.5535 | 15.3750 | behind | behind |
| `bytes_find_any` | 21.3709 | 27.3731 | 16.3515 | lead | behind |
| `utf8_validate_16mb` | 1.5535 | 1.5394 | 2.0916 | behind | lead |
| `f64_parse_and_fmt` | 11.4058 | 12.3472 | 7.0842 | lead | behind |
| `wire_varint_codec` | 142.4886 | 27.6853 | 19.1601 | behind | behind |
| `zstd_decompress` | 16.7916 | 11.4736 | 11.6349 | behind | behind |
| `sha256_16mb` | 18.2923 | 17.1232 | 19.6017 | behind | lead |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `cddfc5b`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive cddfc5b | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
d=bench/results/v0.9-linux-bits
python3 -B "$d/runtime/compare.py"
python3 -B "$d/runtime/compare.py" --replay "$d/runtime/pinned.json"
python3 -B "$d/streams/clocks.py"
python3 -B "$d/search/clocks.py"
python3 -B "$d/runtime/pages.py"
python3 -B "$d/runtime/repeat.py"
for file in bench/results/v0.9-linux-bits/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
