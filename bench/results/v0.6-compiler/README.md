# Vela 0.6.0-dev · Compiler and four-worker results

**Stage 1 now runs 13 compiler modules in Vela.** The four-worker server’s median CPU change was -8.33% against the version before the slowdown and -4.48% against the immediate predecessor, using 160 new pairs for each comparison. Both CPU improvements passed the screen in both runs. The 160-pair checks found no reliable throughput improvement, with median wall changes of −1.84% and +0.24%. Vela led both rivals in 38 of 41 elapsed-time workloads across both passes.

| CPU comparison | First pass | Repeat |
| --- | ---: | ---: |
| 13 kernels | 26 wins, 0 inconclusive, 0 losses | 26 wins, 0 inconclusive, 0 losses |
| 10 applications | 12 wins, 8 inconclusive, 0 losses | 20 wins, 0 inconclusive, 0 losses |
| 1- and 4-worker notebook | 4 wins, 0 inconclusive, 0 losses | 4 wins, 0 inconclusive, 0 losses |

All 26 kernel comparisons and all four server comparisons passed both times. On the ten application programs, 12 comparisons passed twice. In the first pass, Ledger and HTTP were inconclusive against Rust, Manifest and Expenses against Blood, and Balance and Tokens against both. All eight passed on repeat. On the separate 41-workload suite only BLAKE3 trailed on both passes.

## Compiler changes and checks

The [bootstrap guide](../../../docs/bootstrap.md) maps the 13 modules. Five new ones compute source positions, check numeric operations, decide when to inline calls, assign ARM64 registers and schedule floating-point loop instructions. Vela also handles assignment targets, field and index writes, loop ranges, mutation markers, closure headers and comparison operations. Both compilers now distinguish sources that share a displayed filename.

The compiler is partially self-hosted. Rust still owns the syntax tree and intermediate representation, most type and ownership checks, other optimization passes, live interval analysis, assembly emission and the driver. Set `VELA_STAGE=1` for the Vela modules. The ordinary launcher still selects the Rust seed.

The [measured sources](programs.json) produced 175 identical checks, symbol maps and assembly files. Another 15 package fragments had matching rejections. An independent snapshot of the shared checkout also agreed on 179 programs and 20 rejections. This archive freezes the measured source separately from the other threads’ ongoing work.

The two compilers regenerated all 13 modules, Islands, Tokens and the 41-workload program byte for byte. Bootstrap checked 19,948 scanner slices, 196,133 token spans, 2,344 syntax trees, 2,536 parser diagnostics, 21,147 positions, 9,120 integer results, 23 operation tags, 1,465 quoting cases, 79 numeric functions, 25 numeric diagnostics, 29 inlining cases, 380 register assignments and 611 scheduling graphs.

The macOS verification ran 443 Python tests, with 0 skips, and passed all 819 native reference cases. The native Linux ARM64 run passed 166 Python tests, with two Darwin-only skips. A second Linux bootstrap covered the final source-position correction. Linux performance was not measured.

## Reading the results

All performance measurements used an Apple M4 Pro running macOS 27.2.1, Vela 0.6.0-dev, optimized Blood 0.0.24 and Rust 1.98.1. The measurements ran sequentially in this thread on a shared development machine. Other activity varied, so use the paired comparisons within each pass. The worker and application runs use process CPU time. The kernel comparison uses thread CPU time. The raw reports include toolchains, inputs, execution order and samples. The kernel and full-suite Vela assembly fingerprints match the previous stage 1 snapshot, so changes in their rankings do not establish a generated-code speedup.

The time in each rival column belongs to that rival. **W** means Vela won, **L** means it lost and **?** means the result was inconclusive. The strict gate requires at least 3% lower median CPU time and a paired sign test with a family correction. Kernel and server passes use 24 rounds each. App passes use 30. C and PHP are supplemental and excluded from the headline totals.

## Did the four-worker change help?

These paired runs alternate two Vela builds. The earlier baseline is the integrated parallel release, before the reported slowdown. The immediate baseline is the previous stage 1 worker. Each comparison uses 40 pairs with seed 607 and a separate 160 pairs with seed 608. The binary and assembly hashes match between the initial run and recheck for each baseline.

