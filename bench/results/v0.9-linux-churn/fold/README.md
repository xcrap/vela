# N-body and the x86-64 row optimizer

We ran [self-hosted Vela `cede0ae`](https://github.com/xcrap/vela/commit/cede0ae1947480bd999550895cbf195c067ce91c), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74 running Linux x86-64. All nine native suites ran serially. Vela beat both rivals on **10 of 27 strict CPU workloads**. The strict performance gate failed. Vela had the lowest median on **10 of 41 elapsed workloads**.

## N-body

The previous [loop update](../README.md) paired independent operations, reused a length check across iterations and kept more values in registers. For eligible long loops, the follow-up x86-64 linker folds adjacent reads into arithmetic, broadcasts a shared scalar directly from memory and removes a false register dependency on square root. The processor and OS must support AVX2. The SSE2 fallback remains available. These changes preserve the program’s ten distance calculations per step, operation order and checks for either sign of zero.

The N-body median was 231.356 ms on the earlier Vela build, 178.808 ms after the loop changes and 175.558 ms with load folding. The final build took less time than the earlier build in 17 of 18 rounds (-24.1% change in median) and less than the loop build in 8 of 18 (-1.8%).

The [three-build experiment](versions.json) uses the `nbody` worker from each full report. We ran all six orders three times on one logical CPU. Each process reports the median of five passes over two million steps. All builds used the same inputs and had to match the reference checksum. A separate [trajectory check](../runtime/trajectory.py) compares the unoptimized and optimized energy and all 35 body words at seven points through the final step. All 252 words matched.

| Vela build | Median elapsed (ms) | Executable recorded in |
| --- | ---: | --- |
| [Earlier](https://github.com/xcrap/vela/commit/dadc86d2896a9be53ceafa82b24f49b98641b936) | 231.356 | [Previous suite](../../v0.9-linux-lifetimes/full.json) |
| [Counted loops](https://github.com/xcrap/vela/commit/2459f8c94c316d4ee1252eaa1f5e55ce139f8947) | 178.808 | [Loop suite](../full.json) |
| [Folded loads](https://github.com/xcrap/vela/commit/cede0ae1947480bd999550895cbf195c067ce91c) | 175.558 | [Follow-up suite](full.json) |

## Three languages on two schedules

The full run rotates all six orders of Vela, Rust and Blood. The [repeat](repeat.json) uses the same executables on one logical CPU and rotates all six orders twice. The timing unit is milliseconds. Shared host load varies between trials. Use the paired experiment above to compare Vela revisions.

| Workload | Vela | Rust | Blood | Vela pinned | Rust pinned | Blood pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `bitset_and` | 0.0564 | 0.1423 | 0.0865 | 0.0695 | 0.1024 | 0.1189 |
| `arena_alloc_20k` | 0.6164 | 0.6167 | 0.5489 | 0.7154 | 0.7451 | 0.5538 |
| `alloc_churn_mixed` | 49.6570 | 35.0665 | 44.1862 | 55.6936 | 37.9133 | 45.4791 |
| `nbody` | 198.1176 | 176.9552 | 124.4533 | 158.3583 | 155.3007 | 106.3866 |

## All nine suites

CPU counts show wins / inconclusive / losses. The elapsed row shows lower / equal / higher medians. The last column counts workloads that beat both rivals.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 8 / 5 / 0 | 7 / 6 / 0 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 2 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 5 / 0 | 1 / 5 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP GET](http.json) | 1 / 0 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 15 / 0 / 26 | 12 / 0 / 29 | 10/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../../README.md). Each time is a median in milliseconds using the CPU clock of that suite.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.7657 | 3.2556 | 3.3490 | win | win |
| `lcg` | 0.3036 | 0.8814 | 0.8477 | win | win |
| `remainder` | 5.9714 | 6.9859 | 6.8690 | inconclusive | inconclusive |
| `hailstone` | 2.3604 | 2.7925 | 2.4696 | inconclusive | inconclusive |
| `strings` | 0.8749 | 4.0128 | 2.7086 | win | win |
| `structs` | 5.2476 | 6.7474 | 6.2711 | win | inconclusive |
| `heap` | 1.5512 | 3.3785 | 3.3838 | win | win |
| `modules` | 0.0798 | 0.6833 | 0.7411 | win | win |
| `signed` | 3.0886 | 2.8753 | 3.0456 | inconclusive | inconclusive |
| `smooth` | 4.2748 | 4.1576 | 3.8128 | inconclusive | inconclusive |
| `window` | 3.5903 | 3.8632 | 3.5051 | inconclusive | inconclusive |
| `counts` | 2.7217 | 3.9067 | 4.6834 | win | win |
| `packets` | 0.9938 | 2.0042 | 1.8745 | win | win |
| `vec_sum_i64` | 2.4408 | 2.8393 | 2.5611 | inconclusive | inconclusive |
| `u64_to_str` | 76.7572 | 151.4097 | 68.3705 | win | inconclusive |
| `vec_index_write` | 0.0097 | 1.7718 | 3.2679 | win | win |
| `textstat` | 13.0539 | 10.4010 | 12.1178 | inconclusive | inconclusive |
| `ledger` | 8.5235 | 7.4852 | 8.3090 | inconclusive | inconclusive |
| `manifest` | 5.1539 | 5.5202 | 4.6749 | inconclusive | inconclusive |
| `balance` | 25.1439 | 28.3443 | 27.2176 | inconclusive | inconclusive |
| `tokens` | 1.0097 | 2.6473 | 2.3024 | win | win |
| `expenses` | 26.1160 | 25.7265 | 22.8390 | inconclusive | inconclusive |
| `tokens-large` | 14.8020 | 17.6525 | 14.6060 | inconclusive | inconclusive |
| `tcp` | 1.5970 | 3.4940 | 3.4400 | win | win |
| `fanout` | 17.4390 | 19.3510 | 23.7425 | inconclusive | inconclusive |
| `http` | 21.4130 | 26.8480 | 25.9980 | win | inconclusive |
| `http-patch` | 33.4555 | 39.0505 | 37.3505 | inconclusive | inconclusive |

## Elapsed results

These are descriptive medians with no pass threshold.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.2708 | 2.4988 | 2.6205 | lead | lead |
| `bytes_eq` | 0.8440 | 0.4594 | 0.6971 | behind | behind |
| `str_split_lines` | 1.4680 | 1.4944 | 2.4622 | lead | lead |
| `u64_to_str` | 70.8370 | 69.0965 | 60.0477 | behind | behind |
| `str_to_u64` | 3.8414 | 4.6432 | 2.5996 | lead | behind |
| `hex_encode` | 3.8350 | 0.4926 | 0.1646 | behind | behind |
| `hex_decode` | 1.6697 | 0.5823 | 0.3131 | behind | behind |
| `json_parse` | 10.9403 | 48.1166 | 11.7440 | lead | lead |
| `blake3_16mb` | 5.7191 | 7.2125 | 8.9239 | lead | lead |
| `arena_alloc_20k` | 0.6164 | 0.6167 | 0.5489 | lead | behind |
| `interner_100k` | 42.5580 | 40.5310 | 4.6048 | behind | behind |
| `bitset_and` | 0.0564 | 0.1423 | 0.0865 | lead | lead |
| `map_u64_lookup` | 1.0213 | 4.7504 | 2.0150 | lead | lead |
| `map_str_insert` | 36.3382 | 34.8084 | 8.0739 | behind | behind |
| `diff_10k` | 11.5128 | 8.8166 | 6.5622 | behind | behind |
| `str_push` | 6.7626 | 0.8401 | 0.8966 | behind | behind |
| `map_count_words` | 43.8359 | 16.4738 | 15.9013 | behind | behind |
| `vec_sort_str` | 14.2325 | 5.3228 | 3.3515 | behind | behind |
| `str_join` | 38.9127 | 28.0808 | 42.9350 | behind | lead |
| `vec_sort_u64` | 14.5914 | 9.3880 | 3.0176 | behind | behind |
| `bytes_push` | 20.8262 | 5.0929 | 3.1895 | behind | behind |
| `map_insert_u64` | 58.3193 | 162.0915 | 56.7454 | lead | behind |
| `vec_index_write` | 0.0414 | 1.3397 | 1.5243 | lead | lead |
| `vec_push_pop` | 8.4483 | 18.8685 | 5.2384 | lead | behind |
| `vec_push` | 5.9452 | 21.8637 | 4.2465 | lead | behind |
| `heapsort` | 633.8325 | 499.6544 | 301.3338 | behind | behind |
| `nbody` | 198.1176 | 176.9552 | 124.4533 | behind | behind |
| `particles` | 119.7286 | 626.8178 | 155.9455 | lead | lead |
| `hashmap` | 75.8498 | 37.4071 | 39.0371 | behind | behind |
| `ast_enum_fold` | 19.6275 | 7.9419 | 10.2554 | behind | behind |
| `closure_hof_chain` | 3.2045 | 2.0041 | 3.5371 | behind | lead |
| `fails_propagate` | 21.1426 | 8.4622 | 10.4537 | behind | behind |
| `service_dispatch` | 10.1091 | 10.7561 | 10.4145 | lead | lead |
| `alloc_churn_mixed` | 49.6570 | 35.0665 | 44.1862 | behind | behind |
| `nested_map_vec_mut` | 39.2509 | 18.9105 | 17.6640 | behind | behind |
| `bytes_find_any` | 28.0049 | 27.2917 | 19.7788 | behind | behind |
| `utf8_validate_16mb` | 1.4196 | 2.5242 | 1.5310 | lead | lead |
| `f64_parse_and_fmt` | 16.1528 | 13.7695 | 10.7294 | behind | behind |
| `wire_varint_codec` | 114.8251 | 24.7865 | 20.7764 | behind | behind |
| `zstd_decompress` | 18.1596 | 13.0929 | 10.9680 | behind | behind |
| `sha256_16mb` | 15.1682 | 13.6363 | 14.9324 | behind | behind |

## Reproduce

For the toolchain and native build instructions see the [benchmark guide](../../../README.md#native-linux-x86-64) and [full suite](../../../upstream/full/README.md). Run each suite serially. The [21 public comparisons](../README.md#other-comparisons) and the packet and allocation diagnostics were collected on `2459f8c` before the final x86-64 change. No throughput test was run under emulation.

```sh
d=bench/results/v0.9-linux-churn/fold
for suite in kernels apps full upstream tokens-large tcp fanout http structured
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/../runtime/repeat.py" --full "$d/full.json" --report "$d/repeat.json"
python3 -B "$d/versions.py"
python3 -B "$d/../runtime/trajectory.py"
```

To collect new three-build data, use the [worker build instructions](../runtime/README.md#reproduce) for each revision in the table. Supply `--run PREVIOUS COUNTED FOLDED --report NEW.json` to `versions.py`. Each directory must contain the matching `vx` executable. For a new three-language repeat, supply `--run DIR` with all three binaries (`vx`, `rs`, `bvr`) to `repeat.py` and use a fresh output path.
