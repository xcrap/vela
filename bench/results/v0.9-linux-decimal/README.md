# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `4ccd5a5`](https://github.com/xcrap/vela/commit/4ccd5a5b58129d083d9a5cf8ec57a8e4241534d7), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **9 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **4 of 41 workloads**.

The updated Vela programs finished first in all 60 pairs for the two decimal inputs, the JSON filter and the three streams. The largest change was the coordinate reader, which took 95.9% less time by median. In separate comparisons, **Rust and Blood still finished sooner on all six tasks**. The Vela filter beat jq and jaq.

## Matched Vela builds

We reran the [previously published executables](../v0.9-linux-homepage/README.md) with the new builds on identical inputs. The change is the percentage difference between the two elapsed medians. Negative values mean less time. The last column counts individual pairs where the new build took less time.

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 773.572 | 31.792 | -95.9% | 8/8 |
| Long decimals | 5,217.630 | 499.783 | -90.4% | 8/8 |
| JSON filter | 190.130 | 73.241 | -61.5% | 8/8 |
| GSoC 2018 | 69.512 | 12.687 | -81.7% | 12/12 |
| Canada JSON | 59.212 | 33.075 | -44.1% | 12/12 |
| CITM catalog | 24.851 | 8.278 | -66.7% | 12/12 |
| Source search | 214.239 | 207.758 | -3.0% | 12/20 |
| Folder count | 133.180 | 131.332 | -1.4% | 10/20 |

- The [decimal and filter trials](paired.json) alternate the old and new builds for eight pairs. The decimal worker now passes ranges into one validated string and the filter projects counters from the array directly.
- The [stream trials](streams/paired.json) alternate the two builds for twelve pairs. Each time is per complete traversal. We divide each process time by 20 for GSoC and Canada and 30 for CITM.
- The [search trials](search/wall.json) include both builds in a rotation with three other commands. The source and folder algorithms did not change. Their variation helps put small differences on this machine in context.

All these measurements include starting the process and reading the file. The four-way comparisons use separate samples for decimal parsing and the JSON streams. The JSON filter also uses separate samples against the other tools.

## Comparisons by category