The server tests use a fresh connection per request and four concurrent clients for four workers. After four warm-ups per client, the driver issues 64 requests across the clients. It sums CPU time across the server processes and checks every reply, the fixture hash and the worker counters. Wall time per request is batch duration divided by 64. It measures throughput. Individual request latency can differ.

Times are median microseconds per request. A negative change favors the new worker. The CPU screen requires a median improvement of at least 3% and a two-sided paired sign test with p ≤ 0.0125, accounting for two worker counts and two baselines per pass. The wall column is descriptive.

| Baseline | Workers | Pairs | Old CPU | New CPU | CPU change | Faster pairs | Sign p | CPU verdict | Wall change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Before slowdown | 1 | [40](web-versions.json) | 75.837 | 69.759 | -8.01% | 36 | 1.86e-07 | win | -5.53% |
| Before slowdown | 4 | [40](web-versions.json) | 108.658 | 99.558 | -8.38% | 30 | 0.00222 | win | -8.20% |
| Before slowdown | 1 | [160](web-recheck.json) | 108.158 | 103.270 | -4.52% | 112 | 4.51e-07 | win | -3.00% |
| Before slowdown | 4 | [160](web-recheck.json) | 128.463 | 117.763 | -8.33% | 124 | 1.61e-12 | win | -1.84% |
| Last stage 1 | 1 | [40](web-last.json) | 77.570 | 72.508 | -6.53% | 33 | 4.23e-05 | win | -3.34% |
| Last stage 1 | 4 | [40](web-last.json) | 110.533 | 101.195 | -8.45% | 32 | 0.000182 | win | +0.48% |
| Last stage 1 | 1 | [160](web-last-recheck.json) | 128.969 | 119.622 | -7.25% | 110 | 2.39e-06 | win | -11.40% |
| Last stage 1 | 4 | [160](web-last-recheck.json) | 130.430 | 124.585 | -4.48% | 104 | 0.000183 | win | +0.24% |

