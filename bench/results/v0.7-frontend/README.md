# Vela 0.7.0-dev · First compiler measurements

The stage 1 compiler now runs 27 modules written in Vela. It chooses expression leaves, checks Result payloads and callback signatures, validates arguments and buffer transfers, classifies statements and selects ARM64 arithmetic forms. Operators use two bytes of inline storage in both parsers. The host still uses Rust for the complete tree, symbol tables, parts of type checking, lowering and code generation.

Tested locally on Apple M4 Pro, macOS 27.2.1, Rust 1.98.1 and Blood 0.0.24. Measurements ran serially. The compiler comparison used isolated snapshots with the same package inputs. Concurrent HTTP work was integrated in the shared checkout before the strict checks. Its stage 1 compiler reproduced the exact assembly used for both full runs and the demo renderer.

## Compiler cost

Each [first run](compiler-1.json) and [repeat](compiler-2.json) used 40 balanced pairs of the 21-module 0.6 and 27-module 0.7 drivers. Outputs had to match byte for byte. Times include process startup and exclude launcher checks, building the compiler, the assembler and linking. Negative changes mean less time. Small differences can be noise.

| Input | Phase | CPU 0.6 → 0.7, µs | CPU change | Repeat CPU 0.6 → 0.7, µs | Repeat change | Wall change, first / repeat |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Islands | check | 1695.0 → 1731.0 | +2.12% | 1715.0 → 1726.5 | +0.67% | -0.30% / +0.43% |
| Islands | asm | 1956.5 → 1924.5 | -1.64% | 1880.0 → 1956.0 | +4.04% | -3.00% / +2.40% |
| Notebook | check | 2713.5 → 2649.5 | -2.36% | 2742.0 → 2750.5 | +0.31% | -3.82% / +0.32% |
| Notebook | asm | 3488.5 → 3456.0 | -0.93% | 3424.5 → 3414.0 | -0.31% | -1.83% / -0.82% |
| Full suite | check | 4988.0 → 4891.0 | -1.94% | 4999.5 → 4908.5 | -1.82% | -0.91% / -1.24% |
| Full suite | asm | 6785.0 → 6728.0 | -0.84% | 6850.0 → 6799.5 | -0.74% | -0.94% / -1.40% |

The larger benchmark program used less CPU in both checks and both assembly emissions. Results on small programs were mixed. The macOS launcher also reused the existing driver after adding an unrelated package file and detected a change to an embedded module. That invalidation check is separate from the timings.

## Strict CPU comparisons

Each run checked 819 reference cases. A win needs at least 3% lower median thread CPU and a passing corrected paired sign test. The [first run](kernels.json) and [repeat](kernels-repeat.json) each used 24 rounds.

| Kernel | First vs Blood | First vs Rust | Repeat vs Blood | Repeat vs Rust |
| --- | --- | --- | --- | --- |
| fib | win (-92.5%) | win (-92.5%) | win (-92.5%) | win (-92.6%) |
| lcg | win (-98.4%) | win (-98.4%) | win (-98.4%) | win (-98.4%) |
| remainder | win (-19.0%) | win (-19.0%) | win (-17.6%) | win (-17.6%) |
| hailstone | win (-20.8%) | win (-20.7%) | win (-21.3%) | win (-20.7%) |
| strings | win (-51.6%) | win (-81.6%) | win (-43.2%) | win (-78.3%) |
| structs | win (-20.6%) | win (-20.0%) | win (-19.7%) | win (-20.2%) |
| heap | win (-63.7%) | win (-63.6%) | win (-63.6%) | win (-63.8%) |
| modules | win (-97.1%) | win (-97.1%) | win (-97.2%) | win (-97.1%) |
| signed | win (-26.4%) | win (-11.4%) | win (-26.2%) | win (-12.0%) |
| smooth | win (-21.8%) | win (-21.5%) | win (-22.1%) | win (-21.1%) |
| window | win (-43.5%) | win (-43.5%) | win (-43.2%) | win (-43.0%) |
| counts | win (-45.3%) | win (-66.2%) | win (-44.8%) | win (-66.1%) |
| packets | win (-73.9%) | win (-73.9%) | win (-73.8%) | win (-73.9%) |

## All 41 pinned Blood workloads

The [first run](full-1.json) and [repeat](full-2.json) used the same optimized workers and all six language orders. Each table entry is the median of six process medians, five elapsed samples per process. All checksums matched the pinned references. A lower elapsed median is descriptive and carries no strict CPU verdict.

