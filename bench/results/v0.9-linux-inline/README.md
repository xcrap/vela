# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `cddfc5b`](https://github.com/xcrap/vela/commit/cddfc5b93ce9a04da04bb831ca624c41af1c3b89), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **9 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **6 of 41 workloads**.

The [previous run](../v0.9-linux-strings/README.md) recorded 11 strict wins and 7 elapsed leads against both rivals. The strict gate requires a win on every workload. Vela retained nine of those eleven strict wins. The two other workloads were `remainder` (inconclusive against both) and `structs` (a win against Rust, inconclusive against Blood). This time Vela lost to both on `packets`, lost to one rival on four workloads and had at least one inconclusive verdict without a loss on thirteen.

In the 41-row elapsed comparison, `service_dispatch` and `closure_hof_chain` moved from behind both rivals to ahead of both. Vela gave up its lead over both in `str_split_lines`, `map_u64_lookup` and `sha256_16mb`. The shared host changes speed over time. Use the paired measurements below to compare Vela versions.

## Why the gaps differ

- [Inlining](https://github.com/xcrap/vela/commit/7766bf9) removes calls to small arithmetic functions, including helpers with up to six arguments. Vela evaluates the first two arguments in order. Only simple reads of local values can move into the expression. Calls with effects, control flow, checked division or unrecognized references retain the ordinary calling sequence.
- [Register allocation](https://github.com/xcrap/vela/commit/e652757) keeps more integer loops in registers on x86-64. The old backend left its fast path for an OR or XOR. It can now borrow a fifth register for a loop if no divide, high product or competing optimization needs that register.
- [Integer conversion](https://github.com/xcrap/vela/commit/a57771a) replaces a chain of divisions with four independent quotients and SSE2 operations for the low 16 digits of long unsigned integers. The unsigned reader groups up to 16 digits within the supplied bounds. The portable code handles invalid input and overflow.
- [Packets](https://github.com/xcrap/vela/commit/60304aa) exercise a byte generator followed by a decoder. For a fixed 16–64 byte sum with a checked contiguous range, Vela now emits the reduction directly. On AVX2 hosts the generator produces 16 bytes per iteration. Rust and Blood also inline the decoder, while Vela still calls it and copies the result.
- [Mixed allocation](https://github.com/xcrap/vela/commit/cddfc5b) repeatedly replaces a small set of live vectors. Rust and Blood release the old buffers on replacement. Vela periodically indexes the arena. Each header gives the distance to the next one, so a cache miss can stall the entire walk. Vela now requests two later cache lines in advance while both addresses are in bounds. That leaves the indexing work in place.
- [Bitset intersection](../../upstream/full/vela/numerics.vel) still has a large gap. The loop reads two input arrays and writes one result array. It stops at the smaller input length and the output has that exact length. The emitted x86-64 loop still checks all three bounds on each iteration. In the next loop, Vela counts set bits with shifts, masks and additions. It could use `POPCNT` on CPUs that support it and retain the current fallback on others. Carrying the length proof across the branch would also allow Vela to remove redundant checks and make vectorization easier. These are candidates for the next comparison. The timings here cover the whole operation.

## Matched Vela builds

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 18.073 | 17.484 | -3.3% | 4/8 |
| Long decimals | 133.621 | 122.421 | -8.4% | 4/8 |
| JSON filter | 76.717 | 67.169 | -12.4% | 4/8 |
| GSoC 2018 | 8.296 | 8.851 | +6.7% | 4/12 |
| Canada JSON | 13.644 | 12.319 | -9.7% | 5/12 |
| CITM catalog | 3.559 | 3.477 | -2.3% | 7/12 |
| Source search | 167.593 | 202.900 | +21.1% | 7/20 |
| Folder count | 130.793 | 152.213 | +16.4% | 8/20 |
| Service dispatch | 24.561 | 11.424 | -53.5% | 12/12 |
| Filter and fold | 6.171 | 2.941 | -52.4% | 10/12 |
| Error propagation | 24.687 | 21.841 | -11.5% | 9/12 |
| Format integers | 96.978 | 79.459 | -18.1% | 12/12 |
| Parse integers | 5.232 | 4.576 | -12.6% | 8/12 |
| Varint codec | 110.493 | 105.658 | -4.4% | 7/12 |
| Mixed allocations | 171.143 | 137.591 | -19.6% | 11/12 |
| 20,000 arena records | 2.340 | 2.224 | -5.0% | 6/12 |
| Nested collections | 53.236 | 53.568 | +0.6% | 4/12 |
| JSON events | 16.273 | 12.678 | -22.1% | 9/12 |
| N-body | 255.860 | 292.265 | +14.2% | 4/12 |
| Append text | 11.308 | 8.506 | -24.8% | 9/12 |
| Join strings | 73.540 | 42.995 | -41.5% | 12/12 |
| Split lines | 1.805 | 2.075 | +15.0% | 7/12 |

The first eight rows include startup and input loading. For the [JSON streams](streams/paired.json), each time is per complete traversal. The [CLI](search/wall.json) rotation includes both Vela builds. The [decimal inputs and JSON filter](paired.json) alternate which build goes first. The [last fourteen rows](runtime/README.md) time work within the process. A negative percentage means less time. The last column counts individual pairs where the new build took less time.

The [runtime report](runtime/README.md) also includes the separate 96-pair packet experiment, its C reference checks and the second run of all fourteen rows on one logical CPU. The three-language results below use their own samples.

GSoC JSON took 6.7% longer in the first comparison and 11.8% longer on one logical CPU. The [second run](streams/README.md#follow-up-on-the-json-streams) also used 10.3% more CPU time. The larger directory scan times in the first comparison did not recur in the [two-build repeat](search/README.md#directory-scans-on-one-cpu). Both decimal inputs and the JSON filter also changed direction in the [repeat](media/README.md#repeat-on-one-logical-cpu).

## Other comparisons

- [Decimal parsing, compression and images](media/README.md) includes a bit-for-bit audit of every Vela decimal. Vela and Rust use shared native libraries for the codecs.
- [Streaming JSON](streams/README.md) compares Vela with Blood Pull, serde_json and simdjson On Demand on three full inputs.
- [Search and tools](search/README.md) covers a 50 MB pattern scan, two directory searches, a JSON filter and a TSV sum.
- [WebAssembly](size/README.md) compares whole modules, including the Rust provider used by Vela, after six workload checks with two settings per build.

## Native results

CPU counts show wins / inconclusive / losses. The elapsed row shows lower / equal / higher medians. The last column counts workloads that beat both rivals.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 5 / 2 | 5 / 6 / 2 | 5/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 15 / 0 / 26 | 7 / 0 / 34 | 6/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`, `fanout`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 1.3713 | 4.9009 | 5.0532 | win | win |
| `lcg` | 0.4905 | 1.3183 | 1.2278 | win | win |
| `remainder` | 10.6202 | 10.7045 | 11.2798 | inconclusive | inconclusive |
| `hailstone` | 6.4712 | 4.4030 | 3.7558 | inconclusive | inconclusive |
| `strings` | 1.6724 | 6.2798 | 4.8486 | win | win |
| `structs` | 9.1161 | 13.4407 | 11.1018 | win | inconclusive |
| `heap` | 7.3315 | 5.8160 | 5.1598 | inconclusive | loss |
| `modules` | 0.1525 | 1.3331 | 1.2787 | win | win |
| `signed` | 4.9643 | 4.4611 | 4.6359 | inconclusive | inconclusive |
| `smooth` | 6.8191 | 6.8113 | 5.9289 | inconclusive | inconclusive |
| `window` | 6.2008 | 5.2590 | 6.5605 | loss | inconclusive |
| `counts` | 4.1518 | 6.4117 | 7.9932 | win | win |
| `packets` | 10.8206 | 3.0081 | 3.4239 | loss | loss |
| `vec_sum_i64` | 2.7146 | 3.3082 | 3.1724 | inconclusive | inconclusive |
| `u64_to_str` | 72.8273 | 155.4340 | 76.3188 | win | inconclusive |
| `vec_index_write` | 0.0172 | 1.8073 | 3.6119 | win | win |
| `textstat` | 13.6009 | 11.7999 | 14.6606 | inconclusive | inconclusive |
| `ledger` | 10.5019 | 8.7872 | 8.8469 | inconclusive | inconclusive |
| `manifest` | 4.4851 | 5.0200 | 5.6697 | inconclusive | inconclusive |
| `balance` | 29.9416 | 34.7152 | 32.2919 | inconclusive | inconclusive |
| `tokens` | 1.4508 | 3.6752 | 2.8741 | win | win |
| `expenses` | 25.3217 | 25.9631 | 23.8598 | inconclusive | inconclusive |
| `tokens-large` | 30.1515 | 22.6585 | 21.0555 | inconclusive | loss |
| `tcp` | 2.4850 | 7.6755 | 7.7160 | win | win |
| `fanout` | 17.1115 | 25.0390 | 31.7715 | win | win |
| `http` | 35.3875 | 29.4360 | 25.6920 | inconclusive | loss |
| `http-patch` | 42.5765 | 44.0090 | 46.1010 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `vec_sum_i64`, `blake3_16mb`, `vec_index_write`, `particles`, `closure_hof_chain`, `service_dispatch`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.6906 | 2.7687 | 3.8597 | lead | lead |
| `bytes_eq` | 1.5726 | 1.3645 | 1.1610 | behind | behind |
| `str_split_lines` | 1.3236 | 1.8054 | 1.2982 | lead | behind |
| `u64_to_str` | 77.8443 | 102.7050 | 73.3224 | lead | behind |
| `str_to_u64` | 4.8957 | 6.6130 | 2.6658 | lead | behind |
| `hex_encode` | 6.9784 | 0.7128 | 0.1910 | behind | behind |
| `hex_decode` | 2.0864 | 0.8077 | 0.4318 | behind | behind |
| `json_parse` | 18.9568 | 60.8180 | 15.7339 | lead | behind |
| `blake3_16mb` | 6.4073 | 9.5406 | 11.9696 | lead | lead |
| `arena_alloc_20k` | 2.2835 | 0.6186 | 0.5618 | behind | behind |
| `interner_100k` | 39.6224 | 27.9897 | 4.5020 | behind | behind |
| `bitset_and` | 4.1729 | 0.2707 | 0.1497 | behind | behind |
| `map_u64_lookup` | 1.6431 | 9.8943 | 1.4394 | lead | behind |
| `map_str_insert` | 58.2612 | 23.1541 | 6.9643 | behind | behind |
| `diff_10k` | 19.5408 | 12.7906 | 9.3598 | behind | behind |
| `str_push` | 8.0001 | 0.6495 | 1.0871 | behind | behind |
| `map_count_words` | 59.0365 | 18.7952 | 19.7063 | behind | behind |
| `vec_sort_str` | 28.1761 | 7.7841 | 6.9164 | behind | behind |
| `str_join` | 44.4282 | 27.1697 | 38.3407 | behind | behind |
| `vec_sort_u64` | 13.1602 | 4.3080 | 1.6216 | behind | behind |
| `bytes_push` | 4.2776 | 4.0454 | 3.0241 | behind | behind |
| `map_insert_u64` | 67.1856 | 183.7374 | 58.2220 | lead | behind |
| `vec_index_write` | 0.0547 | 2.8881 | 1.5911 | lead | lead |
| `vec_push_pop` | 26.9907 | 29.6365 | 5.6752 | lead | behind |
| `vec_push` | 19.2786 | 19.3745 | 4.4201 | lead | behind |
| `heapsort` | 810.3182 | 672.9398 | 359.7343 | behind | behind |
| `nbody` | 269.2831 | 223.9560 | 141.9574 | behind | behind |
| `particles` | 138.9142 | 829.9569 | 170.2479 | lead | lead |
| `hashmap` | 90.8159 | 41.7165 | 43.0719 | behind | behind |
| `ast_enum_fold` | 23.8345 | 9.1530 | 15.3558 | behind | behind |
| `closure_hof_chain` | 2.0147 | 2.3343 | 2.1486 | lead | lead |
| `fails_propagate` | 28.7935 | 8.6327 | 7.8904 | behind | behind |
| `service_dispatch` | 10.3381 | 11.2210 | 12.2810 | lead | lead |
| `alloc_churn_mixed` | 147.3140 | 40.8436 | 44.9790 | behind | behind |
| `nested_map_vec_mut` | 68.5718 | 37.3483 | 18.7140 | behind | behind |
| `bytes_find_any` | 22.7234 | 20.9428 | 16.7385 | behind | behind |
| `utf8_validate_16mb` | 1.4243 | 1.2420 | 1.4014 | behind | behind |
| `f64_parse_and_fmt` | 16.6701 | 18.3796 | 11.5782 | lead | behind |
| `wire_varint_codec` | 96.8662 | 20.5280 | 17.4132 | behind | behind |
| `zstd_decompress` | 31.0398 | 14.9588 | 10.4456 | behind | behind |
| `sha256_16mb` | 15.1977 | 14.2412 | 19.8362 | behind | lead |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `f77b4de`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive f77b4de | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
d=bench/results/v0.9-linux-inline
python3 -B "$d/runtime/compare.py"
python3 -B "$d/runtime/compare.py" --replay "$d/runtime/pinned.json"
python3 -B "$d/streams/clocks.py"
for file in bench/results/v0.9-linux-inline/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
