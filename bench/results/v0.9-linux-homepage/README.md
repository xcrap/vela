# Vela 0.9 development on Linux x86-64

The [self-hosted compiler at `9744cf0`](https://github.com/xcrap/vela/commit/9744cf01887e24081571cf3b0b45be0b4c1675f1) ran all nine suites in sequence on a shared AMD EPYC 9V74 80-Core Processor with Rust 1.101.0 and Blood 0.0.24. Each run checked program output. The JSON files below contain the measured inputs, compiler identities and individual samples.

Vela beat both Rust and Blood on **8 of 27 strict CPU workloads**. The strict performance gate failed. In a separate comparison, Vela recorded a lower elapsed median than both on **6 of 41 workloads**.

## Results by suite

The CPU rows count wins, inconclusive results and losses in that order. The elapsed row counts lower, equal and higher medians. The last column requires a lead over both competitors on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 5 / 6 / 2 | 6 / 6 / 1 | 5/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 1 / 1 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 3 / 2 | 1 / 3 / 2 | 1/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 0 / 1 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 0 / 1 / 0 | 1 / 0 / 0 | 0/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [Upstream elapsed](full.json) | 11 / 0 / 30 | 7 / 0 / 34 | 6/41 |

## Five rounds of benchmarks and optimization

Three agents worked on JSON, search and the numerical and codec benchmarks. We pinned the inputs, built the workers, optimized the JSON and search paths, checked the answers on complete and boundary inputs, then ran the comparisons serially. The [coverage table](../../homepage/README.md#scope) maps the 21 published comparisons to their workloads. The two tool tasks each have two specialist comparisons. These measurements stay separate from the strict CPU verdicts.

- [Streaming JSON](streams/README.md) includes GSoC 2018, Canada and the CITM catalog, with simdjson On Demand, Rust and Blood. Vela scans long ordinary string spans in eight-byte words. The portable object index also validates nested values once and rolls back on failure. The streaming comparison measures the string path. It does not construct an object index.
- [Search and tools](search/README.md) covers a 50 MB regex search, literal search, folder counts, JSON filtering and a TSV column sum. The new source search counts skipped line breaks in bounded windows and buffers matching lines. The report includes the previous Vela executable for the source and folder cases.
- [Media and decimal inputs](media/README.md) includes zlib, JPEG, lossless WebP and double-precision parsing. The Vela and Rust codec workers measure integration with shared C libraries.
- [WebAssembly](size/README.md) reports all bytes of the combined Vela and Rust module against the original Rust and Blood modules. Vela currently needs a provider for the memory and library operations.

We verified the five self-hosted tool hashes and matched the input and result fields against the previous snapshot wherever recorded. The standalone Linux checks passed with four ARM64 execution skips on x86-64. Two optional HTTP/3 suites needed aioquic and pylsqpack. The reference suite passed 37 tests. All measured programs passed their output checks.

### Vela before and after

Each row shows the two elapsed medians. Source and folder use milliseconds per command. JSON uses milliseconds per complete pass, dividing the process time by 20 passes for GSoC and Canada and 30 for CITM. The last column counts pairs in which the new build took less time. These descriptive results do not use the strict CPU threshold.

| Workload | Before (ms) | After (ms) | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| Source code | 729.160 | 219.846 | -69.8% | 19/20 |
| Whole folder | 117.674 | 135.429 | +15.1% | 8/20 |
| GSoC 2018 | 128.998 | 74.126 | -42.5% | 12/12 |
| Canada | 62.688 | 59.609 | -4.9% | 8/12 |
| CITM catalog | 24.984 | 26.157 | +4.7% | 6/12 |

Source search and GSoC had the clearest gains. The folder and CITM medians increased. The smaller shifts varied across pairs. The four-way JSON runs used a separate set of samples, so their medians differ from the paired trials.

The [previous comparison](../v0.9-linux-ten-rounds/README.md) used the same nine native suites. Compare Vela builds in the paired trials above. Host load can differ between snapshots.

## Strict CPU results

A win requires a repeatable advantage of at least 3% under the [benchmark rules](../../README.md). Each time is a median in milliseconds using the CPU clock specified in that suite’s JSON. The workloads with two wins were `fib`, `lcg`, `strings`, `modules`, `counts`, `vec_index_write`, `tokens`, `tcp`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `fib` | 1.0463 | 4.1192 | 3.8624 | win | win |
| `lcg` | 0.3120 | 0.9252 | 1.0381 | win | win |
| `remainder` | 6.7601 | 8.0478 | 7.5124 | inconclusive | inconclusive |
| `hailstone` | 2.7238 | 2.6558 | 3.0454 | inconclusive | inconclusive |
| `strings` | 1.0158 | 4.3725 | 3.3040 | win | win |
| `structs` | 5.4110 | 6.4833 | 7.6353 | inconclusive | win |
| `heap` | 4.7769 | 3.5367 | 4.0970 | loss | inconclusive |
| `modules` | 0.0849 | 0.7898 | 0.7148 | win | win |
| `signed` | 3.4858 | 3.0504 | 3.0168 | inconclusive | inconclusive |
| `smooth` | 4.2675 | 4.0047 | 4.5748 | inconclusive | inconclusive |
| `window` | 3.5881 | 3.5517 | 3.5954 | inconclusive | inconclusive |
| `counts` | 3.1425 | 4.3675 | 5.3126 | win | win |
| `packets` | 5.8329 | 2.3102 | 2.1110 | loss | loss |
| `vec_sum_i64` | 4.0129 | 3.4368 | 3.4882 | inconclusive | inconclusive |
| `u64_to_str` | 104.3741 | 172.7387 | 83.3433 | win | loss |
| `vec_index_write` | 0.0611 | 1.9834 | 4.0857 | win | win |
| `textstat` | 65.6351 | 12.0842 | 13.2488 | loss | loss |
| `ledger` | 10.9471 | 9.4686 | 9.3399 | inconclusive | inconclusive |
| `manifest` | 19.0771 | 6.2233 | 7.8935 | loss | loss |
| `balance` | 33.1243 | 31.9894 | 40.9299 | inconclusive | inconclusive |
| `tokens` | 1.1674 | 3.2168 | 2.6819 | win | win |
| `expenses` | 29.0633 | 27.6265 | 27.3718 | inconclusive | inconclusive |
| `tokens-large` | 36.6385 | 28.3435 | 23.3780 | inconclusive | loss |
| `tcp` | 2.1090 | 5.8155 | 5.0990 | win | win |
| `fanout` | 22.0055 | 27.4425 | 33.3950 | inconclusive | win |
| `http` | 36.5105 | 27.0580 | 30.0580 | loss | loss |
| `http-patch` | 48.3920 | 44.3260 | 40.3065 | inconclusive | inconclusive |

## Elapsed results

The 41 workloads use elapsed medians. A lead here describes this run only. The lowest medians against both rivals were `vec_sum_i64`, `bytes_eq`, `map_u64_lookup`, `vec_index_write`, `particles`, `utf8_validate_16mb`.

| Workload | Vela (ms) | Rust (ms) | Blood (ms) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | --- | --- |
| `vec_sum_i64` | 3.0758 | 3.7620 | 4.6168 | lead | lead |
| `bytes_eq` | 1.3570 | 1.6213 | 1.3745 | lead | lead |
| `str_split_lines` | 1.6970 | 1.3514 | 1.1980 | behind | behind |
| `u64_to_str` | 121.2756 | 82.9987 | 79.0872 | behind | behind |
| `str_to_u64` | 6.8901 | 6.3168 | 2.5257 | behind | behind |
| `hex_encode` | 5.7473 | 0.8000 | 0.2744 | behind | behind |
| `hex_decode` | 3.3588 | 0.6653 | 0.5561 | behind | behind |
| `json_parse` | 24.8965 | 56.3812 | 12.4972 | lead | behind |
| `blake3_16mb` | 10.2453 | 7.9434 | 11.7272 | behind | lead |
| `arena_alloc_20k` | 2.4652 | 0.7395 | 0.4888 | behind | behind |
| `interner_100k` | 31.2807 | 34.1601 | 4.1500 | lead | behind |
| `bitset_and` | 5.9038 | 0.3544 | 0.2308 | behind | behind |
| `map_u64_lookup` | 0.9364 | 4.7885 | 1.3921 | lead | lead |
| `map_str_insert` | 39.5845 | 42.8470 | 10.2759 | lead | behind |
| `diff_10k` | 21.6214 | 12.1034 | 8.0042 | behind | behind |
| `str_push` | 15.1334 | 1.0657 | 1.0143 | behind | behind |
| `map_count_words` | 49.5962 | 22.5920 | 20.9293 | behind | behind |
| `vec_sort_str` | 14.7138 | 6.6079 | 4.4524 | behind | behind |
| `str_join` | 138.6819 | 33.4531 | 32.7457 | behind | behind |
| `vec_sort_u64` | 13.2085 | 4.5139 | 2.2032 | behind | behind |
| `bytes_push` | 6.0188 | 4.8445 | 4.0417 | behind | behind |
| `map_insert_u64` | 76.1701 | 203.0765 | 65.0623 | lead | behind |
| `vec_index_write` | 0.0652 | 2.4473 | 2.1741 | lead | lead |
| `vec_push_pop` | 31.7935 | 21.5411 | 7.7976 | behind | behind |
| `vec_push` | 23.7583 | 19.9157 | 3.8381 | behind | behind |
| `heapsort` | 820.0420 | 699.9133 | 300.8254 | behind | behind |
| `nbody` | 665.4020 | 180.0125 | 164.9202 | behind | behind |
| `particles` | 124.1897 | 722.7873 | 168.4236 | lead | lead |
| `hashmap` | 103.3711 | 50.2480 | 48.2159 | behind | behind |
| `ast_enum_fold` | 26.2567 | 8.7772 | 12.0711 | behind | behind |
| `closure_hof_chain` | 7.9951 | 2.6358 | 2.1453 | behind | behind |
| `fails_propagate` | 22.5244 | 7.5401 | 6.7403 | behind | behind |
| `service_dispatch` | 21.2478 | 9.7092 | 9.4087 | behind | behind |
| `alloc_churn_mixed` | 199.1541 | 38.5447 | 51.6627 | behind | behind |
| `nested_map_vec_mut` | 39.0343 | 17.6782 | 16.5245 | behind | behind |
| `bytes_find_any` | 21.1580 | 20.9021 | 16.8074 | behind | behind |
| `utf8_validate_16mb` | 1.3419 | 1.4553 | 1.6858 | lead | lead |
| `f64_parse_and_fmt` | 12.5832 | 11.5734 | 9.8302 | behind | behind |
| `wire_varint_codec` | 103.1265 | 23.1076 | 24.1910 | behind | behind |
| `zstd_decompress` | 23.3874 | 15.1042 | 18.1978 | behind | behind |
| `sha256_16mb` | 18.1451 | 19.1392 | 17.4570 | lead | behind |

## Verification

From the repository root, replay the raw samples with the [native report checker](../../replay_native.py).

```sh
for report in bench/results/v0.9-linux-homepage/*.json
do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```