The macOS standalone worker remembers a single resolved path per thread and validates it against current kernel file attributes before reuse. This saves repeated directory lookups. A mismatch goes back to the system SQLite resolver. Each request still opens its own read-only database, prepares and runs the SQL, encodes the result and closes the statement and connection. The change is in the [native SQLite adapter](../../../packages/vela-sqlite/README.md#read-only-paths-on-macos). The [notebook test](../../../packages/vela-web/bench/README.md) compares one MVC endpoint with dedicated callbacks on a shared transport. It does not measure full frameworks or TLS.

## Notebook CPU

### First pass

Against Blood and Rust, 4 wins, 0 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `web_notes` | 66.806 | 84.635 W | 86.384 W | — | — |
| `web_notes_4` | 87.219 | 108.346 W | 112.223 W | — | — |

Raw samples in [web](web.json), [pool](pool.json).

### Repeat

Against Blood and Rust, 4 wins, 0 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `web_notes` | 80.730 | 109.105 W | 108.132 W | — | — |
| `web_notes_4` | 130.901 | 152.253 W | 162.165 W | — | — |

Raw samples in [web-repeat](web-repeat.json), [pool-repeat](pool-repeat.json).

## Application CPU

### First pass

Against Blood and Rust, 12 wins, 8 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `textstat` | 3,616.500 | 5,215.000 W | 7,777.000 W | 5,632.000 W | 66,379.000 W |
| `ledger` | 4,402.500 | 5,161.500 W | 5,107.500 ? | 4,942.000 ? | 99,826.500 W |
| `manifest` | 2,991.500 | 3,671.500 ? | 3,840.000 W | 13,663.000 W | 67,889.000 W |
| `balance` | 11,661.000 | 12,349.000 ? | 12,507.500 ? | 12,219.000 ? | 70,734.500 W |
| `tokens` | 2,884.000 | 3,158.500 ? | 3,253.000 ? | 5,076.000 W | 65,202.500 W |
| `expenses` | 10,373.000 | 11,156.000 ? | 11,657.000 W | 13,333.000 W | 67,949.000 W |
| `http` | 6,706.500 | 7,128.000 W | 7,109.500 ? | 7,442.000 W | 54,190.000 W |
| `http-patch` | 7,225.500 | 7,872.500 W | 7,957.500 W | 7,825.500 W | 54,525.000 W |
| `tcp` | 2,654.500 | 3,170.000 W | 3,068.500 W | 2,881.500 W | 56,332.000 W |
| `fanout` | 4,773.500 | 7,148.000 W | 5,409.500 W | 4,639.500 ? | 57,551.500 W |

Raw samples in [apps](apps.json), [http](http.json), [structured](structured.json), [tcp](tcp.json), [fanout](fanout.json).

### Repeat

Against Blood and Rust, 20 wins, 0 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `textstat` | 2,980.000 | 4,585.000 W | 7,015.000 W | 4,720.000 W | 60,295.000 W |
| `ledger` | 3,377.000 | 4,144.000 W | 4,096.500 W | 3,948.500 W | 82,169.000 W |
| `manifest` | 2,171.500 | 2,695.500 W | 2,890.500 W | 10,212.500 W | 48,567.500 W |
| `balance` | 8,894.000 | 9,301.500 W | 9,324.000 W | 9,138.500 ? | 51,962.500 W |
| `tokens` | 2,151.000 | 2,481.500 W | 2,442.500 W | 3,880.000 W | 48,240.000 W |
| `expenses` | 8,790.500 | 9,461.000 W | 9,622.000 W | 11,411.000 W | 54,781.000 W |
| `http` | 6,791.500 | 7,324.500 W | 7,181.500 W | 7,178.000 W | 49,583.000 W |
| `http-patch` | 6,896.500 | 7,499.000 W | 7,439.000 W | 7,299.500 W | 49,443.500 W |
| `tcp` | 2,474.000 | 3,093.000 W | 2,971.000 W | 2,723.500 W | 50,823.500 W |
| `fanout` | 5,145.500 | 7,082.000 W | 6,511.000 W | 4,894.500 ? | 54,973.000 W |

Raw samples in [apps-repeat](apps-repeat.json), [http-repeat](http-repeat.json), [structured-repeat](structured-repeat.json), [tcp-repeat](tcp-repeat.json), [fanout-repeat](fanout-repeat.json).

## Kernels

### First pass

Against Blood and Rust, 26 wins, 0 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `fib` | 159.448 | 2,131.508 W | 2,158.000 W | — | — |
| `lcg` | 66.997 | 4,289.514 W | 4,192.347 W | — | — |
| `remainder` | 3,556.055 | 4,316.298 W | 4,317.604 W | — | — |
| `hailstone` | 1,747.750 | 2,193.450 W | 2,168.613 W | — | — |
| `strings` | 704.591 | 1,226.313 W | 3,365.738 W | — | — |
| `structs` | 3,183.750 | 4,089.382 W | 3,990.923 W | — | — |
| `heap` | 826.419 | 2,200.229 W | 2,210.283 W | — | — |
| `modules` | 23.976 | 834.630 W | 825.587 W | — | — |
| `signed` | 1,225.773 | 1,680.089 W | 1,357.795 W | — | — |
| `smooth` | 1,684.816 | 2,141.300 W | 2,106.092 W | — | — |
| `window` | 1,296.297 | 2,297.650 W | 2,241.942 W | — | — |
| `counts` | 708.143 | 1,339.559 W | 2,143.204 W | — | — |
| `packets` | 331.790 | 1,229.734 W | 1,271.250 W | — | — |

Raw samples in [kernels](kernels.json).

### Repeat

Against Blood and Rust, 26 wins, 0 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `fib` | 168.264 | 2,247.100 W | 2,271.029 W | — | — |
| `lcg` | 68.337 | 4,436.812 W | 4,439.660 W | — | — |
| `remainder` | 3,620.493 | 4,409.076 W | 4,449.771 W | — | — |
| `hailstone` | 1,789.021 | 2,232.558 W | 2,261.750 W | — | — |
| `strings` | 714.689 | 1,258.977 W | 3,509.816 W | — | — |
| `structs` | 3,373.493 | 4,139.236 W | 4,175.944 W | — | — |
| `heap` | 884.755 | 2,305.175 W | 2,250.267 W | — | — |
| `modules` | 24.893 | 877.340 W | 854.675 W | — | — |
| `signed` | 1,308.398 | 1,763.993 W | 1,450.607 W | — | — |
| `smooth` | 1,756.708 | 2,213.942 W | 2,227.671 W | — | — |
| `window` | 1,371.326 | 2,310.308 W | 2,333.375 W | — | — |
| `counts` | 732.004 | 1,360.363 W | 2,251.983 W | — | — |
| `packets` | 324.493 | 1,274.699 W | 1,265.222 W | — | — |

Raw samples in [repeat](repeat.json).

## All 41 pinned Blood workloads

All 41 published checksums matched for all three languages in both passes. Each row uses six execution orders and five samples per process. Values below are medians of process medians in milliseconds. **Lower elapsed time leads.** This ranking uses no 3% threshold and cannot establish a strict CPU win. The [first pass](full.json) and [repeat](full-repeat.json) retain the raw data.

Vela led both rivals in 38 rows on the first pass and 40 on the repeat. It finished ahead of Rust in 40 and 40 rows and ahead of Blood in 38 and 40.

Rows where Vela did not lead both runs include `arena_alloc_20k`, `blake3_16mb`, `zstd_decompress`.

| Workload | Vela 1 | Blood 1 | Rust 1 | Vela 2 | Blood 2 | Rust 2 | Leaders 1 / 2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.298646 | 0.428333 | 0.427271 | 0.331625 | 0.456354 | 0.546479 | Vela / Vela |
| `bytes_eq` | 0.159333 | 0.167646 | 0.167854 | 0.177208 | 0.191479 | 0.190416 | Vela / Vela |
| `str_split_lines` | 0.311354 | 0.891375 | 0.900542 | 0.368000 | 0.973355 | 1.010520 | Vela / Vela |
| `u64_to_str` | 11.746334 | 20.080458 | 27.136750 | 14.074312 | 23.926146 | 30.949583 | Vela / Vela |
| `str_to_u64` | 0.618459 | 0.979876 | 2.357271 | 0.705333 | 1.064604 | 2.586167 | Vela / Vela |
| `hex_encode` | 0.099395 | 0.137896 | 0.140751 | 0.110937 | 0.157688 | 0.151188 | Vela / Vela |
| `hex_decode` | 0.219292 | 0.294687 | 0.930313 | 0.259708 | 0.332000 | 1.080146 | Vela / Vela |
| `json_parse` | 1.238229 | 2.022146 | 7.330334 | 1.427896 | 2.822729 | 9.071292 | Vela / Vela |
| `blake3_16mb` | 7.429334 | 5.035208 | 7.407417 | 7.636042 | 5.311729 | 7.633000 | Blood / Blood |
| `arena_alloc_20k` | 0.352438 | 0.343229 | 0.363729 | 0.402771 | 0.451020 | 0.558729 | Blood / Vela |
| `interner_100k` | 0.691250 | 0.852792 | 2.757105 | 1.204479 | 1.253458 | 3.818313 | Vela / Vela |
| `bitset_and` | 0.022979 | 0.057167 | 0.048938 | 0.024812 | 0.072208 | 0.056417 | Vela / Vela |
| `map_u64_lookup` | 0.068563 | 0.376250 | 0.463041 | 0.123958 | 0.440083 | 0.794104 | Vela / Vela |
| `map_str_insert` | 2.153104 | 2.629333 | 4.383417 | 2.661541 | 3.349500 | 5.392875 | Vela / Vela |
| `diff_10k` | 1.065292 | 2.314354 | 2.056354 | 1.451729 | 2.991334 | 2.652229 | Vela / Vela |
| `str_push` | 0.074522 | 0.641938 | 0.399312 | 0.085833 | 0.735500 | 0.493146 | Vela / Vela |
| `map_count_words` | 5.795333 | 7.462416 | 9.250271 | 7.326208 | 9.602958 | 11.379833 | Vela / Vela |
| `vec_sort_str` | 0.930145 | 2.200166 | 2.115834 | 0.957897 | 2.296917 | 2.143000 | Vela / Vela |
| `str_join` | 13.074604 | 13.510855 | 16.842209 | 14.085021 | 14.580812 | 18.282438 | Vela / Vela |
| `vec_sort_u64` | 0.631916 | 0.734771 | 2.043229 | 0.695937 | 0.810729 | 2.338583 | Vela / Vela |
| `bytes_push` | 0.142333 | 1.608271 | 1.413166 | 0.149938 | 1.658896 | 1.673062 | Vela / Vela |
| `map_insert_u64` | 11.410395 | 17.910416 | 50.289021 | 11.827917 | 18.465270 | 54.609541 | Vela / Vela |
| `vec_index_write` | 0.001500 | 1.157417 | 1.045604 | 0.001605 | 1.189229 | 1.020604 | Vela / Vela |
| `vec_push_pop` | 0.842083 | 2.991437 | 5.308770 | 0.789437 | 2.879104 | 5.152709 | Vela / Vela |
| `vec_push` | 0.301438 | 1.694459 | 3.636541 | 0.274042 | 1.787729 | 3.461625 | Vela / Vela |
| `heapsort` | 64.428354 | 70.271812 | 79.637208 | 91.899417 | 115.589854 | 94.656542 | Vela / Vela |
| `nbody` | 40.436292 | 72.857896 | 43.361792 | 40.290541 | 76.372666 | 42.957875 | Vela / Vela |
| `particles` | 25.843125 | 108.733417 | 59.389896 | 23.226208 | 105.876104 | 58.912167 | Vela / Vela |
| `hashmap` | 3.526458 | 5.519687 | 5.307104 | 3.557771 | 4.544666 | 4.463250 | Vela / Vela |
| `ast_enum_fold` | 3.298916 | 3.429646 | 3.396959 | 2.849959 | 3.200270 | 3.038542 | Vela / Vela |
| `closure_hof_chain` | 0.556854 | 0.833916 | 0.830979 | 0.517646 | 0.782687 | 0.784021 | Vela / Vela |
| `fails_propagate` | 1.464584 | 2.229792 | 2.659250 | 1.635021 | 2.284270 | 2.673417 | Vela / Vela |
| `service_dispatch` | 6.309563 | 6.448645 | 6.413083 | 6.128625 | 6.166146 | 6.149813 | Vela / Vela |
| `alloc_churn_mixed` | 16.518292 | 19.976250 | 23.858125 | 15.290938 | 18.882105 | 21.940562 | Vela / Vela |
| `nested_map_vec_mut` | 5.016563 | 5.974979 | 5.995417 | 5.164458 | 5.812479 | 5.734792 | Vela / Vela |
| `bytes_find_any` | 10.771875 | 42.904521 | 11.713875 | 10.329104 | 40.529646 | 11.670417 | Vela / Vela |
| `utf8_validate_16mb` | 0.869209 | 1.069999 | 1.405833 | 0.811688 | 1.007854 | 1.442749 | Vela / Vela |
| `f64_parse_and_fmt` | 3.694208 | 4.175417 | 4.783605 | 3.164854 | 3.550584 | 4.394626 | Vela / Vela |
| `wire_varint_codec` | 9.915916 | 10.182896 | 12.069542 | 7.698459 | 9.310875 | 10.730437 | Vela / Vela |
| `zstd_decompress` | 3.222000 | 2.932750 | 3.939604 | 2.638500 | 2.869021 | 3.498813 | Blood / Vela |
| `sha256_16mb` | 5.654187 | 6.692229 | 6.676020 | 6.156417 | 7.156646 | 7.060917 | Vela / Vela |

## Cost of compiling Vela

The [compiler comparison](compiler.json) measures prebuilt executables on the same input. It includes process startup and output. It excludes rebuilding the compiler and running the compiled application. Each workload used one warm-up per compiler and 40 randomized, balanced pairs. Every output matched byte for byte. Negative changes favor stage 1. These measurements are descriptive.

| Input and command | Seed CPU µs | Stage 1 CPU µs | CPU change | Seed wall µs | Stage 1 wall µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Islands `check` | 2,353.500 | 2,436.500 | +3.53% | 4,016.354 | 4,081.250 |
| Islands `asm` | 2,827.500 | 2,910.000 | +2.92% | 4,632.458 | 4,589.083 |
| Web `check` | 4,553.000 | 4,784.500 | +5.08% | 6,231.938 | 6,376.208 |
| Web `asm` | 5,214.500 | 5,305.000 | +1.74% | 7,020.230 | 7,150.542 |
| 41 workloads `check` | 8,006.000 | 8,585.500 | +7.24% | 9,910.459 | 10,447.499 |
| 41 workloads `asm` | 10,426.500 | 11,588.000 | +11.14% | 12,333.438 | 13,641.083 |

## Earlier worker experiment

The first integrated build linked the worker object but still called a local fallback. The generated assembly bound directly to its weak function definition. The final build instead uses a data slot that the linker fills for the native worker. A [regression test](../../../packages/vela-sqlite/tests/sqlite_api.py) exercises a real compiled query and checks the resolver state before and after the call. It failed on the earlier build and passed after the binding fix.

The [earlier measurements](control/) are separate from the final two passes. The first 40 four-worker pairs were inconclusive against both prior Vela builds. That experiment stopped after one pass. Its results describe the fallback build and do not count as evidence for the corrected worker.

| Earlier workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| [fib](control/kernels.json) | 154.584 | 2,063.842 W | 2,083.012 W | — | — |
| [lcg](control/kernels.json) | 64.653 | 4,134.479 W | 4,106.549 W | — | — |
| [remainder](control/kernels.json) | 3,349.646 | 4,105.993 W | 4,104.577 W | — | — |
| [hailstone](control/kernels.json) | 1,638.432 | 2,068.921 W | 2,062.188 W | — | — |
| [strings](control/kernels.json) | 542.156 | 1,183.440 W | 3,131.110 W | — | — |
| [structs](control/kernels.json) | 3,090.828 | 3,866.882 W | 3,860.104 W | — | — |
| [heap](control/kernels.json) | 784.027 | 2,098.350 W | 2,109.554 W | — | — |
| [modules](control/kernels.json) | 22.324 | 780.832 W | 773.371 W | — | — |
| [signed](control/kernels.json) | 1,174.590 | 1,598.283 W | 1,316.174 W | — | — |
| [smooth](control/kernels.json) | 1,604.887 | 2,052.571 W | 2,046.358 W | — | — |
| [window](control/kernels.json) | 1,207.107 | 2,116.850 W | 2,109.450 W | — | — |
| [counts](control/kernels.json) | 658.630 | 1,219.766 W | 1,985.257 W | — | — |
| [packets](control/kernels.json) | 305.027 | 1,170.104 W | 1,169.396 W | — | — |
| [textstat](control/apps.json) | 2,756.500 | 4,204.000 W | 6,382.500 W | 4,356.000 W | 54,503.000 W |
| [ledger](control/apps.json) | 3,327.000 | 3,944.000 W | 3,946.000 W | 3,772.000 W | 77,740.500 W |
| [manifest](control/apps.json) | 2,340.500 | 2,810.000 W | 2,987.000 W | 10,649.000 W | 50,752.500 W |
| [balance](control/apps.json) | 9,049.500 | 9,548.500 W | 9,640.500 W | 9,335.500 W | 53,844.000 W |
| [tokens](control/apps.json) | 1,760.000 | 2,055.000 W | 2,138.000 W | 3,577.500 W | 47,213.500 W |
| [expenses](control/apps.json) | 8,647.000 | 8,956.500 W | 9,189.000 W | 10,820.500 W | 54,229.500 W |
| [http](control/http.json) | 6,597.000 | 7,304.000 W | 7,217.500 W | 7,049.500 W | 53,342.500 W |
| [http-patch](control/structured.json) | 6,900.500 | 7,582.500 W | 7,677.500 W | 7,497.500 W | 52,106.500 W |
| [tcp](control/tcp.json) | 2,433.500 | 3,004.500 W | 2,800.000 W | 2,707.000 ? | 49,401.500 W |
| [fanout](control/fanout.json) | 3,421.000 | 5,565.500 W | 4,627.500 W | 3,918.500 ? | 54,128.500 W |
| [web_notes](control/web.json) | 84.388 | 98.463 W | 98.650 W | — | — |
| [web_notes_4](control/pool.json) | 95.489 | 118.860 W | 114.431 W | — | — |

The [earlier 41-row run](control/full.json) led both rivals in 39 rows. The other rows were blake3_16mb, service_dispatch. See the paired samples against the [pre-slowdown worker](control/web-versions.json) and [immediate predecessor](control/web-last.json).

## Reproduction

Run the [stage 1 checks](../../../docs/bootstrap.md) on a clean checkout. Run [benchmarks](../../README.md) serially and use a new report directory. To validate the recorded CPU comparisons, all 41 checksums and paired worker orders without rerunning the timers, use the following command at the repository root.

```sh
python3 -B bench/check_stage.py bench/results/v0.6-compiler
```
