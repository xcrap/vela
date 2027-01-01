# Mixed allocation, N-body and JSON

We ran [self-hosted Vela `8d93a88`](https://github.com/xcrap/vela/commit/8d93a889eb40185ae48b6c4acc7e2d472a7f9dfa), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74 running Linux x86-64. All nine native suites ran serially. Vela beat both rivals on **13 of 27 strict CPU workloads**. The strict performance gate failed. Vela had the lowest median on **10 of 41 elapsed workloads**. The [public comparisons](public/README.md) cover another seven categories, including three Wasm size comparisons.

The [previous run](../speed/README.md) recorded 9 strict wins and 8 elapsed leads. Other processes on the host can change the ranking, especially for close results. We alternated the two builds on one CPU to isolate the effect of this round.

We measured the compiler at `8d93a88` before integrating the independent Web and UI updates from [`136ea7d`](https://github.com/xcrap/vela/commit/136ea7df834d9112993de566b74b485e49503962). The integration left the compiler, JSON sources and benchmark programs unchanged.

## Two Vela builds

We alternated [`da2a67f`](https://github.com/xcrap/vela/commit/da2a67fde261fc32cf46f2562a6448787a24db4f) and [`8d93a88`](https://github.com/xcrap/vela/commit/8d93a889eb40185ae48b6c4acc7e2d472a7f9dfa) for twelve [pairs](paired.json) on one logical CPU. Each process reported the median elapsed time of five passes. The change column compares the two medians. Negative values mean less time. The final column counts pairs in which the new build ran faster.

| Workload | Before (ms) | After (ms) | Change | Quicker pairs |
| --- | ---: | ---: | ---: | ---: |
| Mixed allocations | 52.797 | 52.246 | -1.0% | 7/12 |
| N-body | 144.945 | 132.786 | -8.4% | 10/12 |
| JSON events | 9.679 | 8.926 | -7.8% | 9/12 |

The new build was quicker on N-body in 10 of 12 pairs and on JSON events in 9. Mixed allocation improved by 1.0% and was quicker in 7 pairs, a small and inconsistent change. On both three-language schedules, Vela finished ahead of Rust and behind Blood for N-body and JSON events. Mixed allocation trailed both.

### What changed

- **Mixed allocations**. The Linux x86-64 linker can fill a new word or byte vector directly when its capacity matches a checked push loop. Two consecutive word pushes can also initialize a new two-word vector. The allocator clears spare bytes and keeps the same block size. Unmatched capacities, overlapping storage and allocation misses go through the ordinary path.
- **N-body**. On x86-64 with AVX-512F, AVX-512VL and the required OS register state, the linker can pack two independent square roots and divisions into 128-bit operations. It keeps the order of the sums and the ten interactions per step. If either divisor is zero, the original code handles the checks in order. Other CPUs keep the existing paths. The [state check](../runtime/trajectory.py) matched all 252 words across seven snapshots through two million steps.
- **Decimal parsing and JSON**. The decimal converter uses the fact that powers of five are odd to avoid unnecessary tie checks. It handles exact ties separately and falls back to full division near a change in spacing. The x86-64 reader checks up to four integer digits with one bounded load. Leading zeros, short inputs and exponents keep their original handling. The JSON events workload below differs from the [three full JSON documents and two decimal inputs](public/README.md).

### Ten optimization rounds

Each column follows one independent line of work. The table lists experiments, including alternatives we discarded. The measurements in this report cover the three changes above together.

| Round | Vector initialization | Floating-point loops | Decimal and JSON parsing |
| ---: | --- | --- | --- |
| 1 | Initialize two pushed words | Forward retained loads | Bound midpoint correction |
| 2 | Fill counted ranges | Compare raw magnitudes | Load complete 16-digit blocks |
| 3 | Combine extent checks | Move independent arithmetic earlier | Parse long fractions with SSE2 |
| 4 | Omit unused state writes | Reuse temporary registers | Replace overlapping reads with shifts |
| 5 | Write padded byte groups | Combine forwarding and paired roots | Handle odd denominators separately |
| 6 | Start products at zero | Combine lane masks | Scan short integer prefixes |
| 7 | Pack stack headers | Reduce pairs horizontally | Consume partial groups from a word |
| 8 | Reuse the stack address | Combine reductions and forwarding | Reuse the first non-digit |
| 9 | Compute a constant bin index | Check both signed zeros as integers | Simplify long-tail correction |
| 10 | Guard the stack and restore call state | Remove unchanged stores | Split 17–19 digits into a prefix and block |

The final paths retain exact rounding and the original floating-point reduction order. We kept the capacity and overlap guards even where a less restrictive prototype ran faster.

## Whole-process CPU time

The [same pairs](paired.json) also record the child process’s user and system CPU time. These medians include startup, input preparation, all five passes and shutdown. A smaller value means the process used less CPU time overall. This is a separate measurement from the strict kernel tests.

| Workload | Before (ms) | After (ms) | Change | Lower CPU time |
| --- | ---: | ---: | ---: | ---: |
| `alloc_churn_mixed` | 289.221 | 273.072 | -5.6% | 8/12 |
| `nbody` | 729.205 | 692.980 | -5.0% | 8/12 |
| `json_parse` | 70.603 | 70.316 | -0.4% | 8/12 |

## Three languages on two schedules

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU, rotating the orders twice. Times are median milliseconds. The two schedules can disagree on a shared host. For changes between compiler revisions use the paired data above.

| Workload | Vela | Rust | Blood | Vela pinned | Rust pinned | Blood pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `alloc_churn_mixed` | 54.2300 | 41.3652 | 43.8033 | 57.9267 | 34.2442 | 40.1266 |
| `nbody` | 143.9735 | 155.6741 | 115.5695 | 137.6524 | 152.1739 | 118.6620 |
| `json_parse` | 8.7159 | 40.3388 | 6.1492 | 8.1275 | 33.3408 | 6.0003 |

## All nine suites

CPU counts show wins / inconclusive / losses. The elapsed row shows lower / equal / higher medians. The last column counts workloads that beat both rivals.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 9 / 3 / 1 | 9 / 4 / 0 | 9/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 2 / 2 / 2 | 2 / 3 / 1 | 2/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 18 / 0 / 23 | 12 / 0 / 29 | 10/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../../README.md). Each time is a median in milliseconds using the CPU clock of that suite.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.8071 | 3.1755 | 3.4218 | win | win |
| `lcg` | 0.2826 | 0.8042 | 0.8202 | win | win |
| `remainder` | 5.9474 | 7.6071 | 7.5931 | win | win |
| `hailstone` | 3.0263 | 2.4579 | 2.5854 | loss | inconclusive |
| `strings` | 0.8973 | 4.3032 | 2.8201 | win | win |
| `structs` | 4.9316 | 6.2108 | 6.9324 | win | win |
| `heap` | 1.4923 | 2.9830 | 3.3743 | win | win |
| `modules` | 0.0795 | 0.6924 | 0.6966 | win | win |
| `signed` | 2.6859 | 2.7606 | 2.6207 | inconclusive | inconclusive |
| `smooth` | 3.6703 | 3.4931 | 3.5385 | inconclusive | inconclusive |
| `window` | 3.4898 | 3.4002 | 3.1751 | inconclusive | inconclusive |
| `counts` | 2.9734 | 4.1752 | 5.1953 | win | win |
| `packets` | 1.0322 | 1.9341 | 2.1750 | win | win |
| `vec_sum_i64` | 2.8808 | 3.0017 | 3.2313 | inconclusive | inconclusive |
| `u64_to_str` | 68.5552 | 160.6226 | 68.3585 | win | inconclusive |
| `vec_index_write` | 0.0087 | 1.7514 | 3.7421 | win | win |
| `textstat` | 10.8791 | 8.8050 | 11.0191 | loss | inconclusive |
| `ledger` | 8.5401 | 7.3045 | 8.0219 | loss | loss |
| `manifest` | 4.1436 | 5.2992 | 5.4990 | win | win |
| `balance` | 23.3619 | 27.3673 | 28.1695 | inconclusive | inconclusive |
| `tokens` | 0.7215 | 1.7217 | 1.5255 | win | win |
| `expenses` | 23.9333 | 21.7891 | 21.0408 | inconclusive | inconclusive |
| `tokens-large` | 17.3945 | 20.6700 | 17.4385 | inconclusive | inconclusive |
| `tcp` | 1.1045 | 2.6500 | 2.5395 | win | win |
| `fanout` | 16.0455 | 20.5045 | 23.8325 | inconclusive | win |
| `http` | 25.3100 | 26.9155 | 26.7650 | inconclusive | inconclusive |
| `http-patch` | 29.9480 | 35.0970 | 30.0260 | inconclusive | inconclusive |

## Elapsed results

These are descriptive medians with no pass threshold.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.1973 | 2.6378 | 2.5564 | lead | lead |
| `bytes_eq` | 1.1950 | 0.7340 | 1.0029 | behind | behind |
| `str_split_lines` | 1.1920 | 1.5425 | 1.8448 | lead | lead |
| `u64_to_str` | 61.9949 | 60.0506 | 69.9569 | behind | lead |
| `str_to_u64` | 2.9105 | 3.7503 | 1.8909 | lead | behind |
| `hex_encode` | 5.2948 | 0.4114 | 0.2008 | behind | behind |
| `hex_decode` | 1.4998 | 0.6083 | 0.3973 | behind | behind |
| `json_parse` | 8.7159 | 40.3388 | 6.1492 | lead | behind |
| `blake3_16mb` | 6.3261 | 5.2814 | 7.9351 | behind | lead |
| `arena_alloc_20k` | 0.5611 | 0.5897 | 0.6232 | lead | lead |
| `interner_100k` | 32.2967 | 22.9299 | 2.9211 | behind | behind |
| `bitset_and` | 0.0681 | 0.1673 | 0.1249 | lead | lead |
| `map_u64_lookup` | 0.7082 | 2.4823 | 1.2879 | lead | lead |
| `map_str_insert` | 40.7973 | 30.8819 | 9.2213 | behind | behind |
| `diff_10k` | 15.2100 | 10.4423 | 7.6408 | behind | behind |
| `str_push` | 8.4840 | 0.7194 | 1.1002 | behind | behind |
| `map_count_words` | 41.2737 | 16.1280 | 15.7817 | behind | behind |
| `vec_sort_str` | 15.4038 | 4.8692 | 3.2400 | behind | behind |
| `str_join` | 32.1686 | 24.5678 | 23.4187 | behind | behind |
| `vec_sort_u64` | 8.2965 | 4.8319 | 1.4753 | behind | behind |
| `bytes_push` | 6.2351 | 3.5182 | 2.4394 | behind | behind |
| `map_insert_u64` | 49.9898 | 152.7904 | 49.7483 | lead | behind |
| `vec_index_write` | 0.0257 | 1.3084 | 1.4291 | lead | lead |
| `vec_push_pop` | 5.2767 | 16.9518 | 4.4907 | lead | behind |
| `vec_push` | 4.3335 | 17.8220 | 3.6699 | lead | behind |
| `heapsort` | 325.9958 | 500.4885 | 309.9806 | lead | behind |
| `nbody` | 143.9735 | 155.6741 | 115.5695 | lead | behind |
| `particles` | 118.1576 | 629.7393 | 150.6843 | lead | lead |
| `hashmap` | 64.2997 | 34.6993 | 37.4879 | behind | behind |
| `ast_enum_fold` | 17.9075 | 6.6956 | 12.0134 | behind | behind |
| `closure_hof_chain` | 2.5253 | 1.7005 | 1.7967 | behind | behind |
| `fails_propagate` | 23.1724 | 6.3151 | 8.7233 | behind | behind |
| `service_dispatch` | 10.6368 | 12.2679 | 11.1058 | lead | lead |
| `alloc_churn_mixed` | 54.2300 | 41.3652 | 43.8033 | behind | behind |
| `nested_map_vec_mut` | 40.2899 | 18.0829 | 14.1016 | behind | behind |
| `bytes_find_any` | 19.9008 | 20.2940 | 17.3811 | lead | behind |
| `utf8_validate_16mb` | 1.2319 | 1.7059 | 1.6184 | lead | lead |
| `f64_parse_and_fmt` | 20.9334 | 17.7398 | 14.0369 | behind | behind |
| `wire_varint_codec` | 168.6881 | 47.7660 | 26.1430 | behind | behind |
| `zstd_decompress` | 21.4751 | 18.3866 | 13.6997 | behind | behind |
| `sha256_16mb` | 17.7846 | 19.0074 | 19.3100 | lead | lead |

## Reproduce

See the [native Linux instructions](../../../README.md#native-linux-x86-64) and [full suite](../../../upstream/full/README.md). Run each suite serially. Replay the recorded data from the workspace root.

```sh
d=bench/results/v0.9-linux-churn/arrays
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
python3 -B "$d/../runtime/trajectory.py"
```

To collect new paired data, use the [worker build instructions](../runtime/README.md#reproduce) for the two revisions. Place the matching `rs` and `bvr` executables alongside the second `vx` worker. Run `python3 -B "$d/check.py" --run BEFORE AFTER --output NEW_DIRECTORY`. The script checks the hashes against the [previous](../speed/full.json) and [current](full.json) reports.
