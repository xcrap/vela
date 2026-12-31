# Tree walks, floating-point loops and allocation

We ran [self-hosted Vela `da2a67f`](https://github.com/xcrap/vela/commit/da2a67fde261fc32cf46f2562a6448787a24db4f), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74 running Linux x86-64. All nine native suites ran serially. Vela beat both rivals on **9 of 27 strict CPU workloads**. The strict performance gate failed. Vela had the lowest median on **8 of 41 elapsed workloads**. The [public comparisons](public/README.md) cover another seven categories, including three Wasm size comparisons.

The [previous run](../fold/README.md) recorded 10 strict wins and 10 elapsed leads. Tokens still beat Rust on the CPU test but no longer had a repeatable lead over Blood. In the elapsed run Vela gained a lead on `sha256_16mb` and lost the lead on `vec_sum_i64`, `service_dispatch` and `utf8_validate_16mb`. Those separate runs cannot isolate the effect of this compiler change.

## Two Vela builds

We alternated [`cede0ae`](https://github.com/xcrap/vela/commit/cede0ae1947480bd999550895cbf195c067ce91c) and [`da2a67f`](https://github.com/xcrap/vela/commit/da2a67fde261fc32cf46f2562a6448787a24db4f) for twelve [pairs](paired.json) on one logical CPU. Each process reported the median elapsed time of five passes. The change column compares the two medians. Negative values mean less time. The final column counts pairs in which the new build ran faster.

| Workload | Before (ms) | After (ms) | Change | Quicker pairs |
| --- | ---: | ---: | ---: | ---: |
| Heapsort | 643.369 | 327.201 | -49.1% | 12/12 |
| N-body | 175.599 | 160.624 | -8.5% | 8/12 |
| Mixed allocations | 60.631 | 54.631 | -9.9% | 8/12 |

Heapsort improved in every pair. The other two medians fell, with more variation between pairs. Vela beat Rust on heapsort with both schedules, while Blood remained faster. The N-body lead over Rust was under 1% in the full run and reversed on one CPU. Mixed allocation trailed both rivals on both schedules.

- **Heapsort.** The x86-64 linker recognizes a checked tree walk that selects between adjacent children. It proves the range of the child pair and the destination before entering the loop. For binary trees, a prefetch instruction requests a cache line that may contain a descendant. The address stays in the array. Other loops keep the original checks.
- **N-body.** On hosts with AVX-512F, AVX-512VL and the required OS register state, long floating-point loops can keep disjoint rows in extra 128-bit registers. The code finishes one ordinary iteration before retaining values. It writes them back on normal exit and before a failed check. The order of arithmetic, ten interactions per step and both signs of zero are unchanged. AVX2 and SSE2 paths remain available. The [state check](../runtime/trajectory.py) matched all 252 words across seven snapshots through two million steps.
- **Mixed allocations.** The collector can fill four entries in its private index together. Later blocks replace provisional entries before scanning. The linker checks the arena and index layout, the trap path and the end of the table. The last entries use the original tail loop. This does not change block sizes or the collection threshold.

## Whole-process CPU time

The [same pairs](paired.json) also record the child process’s user and system CPU time. These medians include startup, input preparation, all five passes and shutdown. A smaller value means the process used less CPU time overall. This is a separate measurement from the strict kernel tests.

| Workload | Before (ms) | After (ms) | Change | Lower CPU time |
| --- | ---: | ---: | ---: | ---: |
| `heapsort` | 3383.939 | 1694.839 | -49.9% | 12/12 |
| `nbody` | 880.300 | 806.964 | -8.3% | 10/12 |
| `alloc_churn_mixed` | 322.442 | 287.994 | -10.7% | 9/12 |

## Three languages on two schedules

The full run rotates all six orders once. The [repeat](repeat.json) uses the same three binaries on one logical CPU, rotating the orders twice. Times are median milliseconds. The two schedules can disagree on a shared host. For changes between compiler revisions use the paired data above.

| Workload | Vela | Rust | Blood | Vela pinned | Rust pinned | Blood pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `heapsort` | 353.6002 | 580.1749 | 272.3751 | 306.5470 | 402.8012 | 264.0745 |
| `nbody` | 152.1200 | 152.8234 | 110.4845 | 168.9666 | 164.4507 | 119.0519 |
| `alloc_churn_mixed` | 57.8236 | 34.9069 | 36.6450 | 62.1585 | 36.2350 | 42.7784 |

## All nine suites

CPU counts show wins / inconclusive / losses. The elapsed row shows lower / equal / higher medians. The last column counts workloads that beat both rivals.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 8 / 5 / 0 | 7 / 6 / 0 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 0 / 6 / 0 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 16 / 0 / 25 | 10 / 0 / 31 | 8/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../../README.md). Each time is a median in milliseconds using the CPU clock of that suite.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.8598 | 3.1204 | 3.3077 | win | win |
| `lcg` | 0.2804 | 0.7970 | 0.8363 | win | win |
| `remainder` | 5.9972 | 7.0723 | 7.3410 | inconclusive | inconclusive |
| `hailstone` | 2.8266 | 2.5884 | 2.6040 | inconclusive | inconclusive |
| `strings` | 0.9620 | 4.3238 | 3.0381 | win | win |
| `structs` | 5.1699 | 7.0280 | 6.2081 | win | inconclusive |
| `heap` | 1.2981 | 3.2529 | 3.2989 | win | win |
| `modules` | 0.0795 | 0.6563 | 0.7589 | win | win |
| `signed` | 2.8554 | 2.8069 | 2.9617 | inconclusive | inconclusive |
| `smooth` | 4.0371 | 3.9007 | 3.8735 | inconclusive | inconclusive |
| `window` | 3.5549 | 3.0633 | 3.2897 | inconclusive | inconclusive |
| `counts` | 2.6775 | 4.0913 | 4.6772 | win | win |
| `packets` | 1.0627 | 2.1706 | 1.9289 | win | win |
| `vec_sum_i64` | 3.0286 | 2.7931 | 2.9004 | inconclusive | inconclusive |
| `u64_to_str` | 65.5361 | 141.2424 | 66.4196 | win | inconclusive |
| `vec_index_write` | 0.0068 | 1.5414 | 3.5378 | win | win |
| `textstat` | 14.2588 | 10.5213 | 14.9821 | inconclusive | inconclusive |
| `ledger` | 8.8526 | 8.2648 | 8.2507 | inconclusive | inconclusive |
| `manifest` | 4.1108 | 5.2990 | 4.6602 | inconclusive | inconclusive |
| `balance` | 27.6581 | 32.5949 | 32.4354 | inconclusive | inconclusive |
| `tokens` | 1.4745 | 2.5516 | 2.0993 | win | inconclusive |
| `expenses` | 26.4251 | 24.4603 | 25.5497 | inconclusive | inconclusive |
| `tokens-large` | 20.4830 | 22.5245 | 21.8005 | inconclusive | inconclusive |
| `tcp` | 1.9205 | 3.9070 | 4.5680 | win | win |
| `fanout` | 16.4500 | 21.5170 | 27.2315 | inconclusive | win |
| `http` | 21.3780 | 23.2080 | 27.0670 | inconclusive | win |
| `http-patch` | 33.7885 | 35.6135 | 37.7815 | inconclusive | inconclusive |

## Elapsed results

These are descriptive medians with no pass threshold.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.3902 | 2.0444 | 3.0980 | behind | lead |
| `bytes_eq` | 0.7120 | 0.8603 | 0.7058 | lead | behind |
| `str_split_lines` | 1.2484 | 2.0968 | 2.5734 | lead | lead |
| `u64_to_str` | 92.2145 | 74.8364 | 71.3320 | behind | behind |
| `str_to_u64` | 4.0643 | 4.1065 | 2.3038 | lead | behind |
| `hex_encode` | 2.0124 | 0.3760 | 0.2057 | behind | behind |
| `hex_decode` | 1.9846 | 0.5614 | 0.3424 | behind | behind |
| `json_parse` | 8.4436 | 40.5034 | 9.1509 | lead | lead |
| `blake3_16mb` | 5.3507 | 7.4167 | 10.3842 | lead | lead |
| `arena_alloc_20k` | 0.6628 | 0.5548 | 0.6923 | behind | lead |
| `interner_100k` | 30.6671 | 23.5264 | 3.6240 | behind | behind |
| `bitset_and` | 0.0533 | 0.1580 | 0.1132 | lead | lead |
| `map_u64_lookup` | 0.8496 | 5.0588 | 1.8442 | lead | lead |
| `map_str_insert` | 31.4142 | 29.8511 | 5.8354 | behind | behind |
| `diff_10k` | 14.2033 | 8.6494 | 7.8177 | behind | behind |
| `str_push` | 6.6957 | 0.9199 | 1.2391 | behind | behind |
| `map_count_words` | 47.4755 | 16.4250 | 17.0480 | behind | behind |
| `vec_sort_str` | 15.1488 | 5.3499 | 4.2894 | behind | behind |
| `str_join` | 32.6180 | 28.6808 | 30.9160 | behind | behind |
| `vec_sort_u64` | 8.3021 | 4.1024 | 2.3184 | behind | behind |
| `bytes_push` | 20.0147 | 4.9999 | 2.8544 | behind | behind |
| `map_insert_u64` | 58.5928 | 195.3409 | 52.6491 | lead | behind |
| `vec_index_write` | 0.0143 | 1.4091 | 1.6985 | lead | lead |
| `vec_push_pop` | 6.5229 | 23.9322 | 5.4956 | lead | behind |
| `vec_push` | 6.1294 | 21.8184 | 3.8775 | lead | behind |
| `heapsort` | 353.6002 | 580.1749 | 272.3751 | lead | behind |
| `nbody` | 152.1200 | 152.8234 | 110.4845 | lead | behind |
| `particles` | 128.4729 | 685.0869 | 163.5384 | lead | lead |
| `hashmap` | 80.3304 | 41.8932 | 47.7295 | behind | behind |
| `ast_enum_fold` | 20.2307 | 8.4711 | 10.4100 | behind | behind |
| `closure_hof_chain` | 2.8277 | 2.1439 | 2.1021 | behind | behind |
| `fails_propagate` | 17.7121 | 6.5180 | 6.5827 | behind | behind |
| `service_dispatch` | 11.1131 | 12.7296 | 10.9407 | lead | behind |
| `alloc_churn_mixed` | 57.8236 | 34.9069 | 36.6450 | behind | behind |
| `nested_map_vec_mut` | 44.8429 | 16.8367 | 13.8158 | behind | behind |
| `bytes_find_any` | 21.2962 | 21.2861 | 16.3864 | behind | behind |
| `utf8_validate_16mb` | 1.3281 | 1.0791 | 1.0416 | behind | behind |
| `f64_parse_and_fmt` | 9.2386 | 8.9833 | 6.7895 | behind | behind |
| `wire_varint_codec` | 108.9979 | 22.0600 | 17.1164 | behind | behind |
| `zstd_decompress` | 14.9347 | 8.6869 | 9.5352 | behind | behind |
| `sha256_16mb` | 14.7329 | 14.8825 | 15.6481 | lead | lead |

## Reproduce

See the [native Linux instructions](../../../README.md#native-linux-x86-64) and [full suite](../../../upstream/full/README.md). Run each suite serially. Replay the recorded data from the workspace root.

```sh
d=bench/results/v0.9-linux-churn/speed
for suite in kernels upstream apps tokens-large tcp fanout http structured full
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/check.py"
python3 -B "$d/../runtime/trajectory.py"
```

To collect new paired data, use the [worker build instructions](../runtime/README.md#reproduce) for the two revisions. Place the matching `rs` and `bvr` executables alongside the second `vx` worker. Run `python3 -B "$d/check.py" --run BEFORE AFTER --output NEW_DIRECTORY`. The script checks the hashes against the [previous](../fold/full.json) and [current](full.json) reports.
