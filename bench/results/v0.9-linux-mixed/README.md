# Vela 0.9 development on Linux x86-64

We ran [self-hosted Vela `88fc43c`](https://github.com/xcrap/vela/commit/88fc43cc1ee0cc464bfe1e5e4c8a53099a055d4d), Rust 1.101.0 and Blood 0.0.24 on a shared AMD EPYC 9V74. All nine native suites ran serially. Vela beat both rivals on **8 of 27 strict CPU workloads**. The performance gate failed. In a separate elapsed-time comparison Vela had the lowest median on **7 of 41 workloads**.

The previous run recorded 10 strict wins and 4 elapsed leads against both rivals. The strict gate requires every workload to beat both languages. These are measurements on shared hardware, so use the paired runs below to compare Vela versions.

## What changed

- [Mixed allocation](https://github.com/xcrap/vela/commit/0188c2299d6090e3f8fdbe1a8300a5d05f70f34a) can finish an entire batch of vector appends when capacity is sufficient. The x86-64 linker also inlines checked row exchanges and handles odd byte and word counts.
- [Decimal conversion](https://github.com/xcrap/vela/commit/37fe257c8a86cbf192022cf562539fea939572af) uses SSE2 to validate and combine digit groups. The compiler can resolve more rounding decisions by computing an exact integer remainder. All 611,126 corpus values matched Python bit for bit.
- [JSON parsing](https://github.com/xcrap/vela/commit/11d32e51b56feb69dbb8c6d297f2af5a083c0d51) now reads short fixed-point numbers in one scan, handles a single space without starting a vector scan and folds groups of string bytes in order.
- [N-body](https://github.com/xcrap/vela/commit/88fc43cc1ee0cc464bfe1e5e4c8a53099a055d4d) exercises a compiler optimization for nested loops that visit the remaining rows of a buffer. A shared capacity check guards the fast path. Floating-point operations keep more intermediate values in registers without changing the order of arithmetic.

## Matched Vela builds

We compared the [previously published version](../v0.9-linux-simd/README.md) with the new builds on identical inputs. The change is the percentage difference between the two elapsed medians. Negative values mean less time. The last column counts individual pairs where the new build took less time.

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Canada coordinates | 20.106 | 18.709 | -6.9% | 5/8 |
| Long decimals | 284.921 | 181.139 | -36.4% | 6/8 |
| JSON filter | 90.357 | 92.696 | +2.6% | 4/8 |
| GSoC 2018 | 9.614 | 11.283 | +17.4% | 4/12 |
| Canada JSON | 20.232 | 14.870 | -26.5% | 9/12 |
| CITM catalog | 4.884 | 3.911 | -19.9% | 10/12 |
| Source search | 283.562 | 327.345 | +15.4% | 10/20 |
| Folder count | 179.308 | 213.717 | +19.2% | 7/20 |
| Mixed allocations | 181.002 | 193.201 | +6.7% | 6/12 |
| 20,000 arena records | 1.743 | 1.827 | +4.8% | 4/12 |
| Nested collections | 57.242 | 51.856 | -9.4% | 6/12 |
| JSON events | 23.515 | 23.660 | +0.6% | 4/12 |
| N-body | 699.504 | 539.878 | -22.8% | 12/12 |

- The [decimal and filter trials](paired.json) alternate the old and new builds for eight pairs. The decimal worker reuses the same exact power of ten when combining and converting the digits.
- The [stream trials](streams/paired.json) alternate the two builds for twelve pairs. Each time is per complete traversal. We divide each process time by 20 for GSoC and Canada and 30 for CITM.
- The [search trials](search/wall.json) include both builds in a rotation with three other commands. The source and folder algorithms did not change. Their variation helps put small differences on this machine in context.
- The [runtime trials](runtime/README.md) alternate two builds of the full suite for twelve pairs. These last five rows measure the work inside the process. Each observation is the median of five passes.

The other eight rows include starting the process and reading the input. The comparisons against other languages use separate samples for decimal parsing, the JSON filter, the three streams and the five native workloads.

### Reading the results

N-body took 22.8% less time and won all 12 pairs. It also won all 12 in a [repeat on one logical CPU](runtime/README.md#repeat-on-one-logical-cpu). Mixed allocation took 6.7% longer in the first run and 6.3% less time in the repeat. Neither run showed a consistent advantage for the new vector operations. Arena allocation took longer in both runs.

Long decimals took 36.4% less time. In the separate comparison Vela finished in 181 ms, ahead of Rust at 234 ms and behind Blood at 61 ms. Canada and CITM improved in both JSON trials. The 17.4% increase on GSoC reversed in the [follow-up with two clocks](streams/README.md#follow-up-on-the-json-streams), where elapsed time fell 13.4% and CPU time fell 12.9%. All three streams still trailed both rivals in the four-way comparison.

## Comparisons by category

The [interactive dashboard](https://xcrap.github.io/vela/benchmarks/) covers all 21 rows across seven categories. The filter and column sum each share their language measurements across two specialist comparisons. The reports include the sampling order, exact inputs and checks.

- [Decimal parsing, compression and images](media/README.md) includes a bit-for-bit audit of every Vela decimal. Vela and Rust use shared native libraries for the codecs.
- [Streaming JSON](streams/README.md) compares Vela with Blood Pull, serde_json and simdjson On Demand on three full inputs.
- [Search and tools](search/README.md) covers a 50 MB pattern scan, two directory searches, a JSON filter and a TSV sum.
- [WebAssembly](size/README.md) compares whole modules, including the Rust provider used by Vela, after six workload checks with two settings per build.

## Native results

CPU counts show wins / inconclusive / losses. The elapsed row shows lower / equal / higher medians. The last column counts workloads that beat both rivals.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 5 / 7 / 1 | 5 / 7 / 1 | 5/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 3 / 2 | 1 / 3 / 2 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 13 / 0 / 28 | 8 / 0 / 33 | 7/41 |

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 0.9666 | 3.8988 | 3.8300 | win | win |
| `lcg` | 0.3513 | 1.0041 | 1.0847 | win | win |
| `remainder` | 7.3804 | 8.1307 | 7.3475 | inconclusive | inconclusive |
| `hailstone` | 2.8751 | 2.9766 | 2.7293 | inconclusive | inconclusive |
| `strings` | 1.0763 | 5.2088 | 3.2694 | win | win |
| `structs` | 6.2396 | 7.4429 | 7.4827 | inconclusive | inconclusive |
| `heap` | 4.4884 | 3.8755 | 4.1585 | inconclusive | inconclusive |
| `modules` | 0.0905 | 0.7902 | 0.8831 | win | win |
| `signed` | 3.5215 | 3.0016 | 2.9244 | inconclusive | inconclusive |
| `smooth` | 4.8216 | 4.2117 | 4.1804 | inconclusive | inconclusive |
| `window` | 3.5827 | 3.8074 | 4.0430 | inconclusive | inconclusive |
| `counts` | 3.4785 | 4.6292 | 5.1389 | win | win |
| `packets` | 8.8749 | 2.0384 | 2.4864 | loss | loss |
| `vec_sum_i64` | 2.9907 | 3.3201 | 3.5857 | inconclusive | inconclusive |
| `u64_to_str` | 109.9735 | 171.4162 | 85.8887 | win | loss |
| `vec_index_write` | 0.0170 | 1.7038 | 3.4277 | win | win |
| `textstat` | 61.1581 | 10.4625 | 14.8441 | loss | loss |
| `ledger` | 9.7056 | 10.8409 | 9.5057 | inconclusive | inconclusive |
| `manifest` | 13.4591 | 3.9015 | 5.3338 | loss | loss |
| `balance` | 30.4370 | 30.3737 | 31.6053 | inconclusive | inconclusive |
| `tokens` | 0.9940 | 2.2088 | 1.8441 | win | win |
| `expenses` | 27.4219 | 22.7913 | 22.2764 | inconclusive | inconclusive |
| `tokens-large` | 28.8455 | 23.8005 | 20.7035 | inconclusive | loss |
| `tcp` | 1.9730 | 4.1895 | 3.9100 | win | win |
| `fanout` | 17.2255 | 23.7065 | 24.4785 | inconclusive | win |
| `http` | 43.7755 | 35.4385 | 30.2775 | inconclusive | inconclusive |
| `http-patch` | 44.5680 | 39.0430 | 41.2935 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians in milliseconds. The lowest medians against both rivals were `vec_sum_i64`, `str_split_lines`, `blake3_16mb`, `map_u64_lookup`, `vec_index_write`, `particles`, `utf8_validate_16mb`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 2.4312 | 2.5643 | 3.1612 | lead | lead |
| `bytes_eq` | 0.9220 | 0.8538 | 1.0644 | behind | lead |
| `str_split_lines` | 1.5667 | 1.8310 | 1.9080 | lead | lead |
| `u64_to_str` | 99.7574 | 84.6199 | 81.1594 | behind | behind |
| `str_to_u64` | 5.3483 | 4.8664 | 2.5466 | behind | behind |
| `hex_encode` | 6.5320 | 0.6561 | 0.4657 | behind | behind |
| `hex_decode` | 1.4985 | 0.6417 | 0.3655 | behind | behind |
| `json_parse` | 27.1695 | 48.9502 | 10.0214 | lead | behind |
| `blake3_16mb` | 6.1925 | 8.2270 | 9.7534 | lead | lead |
| `arena_alloc_20k` | 2.1930 | 0.6392 | 0.4543 | behind | behind |
| `interner_100k` | 18.6348 | 21.2563 | 2.8271 | lead | behind |
| `bitset_and` | 7.6844 | 0.1978 | 0.0732 | behind | behind |
| `map_u64_lookup` | 0.8123 | 3.0228 | 1.3237 | lead | lead |
| `map_str_insert` | 29.8810 | 39.0227 | 9.7094 | lead | behind |
| `diff_10k` | 15.9853 | 9.4095 | 8.9206 | behind | behind |
| `str_push` | 10.5115 | 0.6717 | 0.9967 | behind | behind |
| `map_count_words` | 53.1710 | 21.5018 | 24.2835 | behind | behind |
| `vec_sort_str` | 27.9708 | 6.8958 | 5.3489 | behind | behind |
| `str_join` | 137.1901 | 25.5985 | 30.9426 | behind | behind |
| `vec_sort_u64` | 12.9384 | 5.1243 | 1.6918 | behind | behind |
| `bytes_push` | 3.6885 | 3.7937 | 3.1158 | lead | behind |
| `map_insert_u64` | 95.6117 | 173.8495 | 71.2775 | lead | behind |
| `vec_index_write` | 0.0133 | 2.0605 | 2.4516 | lead | lead |
| `vec_push_pop` | 33.1629 | 29.0049 | 7.5754 | behind | behind |
| `vec_push` | 21.2542 | 20.1910 | 5.1716 | behind | behind |
| `heapsort` | 772.9957 | 568.4709 | 292.9620 | behind | behind |
| `nbody` | 482.4783 | 167.0340 | 144.7998 | behind | behind |
| `particles` | 110.9796 | 692.2907 | 143.7887 | lead | lead |
| `hashmap` | 88.0364 | 36.9022 | 50.2581 | behind | behind |
| `ast_enum_fold` | 22.3447 | 8.5556 | 10.8628 | behind | behind |
| `closure_hof_chain` | 8.9203 | 2.8852 | 2.3048 | behind | behind |
| `fails_propagate` | 24.2120 | 7.2301 | 8.4870 | behind | behind |
| `service_dispatch` | 29.3889 | 10.8399 | 11.9096 | behind | behind |
| `alloc_churn_mixed` | 159.8982 | 37.2737 | 44.6014 | behind | behind |
| `nested_map_vec_mut` | 42.7057 | 16.8755 | 15.0401 | behind | behind |
| `bytes_find_any` | 22.1298 | 24.9200 | 18.2156 | lead | behind |
| `utf8_validate_16mb` | 1.1707 | 1.6681 | 1.1870 | lead | lead |
| `f64_parse_and_fmt` | 11.2301 | 9.5954 | 8.4857 | behind | behind |
| `wire_varint_codec` | 111.4896 | 20.8687 | 16.6122 | behind | behind |
| `zstd_decompress` | 16.7224 | 10.3138 | 8.5311 | behind | behind |
| `sha256_16mb` | 17.3626 | 15.5045 | 13.4298 | behind | behind |

## Reproduce

The [CLI](search/README.md) and [media](media/README.md) instructions describe the two new builds. For the matched runs, put the earlier `vela-cli` and `vfloats` in a separate directory. The old Vela sources and compiler come from `5a01744`. The earlier decimal executable can be rebuilt with `bench/homepage/media/prepare.py` at that revision. Run these commands from the workspace root with fresh output paths.

```sh
mkdir .build/baseline
cp .build/baseline-cli .build/baseline/vela-cli
mkdir .build/media-original
git archive 5a01744 | tar -xf - -C .build/media-original
(cd .build/media-original && python3 -B bench/homepage/media/prepare.py --fetch)
cp .build/media-original/.build/homepage-media/bin/vfloats .build/baseline/
python3 -B bench/homepage/paired.py --baseline .build/baseline --search .build/search --media .build/homepage-media --json .build/paired.json
python3 -B bench/results/v0.9-linux-mixed/runtime/compare.py
python3 -B bench/results/v0.9-linux-mixed/runtime/compare.py --replay bench/results/v0.9-linux-mixed/runtime/pinned.json
python3 -B bench/results/v0.9-linux-mixed/streams/clocks.py
for file in bench/results/v0.9-linux-mixed/*.json
do
    case "$file" in */paired.json) continue ;; esac
    python3 -B bench/replay_native.py "$file" || exit 1
done
python3 -B tools/home_comparisons.py --check
python3 -B tools/home_benchmarks.py --check
```

The dashboard generator verifies the paired input, executable and answer hashes against both archived builds. Use the individual category instructions above for the full rerun. The native reports include every sample, the compiler identities and the run settings.