| Workload | Vela ms | Blood ms | Rust ms | Vela repeat | Blood repeat | Rust repeat |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| vec_sum_i64 | **0.280917** | 0.392749 | 0.369001 | **0.278667** | 0.356271 | 0.360916 |
| bytes_eq | **0.146291** | 0.151125 | 0.164542 | **0.143396** | 0.147604 | 0.152459 |
| str_split_lines | **0.320958** | 0.873646 | 0.910896 | **0.287813** | 0.869687 | 0.888521 |
| u64_to_str | **11.622459** | 19.940292 | 26.949624 | **11.447000** | 19.863208 | 26.606479 |
| str_to_u64 | **0.615688** | 0.969604 | 2.300937 | **0.618042** | 0.967063 | 2.341353 |
| hex_encode | **0.098209** | 0.135396 | 0.136959 | **0.104479** | 0.140396 | 0.141771 |
| hex_decode | **0.215145** | 0.288500 | 0.909166 | **0.220771** | 0.297771 | 0.933791 |
| json_parse | **1.196125** | 1.915042 | 6.769541 | **1.235438** | 1.962041 | 7.233708 |
| blake3_16mb | **4.784146** | 4.971354 | 7.371042 | **4.788542** | 5.024938 | 7.372271 |
| arena_alloc_20k | **0.324937** | 0.338417 | 0.351645 | **0.331396** | 0.339542 | 0.360875 |
| interner_100k | **0.727854** | 0.824770 | 2.727896 | **0.703041** | 0.827708 | 2.613333 |
| bitset_and | **0.022875** | 0.054855 | 0.046645 | **0.022041** | 0.054063 | 0.046604 |
| map_u64_lookup | **0.068020** | 0.365146 | 0.440875 | **0.066084** | 0.351459 | 0.436625 |
| map_str_insert | **2.186625** | 2.583479 | 4.317271 | **2.019833** | 2.424854 | 4.142334 |
| diff_10k | **1.056270** | 2.342291 | 2.066479 | **1.032730** | 2.232813 | 1.960312 |
| str_push | **0.074021** | 0.639208 | 0.401438 | **0.072250** | 0.574354 | 0.388645 |
| map_count_words | **5.812646** | 7.374917 | 8.366896 | **5.634104** | 7.087542 | 8.154770 |
| vec_sort_str | **0.907291** | 2.128833 | 1.999688 | **0.891875** | 2.105583 | 1.970438 |
| str_join | **12.322979** | 12.924437 | 15.495895 | **12.220249** | 12.795687 | 15.895646 |
| vec_sort_u64 | **0.634020** | 0.736229 | 2.013125 | **0.607417** | 0.708750 | 1.966729 |
| bytes_push | **0.128562** | 1.323687 | 1.359750 | **0.125062** | 1.288979 | 1.324729 |
| map_insert_u64 | **10.601917** | 16.278209 | 48.217146 | **10.287792** | 15.861229 | 47.002521 |
| vec_index_write | **0.001500** | 1.129000 | 1.005292 | **0.001437** | 1.116708 | 0.996271 |
| vec_push_pop | **0.638895** | 2.637646 | 4.562958 | **0.667208** | 2.634562 | 4.504729 |
| vec_push | **0.260104** | 1.552792 | 3.190250 | **0.262271** | 1.536375 | 3.377728 |
| heapsort | **56.342188** | 64.801583 | 61.986479 | **51.297500** | 56.461646 | 55.586666 |
| nbody | **39.060604** | 69.346312 | 39.498896 | **39.535229** | 70.304333 | 39.789292 |
| particles | **22.332771** | 98.073396 | 52.580292 | **22.175124** | 97.605187 | 52.316021 |
| hashmap | **3.294875** | 3.937187 | 3.764855 | **3.082062** | 3.406397 | 3.576104 |
| ast_enum_fold | **2.781271** | 3.042270 | 2.981396 | **2.518083** | 3.000833 | 2.940104 |
| closure_hof_chain | **0.517979** | 0.765417 | 0.764958 | **0.510938** | 0.765458 | 0.766375 |
| fails_propagate | **1.407083** | 2.069125 | 2.419917 | **1.406688** | 1.981459 | 2.424937 |
| service_dispatch | 6.101167 | **6.096396** | 6.122104 | **6.143645** | 6.160458 | 6.146604 |
| alloc_churn_mixed | **14.809855** | 18.250459 | 21.293416 | **15.063250** | 18.145104 | 21.632938 |
| nested_map_vec_mut | **4.180750** | 4.820354 | 4.875979 | **4.425562** | 5.187583 | 5.084104 |
| bytes_find_any | **8.864417** | 33.593251 | 9.744271 | **8.857312** | 33.507937 | 9.710229 |
| utf8_validate_16mb | **0.680042** | 0.876854 | 1.226333 | **0.673125** | 0.863874 | 1.206896 |
| f64_parse_and_fmt | **2.952562** | 3.186271 | 3.961438 | **2.807958** | 3.094229 | 3.825645 |
| wire_varint_codec | **7.016667** | 8.402646 | 9.494834 | **6.888416** | 8.173521 | 9.281166 |
| zstd_decompress | **2.462000** | 2.556729 | 3.048938 | **2.370897** | 2.460250 | 2.945625 |
| sha256_16mb | **5.536291** | 6.494625 | 6.466666 | **5.418458** | 6.413458 | 6.350625 |

## Service dispatch

Vela led 40 rows on the first pass and 41 on the repeat. Its only miss was service dispatch against Blood by 0.08%. The repeat placed Vela 0.27% ahead of Blood and 0.05% ahead of Rust. Treat this as a practical tie. All two million dependent iterations still run.

Two isolated variants processed two iterations per loop with an odd-length tail. The second maintained the index product by wrapping addition and used a multiply-add. Each passed 195 additional checks over lengths 0 to 1,001, three policies and five seeds per length and policy. The complete candidate sources and raw samples are included in each trial.

| Trial | Vela ms | Existing ms | Blood ms | Rust ms | Faster than existing |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Paired loop](dispatch-pairs.json) | 6.101750 | 6.045833 | 6.081105 | 6.097021 | 9/24 |
| [Paired multiply-add](dispatch-madd.json) | 6.125104 | 6.136125 | 6.119333 | 6.168042 | 14/24 |

Neither experimental variant consistently beat the existing implementation or both rivals. The original source stays in use.