The [interactive dashboard](https://xcrap.github.io/vela/benchmarks/) covers all 21 rows across seven categories. The filter and column sum each share their language measurements across two specialist comparisons. The reports include the sampling order, exact inputs and checks.

- [Decimal parsing, compression and images](media/README.md) includes a bit-for-bit audit of every Vela decimal. Vela and Rust use shared native libraries for the codecs.
- [Streaming JSON](streams/README.md) compares Vela with Blood Pull, serde_json and simdjson On Demand on three full inputs.
- [Search and tools](search/README.md) covers a 50 MB pattern scan, two directory searches, a JSON filter and a TSV sum.
- [WebAssembly](size/README.md) compares whole modules, including the Rust provider used by Vela, after six workload checks with two settings per build.

## Native results

The self-hosted correctness run on x86-64 skipped four ARM64 execution checks and two optional HTTP/3 suites that require aioquic and pylsqpack. These skips did not remove any rows from the nine timed suites.

CPU counts show wins / inconclusive / losses. The elapsed row shows lower / equal / higher medians. The last column counts workloads that beat both rivals.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 6 / 1 | 6 / 6 / 1 | 6/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 1 / 4 | 1 / 1 / 4 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 13 / 0 / 28 | 6 / 0 / 35 | 4/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `structs`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 1.0268 | 3.3546 | 3.6096 | win | win |
| `lcg` | 0.3221 | 0.8813 | 0.9712 | win | win |
| `remainder` | 6.6384 | 8.7004 | 8.3956 | inconclusive | inconclusive |
| `hailstone` | 2.8767 | 2.8637 | 2.9579 | inconclusive | inconclusive |
| `strings` | 1.1200 | 4.7682 | 3.1585 | win | win |
| `structs` | 5.5566 | 7.9779 | 7.4849 | win | win |
| `heap` | 4.3319 | 4.1336 | 4.0002 | inconclusive | inconclusive |
| `modules` | 0.0868 | 0.8430 | 0.8743 | win | win |
| `signed` | 3.4112 | 3.1045 | 3.0269 | inconclusive | inconclusive |
| `smooth` | 4.4428 | 4.3661 | 4.5973 | inconclusive | inconclusive |
| `window` | 4.3379 | 4.2800 | 4.2747 | inconclusive | inconclusive |
| `counts` | 3.2539 | 4.5046 | 5.5022 | win | win |
| `packets` | 5.9819 | 2.2146 | 2.2148 | loss | loss |
| `vec_sum_i64` | 3.4999 | 4.0363 | 3.3311 | inconclusive | inconclusive |
| `u64_to_str` | 103.6186 | 179.2190 | 77.5287 | win | loss |
| `vec_index_write` | 0.0198 | 2.1088 | 3.8928 | win | win |
| `textstat` | 52.9387 | 9.1988 | 12.3638 | loss | loss |
| `ledger` | 10.6815 | 9.0306 | 8.9328 | loss | loss |
| `manifest` | 16.7709 | 6.4952 | 6.8793 | loss | loss |
| `balance` | 33.2987 | 36.6542 | 33.6895 | inconclusive | inconclusive |
| `tokens` | 1.3418 | 2.4322 | 2.2473 | win | win |
| `expenses` | 34.4751 | 27.6533 | 24.6910 | loss | loss |
| `tokens-large` | 33.4650 | 24.4860 | 21.3010 | loss | loss |
| `tcp` | 2.0750 | 3.7740 | 3.6595 | win | win |
| `fanout` | 17.7165 | 18.0150 | 30.8345 | inconclusive | win |
| `http` | 45.0995 | 38.1145 | 31.1115 | inconclusive | loss |
| `http-patch` | 48.2555 | 41.3960 | 39.6565 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `vec_sum_i64`, `map_u64_lookup`, `vec_index_write`, `particles`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 3.2282 | 4.2385 | 4.4735 | lead | lead |
| `bytes_eq` | 1.0514 | 0.8001 | 1.0797 | behind | lead |
| `str_split_lines` | 2.0543 | 2.1708 | 1.8243 | lead | behind |
| `u64_to_str` | 99.1377 | 79.5094 | 80.6334 | behind | behind |
| `str_to_u64` | 5.0498 | 4.9329 | 2.1976 | behind | behind |
| `hex_encode` | 3.5202 | 0.3932 | 0.1794 | behind | behind |
| `hex_decode` | 2.0243 | 0.5670 | 0.4844 | behind | behind |
| `json_parse` | 21.6692 | 37.2120 | 8.1864 | lead | behind |
| `blake3_16mb` | 6.3965 | 5.8299 | 9.5109 | behind | lead |
| `arena_alloc_20k` | 2.3782 | 0.7739 | 0.4964 | behind | behind |
| `interner_100k` | 22.7314 | 28.3109 | 3.9305 | lead | behind |
| `bitset_and` | 2.4325 | 0.0992 | 0.0747 | behind | behind |
| `map_u64_lookup` | 0.7321 | 2.2969 | 1.3014 | lead | lead |
| `map_str_insert` | 26.1131 | 27.9957 | 7.8494 | lead | behind |
| `diff_10k` | 15.0947 | 8.5935 | 7.7341 | behind | behind |
| `str_push` | 14.6777 | 0.9425 | 1.1980 | behind | behind |
| `map_count_words` | 48.5303 | 21.4683 | 20.9652 | behind | behind |
| `vec_sort_str` | 14.1133 | 5.9199 | 4.1610 | behind | behind |
| `str_join` | 114.1802 | 32.8652 | 32.9341 | behind | behind |
| `vec_sort_u64` | 16.0000 | 3.7824 | 1.6623 | behind | behind |
| `bytes_push` | 3.4590 | 4.1771 | 2.7324 | lead | behind |
| `map_insert_u64` | 78.7239 | 171.9374 | 62.3587 | lead | behind |
| `vec_index_write` | 0.0139 | 1.6017 | 1.7606 | lead | lead |
| `vec_push_pop` | 27.1800 | 25.1692 | 6.0018 | behind | behind |
| `vec_push` | 24.2111 | 29.0412 | 5.2721 | lead | behind |
| `heapsort` | 784.3696 | 748.5214 | 274.8913 | behind | behind |
| `nbody` | 735.6150 | 168.2597 | 132.8175 | behind | behind |
| `particles` | 135.2519 | 711.1882 | 152.8392 | lead | lead |
| `hashmap` | 103.6041 | 47.6938 | 44.1604 | behind | behind |
| `ast_enum_fold` | 17.0400 | 5.3984 | 6.6299 | behind | behind |
| `closure_hof_chain` | 4.9121 | 1.4603 | 1.2609 | behind | behind |
| `fails_propagate` | 25.6185 | 7.5114 | 9.3413 | behind | behind |
| `service_dispatch` | 30.2790 | 16.2541 | 13.4001 | behind | behind |
| `alloc_churn_mixed` | 194.0280 | 45.4086 | 45.4384 | behind | behind |
| `nested_map_vec_mut` | 54.4815 | 21.5517 | 20.3663 | behind | behind |
| `bytes_find_any` | 21.4769 | 26.8926 | 17.0853 | lead | behind |
| `utf8_validate_16mb` | 1.3100 | 1.5257 | 1.2450 | lead | behind |
| `f64_parse_and_fmt` | 12.5363 | 11.6219 | 8.4554 | behind | behind |
| `wire_varint_codec` | 105.4610 | 25.6271 | 19.7443 | behind | behind |
| `zstd_decompress` | 31.5935 | 17.3955 | 16.5609 | behind | behind |
| `sha256_16mb` | 18.9899 | 16.3535 | 15.5881 | behind | behind |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `0e6f7a1`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive 0e6f7a1 | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
for file in bench/results/v0.9-linux-decimal/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
