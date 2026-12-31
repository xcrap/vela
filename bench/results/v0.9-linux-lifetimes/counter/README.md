# Checked histogram loops and packet reuse

The [self-hosted compiler `3d3ed28`](https://github.com/xcrap/vela/commit/3d3ed28c9529d68be3681def5d47731d2802c5c6) beat Rust 1.101.0 and Blood 0.0.24 on **10 of 27 strict CPU workloads**. The gate failed. In a separate elapsed-time run it had the lowest median on **9 of 41 workloads**. We ran all nine suites serially on a shared AMD EPYC 9V74 running Linux x86-64.

The [first run](../README.md) exposed a regression in the heap workload. Changes to byte buffer cleanup shifted register allocation. Some loops now increment a temporary register and copy it to a counter. The x86-64 linker recognizes this form and can update four histogram entries in order when the bounds and register checks pass. The last iteration still executes the scalar operations, preserving the counter and flags. No workload, input, check or threshold changed.

Heap took 4.503 ms in the first run and 1.494 ms in this run. Separate runs can differ with machine load. The [21 comparisons](../README.md#other-comparisons) and [96-pair arena test](../runtime/README.md#arena-allocation-over-96-pairs) used the first build. We repeated all nine native suites, resident packets, the mixed batches and the pinned kernel run after the correction.

Packets and heap beat both rivals in the main run and again on one CPU. Across the 27 CPU workloads, 16 comparisons remained unsettled against at least one rival without a confirmed loss. Rust beat Vela on textstat. N-body and mixed allocation took longer than both rivals in the 41-workload run.

After integrating the [UI and platform changes](https://github.com/xcrap/vela/commit/df9de9f22ade3c8898bf6dd6701c1e4035909b1d), we rebuilt the kernel object and the executable for the 41 workloads. They matched the files measured here byte for byte. The original and corrected builds also produced the same 41-workload executable. Differences between those two elapsed runs reflect run-to-run variation.

## Summary

The first eight rows count wins, inconclusive results and losses. A win requires a repeatable CPU advantage of at least 3%. The final row counts lower, equal and higher elapsed medians. A lead over both requires the two results to occur on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 7 / 6 / 0 | 8 / 5 / 0 | 7/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 2 / 1 / 0 | 1/3 |
| [Applications](apps.json) | 1 / 4 / 1 | 2 / 4 / 0 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 13 / 0 / 28 | 13 / 0 / 28 | 9/41 |

## Mixed packets

For two calls after the heavy mix, packet CPU time per call changed from 6.926 to 1.162 ms. Vela used less CPU time for packets in 22 of 24 pairs. Median minor faults during the batch went from 514 to 0. Including the preceding work, median CPU time per batch changed from 68.38 to 60.62 ms.

Two long-lived workers compared [Vela `1d1dc25`](../../v0.9-linux-locality/README.md) and `3d3ed28` using the [same test](../runtime/interleaved.py). The light mix builds strings and counts keys. The heavy mix repeats both and adds histograms and rolling windows. Each row has 24 pairs after warm-up. The workers alternate order and check each answer against the C reference. Packet times use thread CPU milliseconds per call. Faults cover only the packet batch. Total time includes the preceding work, in CPU milliseconds for the whole batch. [Raw pairs](interleaved.json)

| Calls | Mix | Before | After | Faster pairs | Faults before | Faults after | Total before | Total after |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | None | 1.2930 | 1.2786 | 14 | 0.0 | 0.0 | 1.2959 | 1.2818 |
| 1 | Light | 1.2144 | 1.1297 | 14 | 0.0 | 0.0 | 5.3409 | 4.7131 |
| 1 | Heavy | 7.2004 | 1.1656 | 21 | 257.0 | 0.0 | 68.1533 | 53.3627 |
| 2 | None | 1.0485 | 0.9559 | 10 | 0.0 | 0.0 | 2.1014 | 1.9145 |
| 2 | Light | 1.3412 | 1.2917 | 15 | 0.0 | 0.0 | 9.2766 | 6.9257 |
| 2 | Heavy | 6.9255 | 1.1619 | 22 | 514.0 | 0.0 | 68.3807 | 60.6227 |
| 7 | None | 1.0319 | 1.0861 | 11 | 0.0 | 0.0 | 7.2266 | 7.6063 |
| 7 | Light | 1.4121 | 1.1655 | 15 | 0.0 | 0.0 | 14.0774 | 12.0285 |
| 7 | Heavy | 3.7143 | 1.0497 | 23 | 1799.0 | 0.0 | 82.3349 | 55.0382 |

In [isolation](packets.json), the median changed from 0.9725 to 1.0784 ms per call. The newer build used less time in 34 of 96 pairs across four sessions. Each session had one warm-up per worker and each measured sample averaged three calls.

## Strict CPU results

The kernel tests use thread CPU time. The app tests count process CPU time, including startup. The [measurement guide](https://xcrap.github.io/vela/docs/measurements.html#linux-09) describes the suites.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9280 | 3.5343 | 3.7958 | win | win |
| `lcg` | 0.3580 | 0.9187 | 1.0255 | win | win |
| `remainder` | 6.0823 | 7.5557 | 7.5130 | inconclusive | inconclusive |
| `hailstone` | 2.6625 | 2.7467 | 2.8758 | inconclusive | inconclusive |
| `strings` | 0.9988 | 4.2468 | 2.7780 | win | win |
| `structs` | 5.0476 | 7.1597 | 6.2220 | inconclusive | win |
| `heap` | 1.4942 | 3.5258 | 3.3010 | win | win |
| `modules` | 0.0777 | 0.7435 | 0.6965 | win | win |
| `signed` | 3.2520 | 3.1336 | 2.9362 | inconclusive | inconclusive |
| `smooth` | 4.2929 | 4.2345 | 4.1088 | inconclusive | inconclusive |
| `window` | 3.6641 | 3.8121 | 3.5547 | inconclusive | inconclusive |
| `counts` | 2.6475 | 4.3005 | 4.7765 | win | win |
| `packets` | 1.0541 | 2.1189 | 2.1697 | win | win |
| `vec_sum_i64` | 2.0443 | 2.3076 | 2.4234 | inconclusive | win |
| `u64_to_str` | 73.5625 | 177.7950 | 77.8193 | win | inconclusive |
| `vec_index_write` | 0.0076 | 2.0099 | 3.6728 | win | win |
| `textstat` | 10.6952 | 8.3363 | 10.5993 | loss | inconclusive |
| `ledger` | 10.0639 | 9.1981 | 9.0273 | inconclusive | inconclusive |
| `manifest` | 3.8000 | 4.6280 | 5.1055 | inconclusive | inconclusive |
| `balance` | 30.1773 | 31.2370 | 35.8060 | inconclusive | win |
| `tokens` | 0.7752 | 1.8341 | 1.6167 | win | win |
| `expenses` | 29.8705 | 30.4447 | 26.3460 | inconclusive | inconclusive |
| `tokens-large` | 20.3655 | 21.3620 | 18.4920 | inconclusive | inconclusive |
| `tcp` | 1.4405 | 2.6875 | 2.7430 | win | win |
| `fanout` | 12.7605 | 13.5915 | 18.1400 | inconclusive | win |
| `http` | 20.9060 | 27.0470 | 22.7285 | inconclusive | inconclusive |
| `http-patch` | 29.5950 | 33.5250 | 32.6760 | inconclusive | inconclusive |

## Elapsed results

Each median describes one run. The [full benchmark guide](../../../upstream/full/README.md) explains the workload definitions, including shared providers. The compiler eliminates overwritten stores in `vec_index_write`. The program performs only the last 4,096 of four million writes.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.2235 | 2.2189 | 3.9378 | behind | lead |
| `bytes_eq` | 0.9403 | 0.6180 | 1.0055 | behind | lead |
| `str_split_lines` | 1.1284 | 1.5664 | 1.6127 | lead | lead |
| `u64_to_str` | 68.3941 | 74.8593 | 73.4842 | lead | lead |
| `str_to_u64` | 5.0027 | 4.9914 | 2.8893 | behind | behind |
| `hex_encode` | 3.4827 | 0.7504 | 0.3162 | behind | behind |
| `hex_decode` | 2.6667 | 0.6484 | 0.3765 | behind | behind |
| `json_parse` | 9.6843 | 34.6467 | 9.2436 | lead | behind |
| `blake3_16mb` | 5.7952 | 5.6089 | 8.6808 | behind | lead |
| `arena_alloc_20k` | 0.7529 | 0.7489 | 0.8089 | behind | lead |
| `interner_100k` | 38.5040 | 15.5797 | 2.2910 | behind | behind |
| `bitset_and` | 0.0721 | 0.1024 | 0.1239 | lead | lead |
| `map_u64_lookup` | 1.0400 | 3.5062 | 1.1945 | lead | lead |
| `map_str_insert` | 34.9294 | 24.2745 | 6.9980 | behind | behind |
| `diff_10k` | 18.8340 | 10.2652 | 10.8015 | behind | behind |
| `str_push` | 8.3556 | 1.1719 | 1.2400 | behind | behind |
| `map_count_words` | 47.3316 | 19.9091 | 16.8843 | behind | behind |
| `vec_sort_str` | 17.9690 | 5.8009 | 4.1324 | behind | behind |
| `str_join` | 38.8108 | 27.4018 | 30.4366 | behind | behind |
| `vec_sort_u64` | 10.4100 | 5.0647 | 1.5282 | behind | behind |
| `bytes_push` | 8.0218 | 4.0160 | 2.3638 | behind | behind |
| `map_insert_u64` | 47.9307 | 192.9254 | 53.6451 | lead | lead |
| `vec_index_write` | 0.0639 | 1.5026 | 1.4814 | lead | lead |
| `vec_push_pop` | 23.6434 | 23.8541 | 6.0022 | lead | behind |
| `vec_push` | 15.3660 | 19.5152 | 4.4479 | lead | behind |
| `heapsort` | 746.9153 | 584.7360 | 301.2847 | behind | behind |
| `nbody` | 232.8260 | 187.3195 | 123.8310 | behind | behind |
| `particles` | 128.5384 | 696.6716 | 156.3025 | lead | lead |
| `hashmap` | 72.1423 | 38.3510 | 39.2183 | behind | behind |
| `ast_enum_fold` | 22.0043 | 5.6383 | 8.7668 | behind | behind |
| `closure_hof_chain` | 2.3580 | 1.7405 | 2.0127 | behind | behind |
| `fails_propagate` | 20.5586 | 7.8069 | 6.8069 | behind | behind |
| `service_dispatch` | 12.6268 | 13.3367 | 12.9338 | lead | lead |
| `alloc_churn_mixed` | 77.3157 | 44.3669 | 46.1150 | behind | behind |
| `nested_map_vec_mut` | 48.6658 | 20.9521 | 16.9733 | behind | behind |
| `bytes_find_any` | 25.0185 | 24.1825 | 18.1060 | behind | behind |
| `utf8_validate_16mb` | 1.1474 | 1.1641 | 1.4834 | lead | lead |
| `f64_parse_and_fmt` | 12.3117 | 10.6313 | 7.5565 | behind | behind |
| `wire_varint_codec` | 101.6204 | 19.9137 | 18.7590 | behind | behind |
| `zstd_decompress` | 14.1147 | 9.1550 | 5.6752 | behind | behind |
| `sha256_16mb` | 15.9351 | 16.7437 | 15.4192 | lead | behind |

## Kernel repeat on one CPU

This [repeat](one.json) on logical CPU 0 has separate samples. The main score uses the original affinity.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.945 | 3.417 | 3.397 | win | win |
| `lcg` | 0.315 | 0.841 | 0.791 | win | win |
| `remainder` | 6.147 | 7.322 | 7.423 | win | inconclusive |
| `hailstone` | 2.973 | 2.536 | 2.370 | inconclusive | inconclusive |
| `strings` | 0.881 | 4.457 | 2.759 | win | win |
| `structs` | 4.761 | 6.228 | 5.810 | win | win |
| `heap` | 1.568 | 3.596 | 3.290 | win | win |
| `modules` | 0.075 | 0.669 | 0.683 | win | win |
| `signed` | 2.842 | 3.021 | 2.857 | inconclusive | inconclusive |
| `smooth` | 4.099 | 3.841 | 3.593 | inconclusive | inconclusive |
| `window` | 3.363 | 2.988 | 3.362 | inconclusive | inconclusive |
| `counts` | 2.825 | 4.275 | 4.905 | win | win |
| `packets` | 1.069 | 2.027 | 2.158 | win | win |

## Replay

From the repository root, run these checks on the archived results.

```sh
d=bench/results/v0.9-linux-lifetimes/counter
for suite in kernels apps tcp fanout http structured tokens-large upstream full one
do
    python3 -B bench/replay_native.py "$d/$suite.json" || exit 1
done
python3 -B "$d/../runtime/interleaved.py" --kernels "$d/kernels.json" --packets "$d/packets.json" --report "$d/interleaved.json"
```

To repeat the experiment, use the [suite commands](../README.md#reproduce) with `3d3ed28` and fresh output paths. For the [packet workers](../runtime/README.md#reproduce), use `1d1dc25` and `3d3ed28`. Add `--run "$out/before-packet" "$out/after-packet"` to the last command and use the fresh kernel and packet reports and a new filename for `--report`.
