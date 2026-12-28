# Vela 0.6.0-dev · stage 1 verification

**The Vela modules preserved the generated code.** The seed and stage 1 produced identical checks, symbol maps and assembly for all 170 individually compilable sources in the isolated checkout. Another 15 HTTP and Web fragments needed their surrounding project. Both compilers rejected them with identical diagnostics. The [program hashes](programs.json) identify the checked assembly and the eight Vela modules.

Stage 1 runs the scanner, literal decoder, most parser decisions, integer constant folding and JSON quoting in Vela. Rust still owns the syntax tree, type and ownership checks, other optimization passes, ARM64 emission and the driver. The [bootstrap guide](../../../docs/bootstrap.md) maps the boundary. Run `VELA_STAGE=1 ./vela run examples/islands/main.vel` to try this compiler.

## Correctness

The stage 1 launcher reproduced all eight bootstrap modules, Islands, Tokens and the 41-workload program byte for byte. The independent checks covered 19,948 scanner slices, 196,133 token spans, 2,262 syntax trees, 2,262 diagnostics, 9,120 integer results and 1,465 JSON quoting cases. All 819 native reference cases passed.

## Measurement method

The following runs used an Apple M4 Pro on macOS, with Vela 0.6.0-dev, Blood 0.0.24 and Rust 1.98.1. The source archive freezes the measured compiler and its dependencies separately from ongoing package work. These results measure the generated programs. The kernel and full-suite assembly hashes are identical to the [previous measurements](../v0.6-parser/README.md). Differences in ranking do not establish a compiler speedup.

```sh
./vela bootstrap
python3 packages/vela/tests/bootstrap_programs.py
VELA_STAGE=1 ./vela verify --json .build/stage1-check.json
VELA_STAGE=1 ./vela bench --strict --json .build/stage1-repeat.json
VELA_STAGE=1 python3 bench/upstream/full/run.py --json .build/stage1-41.json
```

## Kernels

Stage 1 won 26 of 26 strict CPU comparisons in each run, with zero losses or inconclusive results. Each win required at least 3% less median thread CPU time and a corrected paired sign test. The [first run](kernels.json) and [repeat](repeat.json) used 24 rounds each. Times below are median milliseconds.

| Workload | Vela 1 | Blood 1 | Rust 1 | Vela 2 | Blood 2 | Rust 2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| fib | 0.15205 | 2.03130 | 2.02828 | 0.15090 | 2.01700 | 2.02286 |
| lcg | 0.06343 | 4.06832 | 4.06187 | 0.06311 | 4.04436 | 4.05774 |
| remainder | 3.31965 | 4.06746 | 4.06495 | 3.29244 | 4.03477 | 4.03270 |
| hailstone | 1.61671 | 2.04721 | 2.04205 | 1.60970 | 2.02836 | 2.03827 |
| strings | 0.65883 | 1.14881 | 2.94521 | 0.65799 | 1.15046 | 2.95839 |
| structs | 3.05035 | 3.80526 | 3.81219 | 3.03465 | 3.77919 | 3.79578 |
| heap | 0.75396 | 2.08045 | 2.08824 | 0.75017 | 2.05737 | 2.06388 |
| modules | 0.02205 | 0.77060 | 0.75954 | 0.02191 | 0.76423 | 0.75606 |
| signed | 1.15885 | 1.57291 | 1.30755 | 1.15044 | 1.56177 | 1.29672 |
| smooth | 1.57610 | 2.01847 | 2.02265 | 1.56914 | 2.01302 | 2.00031 |
| window | 1.18373 | 2.09157 | 2.07909 | 1.17915 | 2.07925 | 2.07671 |
| counts | 0.64089 | 1.17831 | 1.90821 | 0.63399 | 1.16797 | 1.90093 |
| packets | 0.30152 | 1.14482 | 1.14777 | 0.28898 | 1.14181 | 1.14377 |

## All 41 pinned Blood workloads

All three implementations matched every published checksum. Vela had a lower median elapsed time than Rust on 41 of 41 workloads and Blood on 39 of 41. Blood led on BLAKE3 and service dispatch. No medians tied. Each row in this [single pass](full.json) uses all six language orders and five calls per process. Small gaps can reverse on repetition. The previous four passes had 36 consistent leads and remain a separate result.

Times are milliseconds. A negative percentage means Vela finished sooner. BLAKE3 uses an external library and Zstandard uses a tuned build of a pinned native dependency.

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.300875 | 0.375688 | 0.354480 | -19.913% | -15.122% |
| `bytes_eq` | 0.143187 | 0.149105 | 0.148521 | -3.969% | -3.591% |
| `str_split_lines` | 0.308063 | 0.819250 | 0.865667 | -62.397% | -64.413% |
| `u64_to_str` | 11.314333 | 19.560334 | 26.214562 | -42.157% | -56.840% |
| `str_to_u64` | 0.607916 | 0.955708 | 2.279000 | -36.391% | -73.325% |
| `hex_encode` | 0.096208 | 0.136770 | 0.136563 | -29.657% | -29.550% |
| `hex_decode` | 0.215125 | 0.285355 | 0.898771 | -24.611% | -76.065% |
| `json_parse` | 1.201000 | 1.909374 | 6.731667 | -37.100% | -82.159% |
| `blake3_16mb` | 7.141334 | 4.847854 | 7.168750 | +47.309% | -0.382% |
| `arena_alloc_20k` | 0.318563 | 0.331625 | 0.348813 | -3.939% | -8.672% |
| `interner_100k` | 0.674041 | 0.810167 | 2.603896 | -16.802% | -74.114% |
| `bitset_and` | 0.022041 | 0.053791 | 0.046687 | -59.024% | -52.789% |
| `map_u64_lookup` | 0.067167 | 0.355438 | 0.439729 | -81.103% | -84.725% |
| `map_str_insert` | 2.102000 | 2.451750 | 4.284084 | -14.265% | -50.935% |
| `diff_10k` | 1.052604 | 2.286625 | 2.209958 | -53.967% | -52.370% |
| `str_push` | 0.072916 | 0.642396 | 0.398624 | -88.649% | -81.708% |
| `map_count_words` | 5.668229 | 7.286542 | 8.235750 | -22.210% | -31.175% |
| `vec_sort_str` | 0.893854 | 2.119521 | 2.014937 | -57.828% | -55.639% |
| `str_join` | 12.275730 | 12.800125 | 15.411084 | -4.097% | -20.345% |
| `vec_sort_u64` | 0.620125 | 0.724854 | 2.023667 | -14.448% | -69.356% |
| `bytes_push` | 0.126521 | 1.590375 | 1.409833 | -92.045% | -91.026% |
| `map_insert_u64` | 10.224292 | 15.945375 | 47.161958 | -35.879% | -78.321% |
| `vec_index_write` | 0.001479 | 1.114750 | 1.009834 | -99.867% | -99.853% |
| `vec_push_pop` | 0.641062 | 2.591354 | 4.400792 | -75.261% | -85.433% |
| `vec_push` | 0.260833 | 1.479292 | 3.324688 | -82.368% | -92.155% |
| `heapsort` | 52.464937 | 57.978333 | 56.777312 | -9.509% | -7.595% |
| `nbody` | 38.833167 | 68.255291 | 39.167917 | -43.106% | -0.855% |
| `particles` | 21.976896 | 96.581500 | 51.833792 | -77.245% | -57.601% |
| `hashmap` | 2.932583 | 3.167625 | 3.295583 | -7.420% | -11.015% |
| `ast_enum_fold` | 2.423479 | 2.946770 | 2.882188 | -17.758% | -15.915% |
| `closure_hof_chain` | 0.497042 | 0.745188 | 0.745251 | -33.300% | -33.305% |
| `fails_propagate` | 1.337375 | 1.928376 | 2.352292 | -30.648% | -43.146% |
| `service_dispatch` | 5.972188 | 5.965417 | 5.975291 | +0.113% | -0.052% |
| `alloc_churn_mixed` | 14.834646 | 17.964896 | 21.184667 | -17.424% | -29.975% |
| `nested_map_vec_mut` | 4.339958 | 4.947188 | 5.098562 | -12.274% | -14.879% |
| `bytes_find_any` | 8.815000 | 33.639688 | 9.766354 | -73.796% | -9.741% |
| `utf8_validate_16mb` | 0.696854 | 0.890625 | 1.234021 | -21.757% | -43.530% |
| `f64_parse_and_fmt` | 2.964229 | 3.221646 | 3.988126 | -7.990% | -25.674% |
| `wire_varint_codec` | 7.061271 | 8.428583 | 9.555729 | -16.222% | -26.104% |
| `zstd_decompress` | 2.461979 | 2.530521 | 3.033355 | -2.709% | -18.836% |
| `sha256_16mb` | 5.499604 | 6.479209 | 6.424354 | -15.119% | -14.394% |
