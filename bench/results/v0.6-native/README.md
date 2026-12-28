# Vela 0.6.0-dev · Seventeen compiler modules

Stage 1 used **22.25% less CPU** to emit the full benchmark assembly than the previous stage 1. The repeat saved **22.13%**. Both prebuilt drivers generated identical bytes from the same input. Against the updated Rust seed, stage 1 still used 3.31% more CPU to emit the full suite.

Vela led both rivals on **40 of 41 workloads in each final pass**. Service dispatch was the only miss. Rust led by 0.04% and 0.29%, respectively. In the 24-order recheck, the paired NEON provider reduced BLAKE3 time by 34.88% against the previous Vela build. This is a single-threaded native library improvement.

| Strict CPU tests against Blood and Rust | First pass | Repeat |
| --- | ---: | ---: |
| 13 kernels | 26 wins, 0 inconclusive, 0 losses | 26 wins, 0 inconclusive, 0 losses |
| 10 applications | 14 wins, 6 inconclusive, 0 losses | 18 wins, 2 inconclusive, 0 losses |
| 1- and 4-worker notebook | 4 wins, 0 inconclusive, 0 losses | 4 wins, 0 inconclusive, 0 losses |

### What changed

Four new [compiler modules](../../../docs/bootstrap.md) calculate type layouts and ownership masks, plan local text storage, compute register live intervals and emit integer constants for ARM64. The scanner passes up to 256 tokens at once. The compiler indexes reserved runtime names, caches record layouts and skips backend optimization after checking. The bootstrap assembles independent modules in parallel and compares the files it actually linked.

Rust remains responsible for the syntax tree and IR, general borrow and move checking, most optimizations and most ARM64 output. The seed remains independent. Use `VELA_STAGE=1 ./vela` to select the partially self-hosted compiler.

### Verification

The previous stage 1, new seed and new stage 1 produced identical checks, maps and assembly for [179 sources](programs.json). They also agreed on all 15 expected rejections. The bootstrap verified 39,090 token batch cases, 2,355 syntax trees, 2,553 diagnostics, 510 record masks, 831 register frames, 57 text storage cases and 69,040 immediate sequences. All 17 bootstrap modules, Islands, Tokens and the 41-row program reproduced byte for byte.

On Apple Silicon, 443 Python tests ran without skips and all 819 native reference cases passed. The Linux ARM64 integration run passed 166 Python tests, with two Darwin-only TCP checks skipped. The new Zstd decoder passed 4,200 additional AddressSanitizer and UndefinedBehaviorSanitizer comparisons. The paired BLAKE3 provider matched 5,154 complete 131-byte outputs against stock C in a separate sanitizer run, plus known-answer and incremental API tests. The [codec tests](../../upstream/full/test_zstd.py) cover unaligned inputs, overlapping in-place output, dictionary frames and short Vela checksum tails.

### How to read the tables

The measured snapshot builds on the prior compiler release sources. Separate HTTP and Web work in the shared checkout is outside the timing comparison. The compiler also passed a separate verification in the shared checkout with 503 Python tests, no skips and all 26 strict kernel comparisons. Its two drivers agreed on 190 accepted files and 23 rejections. The host was an Apple M4 Pro running macOS 27.2.1, Vela 0.6.0-dev, optimized Blood 0.0.24 and Rust 1.98.1. Elapsed-time rankings and compiler measurements are separate from strict CPU results.

In the CPU tables each rival column shows its own time and Vela’s verdict. **W** means a Vela win, **L** a loss and **?** an inconclusive comparison. The project requires at least a 3% median CPU improvement and a significant paired sign test with the suite’s multiple-comparison adjustment. C and PHP are additional comparisons where available. Application fixtures are synthetic.

## Final focused measurements

In the [four-way comparison](paired-focus.json), the previous Vela executable is rebuilt from the prior sources. Every program computes the original result. Each row runs all 24 orders of the four executables, with five samples per process. The table shows median elapsed milliseconds. The final columns count how many of the 24 orders Vela finished faster than each rival.

| Workload | Previous Vela | New Vela | Blood | Rust | Change vs previous | Faster than Blood | Faster than Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| arena_alloc_20k | 0.317667 | 0.315520 | 0.332083 | 0.349688 | -0.68% | 22 | 23 |
| zstd_decompress | 2.427646 | 2.377250 | 2.470896 | 2.974729 | -2.08% | 22 | 24 |
| blake3_16mb | 7.164208 | 4.665584 | 4.882937 | 7.184271 | -34.88% | 24 | 24 |

The [arena](../../upstream/full/vela/vectors.vel) keeps its mixing constants in locals for both loops. Every record is stored, then every word is read in a separate pass. In the emitted ARM64, the normal fill loop went from 20 instructions to 12 per record and the digest loop from 23 to 12 per word. The measured workload includes allocation and release. Small differences from the previous build may be noise.

The [Zstandard decoder](../../upstream/full/zstd.md) uses a wider padded literal copy and a cheaper bitstream guard in the private build of the pinned C library. The Vela loop folds two words per iteration, then a word or individual bytes as needed. The input, decompressed bytes, frame verification, allocation and checksum order are unchanged. The improvement includes native library work.

The [BLAKE3 provider](../../upstream/full/blake3.md) processes eight independent inputs as two interleaved NEON groups on one thread. It uses the official 1.8.9 C implementation with a local scheduling change. Rounds, validation, input size, digest and checksum remain unchanged. The Rust worker uses its locked crate and Blood uses its own standard library. The speedup is specific to the native provider used by the benchmark.

The [instrumented codec run](paired-codec.json) separates setup, native execution and remaining work, including checksum and cleanup. Each figure is the median of the final four calls from each of 12 processes. These probes add instrumentation. Separately computed medians need not sum to the full-suite timing.

| Workload | Setup µs | Native call µs | Finish µs | Native fraction of summed medians |
| --- | ---: | ---: | ---: | ---: |
| zstd_decompress | 23.021 | 1,892.583 | 536.854 | 77.17% |
| blake3_16mb | 0.250 | 4,835.833 | 0.375 | 99.99% |

## Final results for all 41 pinned Blood workloads

All 41 checksums matched on all three workers in both passes. Each process takes five samples. The listed times are the medians across six execution orders, in milliseconds. These elapsed-time leads are separate from the strict CPU comparisons.

| Run | Ahead of both | Ahead of Blood | Ahead of Rust | Rows without an outright lead |
| --- | ---: | ---: | ---: | ---: |
| [First](paired.json) | 40 | 41 | 40 | service_dispatch |
| [Repeat](paired-repeat.json) | 40 | 40 | 40 | service_dispatch |

The same 40 workloads led both passes. The full-suite Vela assembly is byte-identical to the assembly measured before the provider change. The earlier three passes and their control measurements appear below.

| Workload | Vela 1 | Blood 1 | Rust 1 | Vela 2 | Blood 2 | Rust 2 | Leader 1 / 2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| vec_sum_i64 | 0.275541 | 0.357438 | 0.350021 | 0.287333 | 0.381937 | 0.406396 | Vela / Vela |
| bytes_eq | 0.141813 | 0.146437 | 0.148500 | 0.147958 | 0.151417 | 0.156417 | Vela / Vela |
| str_split_lines | 0.305021 | 0.827604 | 0.858584 | 0.305291 | 0.902749 | 0.889021 | Vela / Vela |
| u64_to_str | 11.611708 | 19.506688 | 26.310813 | 11.779708 | 19.768896 | 26.804625 | Vela / Vela |
| str_to_u64 | 0.607250 | 0.954083 | 2.289229 | 0.610667 | 0.974167 | 2.336292 | Vela / Vela |
| hex_encode | 0.098563 | 0.139375 | 0.137063 | 0.095354 | 0.135437 | 0.138292 | Vela / Vela |
| hex_decode | 0.214896 | 0.285354 | 0.902208 | 0.215458 | 0.290125 | 0.925334 | Vela / Vela |
| json_parse | 1.183979 | 1.883937 | 6.847812 | 1.278917 | 1.978958 | 7.213750 | Vela / Vela |
| blake3_16mb | 4.708105 | 4.899021 | 7.241979 | 4.766395 | 4.992104 | 7.402771 | Vela / Vela |
| arena_alloc_20k | 0.312563 | 0.334437 | 0.350812 | 0.321645 | 0.358125 | 0.361646 | Vela / Vela |
| interner_100k | 0.674917 | 0.847916 | 2.616042 | 0.689979 | 0.822917 | 2.723146 | Vela / Vela |
| bitset_and | 0.022104 | 0.053771 | 0.047063 | 0.022416 | 0.054417 | 0.046979 | Vela / Vela |
| map_u64_lookup | 0.067250 | 0.357876 | 0.453396 | 0.068292 | 0.375729 | 0.474000 | Vela / Vela |
| map_str_insert | 2.048792 | 2.494813 | 4.182708 | 2.081417 | 2.489292 | 4.195875 | Vela / Vela |
| diff_10k | 1.051354 | 2.294563 | 2.034084 | 1.045292 | 2.358146 | 2.002708 | Vela / Vela |
| str_push | 0.076312 | 0.627437 | 0.404541 | 0.075104 | 0.580979 | 0.398958 | Vela / Vela |
| map_count_words | 5.661396 | 7.174313 | 8.097834 | 5.759208 | 7.317125 | 8.271417 | Vela / Vela |
| vec_sort_str | 0.898000 | 2.112334 | 1.977437 | 0.912501 | 2.152000 | 2.020875 | Vela / Vela |
| str_join | 12.408834 | 12.905791 | 15.990604 | 12.517958 | 12.987103 | 16.263647 | Vela / Vela |
| vec_sort_u64 | 0.638333 | 0.759270 | 2.106813 | 0.629313 | 0.732604 | 2.055063 | Vela / Vela |
| bytes_push | 0.130104 | 1.362896 | 1.379979 | 0.129458 | 1.559792 | 1.382791 | Vela / Vela |
| map_insert_u64 | 10.456875 | 16.159521 | 48.297979 | 10.390250 | 16.103458 | 47.802208 | Vela / Vela |
| vec_index_write | 0.001541 | 1.118396 | 0.999625 | 0.001500 | 1.149250 | 1.016646 | Vela / Vela |
| vec_push_pop | 0.662000 | 2.822395 | 4.625355 | 0.643230 | 2.677333 | 4.401667 | Vela / Vela |
| vec_push | 0.269396 | 1.573230 | 3.325271 | 0.265479 | 1.591437 | 3.311750 | Vela / Vela |
| heapsort | 54.602229 | 61.575395 | 60.299667 | 54.114666 | 62.024021 | 60.362313 | Vela / Vela |
| nbody | 39.291750 | 69.413270 | 39.959729 | 39.241166 | 69.045271 | 39.555854 | Vela / Vela |
| particles | 22.431041 | 99.112229 | 53.120374 | 22.305729 | 98.099313 | 52.687250 | Vela / Vela |
| hashmap | 3.001354 | 3.377625 | 3.357063 | 3.076666 | 3.485417 | 3.626396 | Vela / Vela |
| ast_enum_fold | 2.539979 | 3.002395 | 2.965083 | 2.700209 | 3.000229 | 2.938896 | Vela / Vela |
| closure_hof_chain | 0.506062 | 0.756583 | 0.754126 | 0.507104 | 0.755500 | 0.758188 | Vela / Vela |
| fails_propagate | 1.370667 | 1.958604 | 2.406646 | 1.376062 | 1.955896 | 2.392375 | Vela / Vela |
| service_dispatch | 6.143750 | 6.158958 | 6.141312 | 6.133417 | 6.118834 | 6.115583 | Rust / Rust |
| alloc_churn_mixed | 14.843875 | 18.231396 | 21.575646 | 15.144208 | 18.444188 | 21.585042 | Vela / Vela |
| nested_map_vec_mut | 4.444312 | 5.088083 | 5.031250 | 4.554833 | 5.251521 | 5.166979 | Vela / Vela |
| bytes_find_any | 8.827708 | 33.603583 | 9.756374 | 8.899312 | 33.908209 | 9.867375 | Vela / Vela |
| utf8_validate_16mb | 0.681000 | 0.876625 | 1.222479 | 0.684521 | 0.887250 | 1.217105 | Vela / Vela |
| f64_parse_and_fmt | 3.020875 | 3.285709 | 4.202063 | 2.993479 | 3.195646 | 4.054125 | Vela / Vela |
| wire_varint_codec | 7.816271 | 8.940834 | 9.954021 | 7.070208 | 8.462687 | 9.683708 | Vela / Vela |
| zstd_decompress | 2.472167 | 2.567791 | 3.077604 | 2.493188 | 2.558083 | 3.160167 | Vela / Vela |
| sha256_16mb | 5.582333 | 6.485021 | 6.544145 | 5.574541 | 6.519062 | 6.506958 | Vela / Vela |

## Compiling a Vela program

These are process CPU and elapsed times for prebuilt compilers, including process startup and output. They exclude rebuilding the compiler, system assembly, native linking and running the application. Each comparison uses one warm-up per compiler and 40 balanced pairs in a randomized order. Every paired output matched byte for byte. Negative changes mean less time for the new stage 1.

Both previous-stage comparisons use the [13-module executable](../v0.6-compiler/compiler.json) on the current source files. The new compiler was rebuilt between comparisons. The seed comparison uses the current Rust seed on the same inputs. Compare values within each pair of columns because background load varied between runs.

### [Previous stage 1](previous.json)

| Input and command | Reference CPU µs | New CPU µs | CPU change | Faster pairs | Reference wall µs | New wall µs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Islands check | 2,322.000 | 2,192.000 | -5.60% | 25 | 3,702.312 | 3,686.062 |
| Islands asm | 2,681.500 | 2,683.000 | +0.06% | 19 | 4,170.395 | 4,234.688 |
| Web check | 4,479.500 | 3,312.000 | -26.06% | 40 | 5,994.980 | 4,930.270 |
| Web asm | 5,410.000 | 4,239.000 | -21.65% | 40 | 7,160.416 | 5,979.479 |
| Full suite check | 8,526.000 | 6,130.000 | -28.10% | 40 | 10,343.042 | 7,844.688 |
| Full suite asm | 10,311.500 | 8,017.000 | -22.25% | 40 | 12,073.938 | 9,826.167 |

### [Previous stage 1, recheck](previous-repeat.json)

| Input and command | Reference CPU µs | New CPU µs | CPU change | Faster pairs | Reference wall µs | New wall µs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Islands check | 2,424.000 | 2,366.500 | -2.37% | 23 | 3,910.375 | 3,824.146 |
| Islands asm | 2,549.000 | 2,515.500 | -1.31% | 24 | 4,008.000 | 3,940.749 |
| Web check | 4,511.000 | 3,279.500 | -27.30% | 40 | 6,222.042 | 4,821.791 |
| Web asm | 5,247.000 | 4,240.000 | -19.19% | 40 | 6,848.792 | 5,841.062 |
| Full suite check | 9,061.500 | 6,300.000 | -30.48% | 40 | 10,769.000 | 7,982.333 |
| Full suite asm | 10,969.500 | 8,542.000 | -22.13% | 40 | 12,592.959 | 10,387.125 |

### [Current Rust seed](compiler.json)

| Input and command | Reference CPU µs | New CPU µs | CPU change | Faster pairs | Reference wall µs | New wall µs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Islands check | 3,101.500 | 3,151.500 | +1.61% | 22 | 5,136.333 | 5,257.875 |
| Islands asm | 3,028.000 | 3,460.500 | +14.28% | 13 | 4,911.895 | 5,226.292 |
| Web check | 4,548.000 | 4,768.500 | +4.85% | 18 | 7,478.125 | 8,319.834 |
| Web asm | 4,846.000 | 4,835.000 | -0.23% | 19 | 6,637.334 | 6,766.917 |
| Full suite check | 6,488.500 | 7,122.500 | +9.77% | 4 | 8,366.562 | 8,968.333 |
| Full suite asm | 10,066.500 | 10,400.000 | +3.31% | 13 | 12,474.791 | 12,704.875 |

## Kernels

### First pass

Against Blood and Rust, 26 wins, 0 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `fib` | 157.299 | 2,159.446 W | 2,129.162 W | — | — |
| `lcg` | 65.415 | 4,226.514 W | 4,157.333 W | — | — |
| `remainder` | 3,421.153 | 4,153.569 W | 4,131.757 W | — | — |
| `hailstone` | 1,653.861 | 2,104.542 W | 2,129.762 W | — | — |
| `strings` | 662.022 | 1,198.759 W | 3,143.600 W | — | — |
| `structs` | 3,126.333 | 3,873.167 W | 3,903.590 W | — | — |
| `heap` | 818.854 | 2,113.463 W | 2,147.037 W | — | — |
| `modules` | 23.591 | 799.875 W | 793.462 W | — | — |
| `signed` | 1,213.200 | 1,601.153 W | 1,357.361 W | — | — |
| `smooth` | 1,611.191 | 2,047.667 W | 2,068.500 W | — | — |
| `window` | 1,228.003 | 2,128.588 W | 2,115.483 W | — | — |
| `counts` | 731.657 | 1,261.410 W | 2,168.463 W | — | — |
| `packets` | 323.541 | 1,218.956 W | 1,169.531 W | — | — |

Raw samples in [kernels](kernels.json).

### Repeat

Against Blood and Rust, 26 wins, 0 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `fib` | 160.518 | 2,143.850 W | 2,160.675 W | — | — |
| `lcg` | 66.381 | 4,323.819 W | 4,201.556 W | — | — |
| `remainder` | 3,449.646 | 4,301.833 W | 4,313.674 W | — | — |
| `hailstone` | 1,664.167 | 2,143.562 W | 2,132.158 W | — | — |
| `strings` | 687.353 | 1,199.780 W | 3,340.219 W | — | — |
| `structs` | 3,247.215 | 4,021.486 W | 4,035.188 W | — | — |
| `heap` | 866.608 | 2,163.625 W | 2,187.608 W | — | — |
| `modules` | 23.386 | 836.178 W | 823.752 W | — | — |
| `signed` | 1,239.924 | 1,670.132 W | 1,385.365 W | — | — |
| `smooth` | 1,652.160 | 2,146.496 W | 2,128.704 W | — | — |
| `window` | 1,320.175 | 2,190.254 W | 2,187.537 W | — | — |
| `counts` | 712.803 | 1,298.180 W | 2,134.012 W | — | — |
| `packets` | 316.028 | 1,200.627 W | 1,209.245 W | — | — |

Raw samples in [repeat](repeat.json).

## Application CPU

### First pass

Against Blood and Rust, 14 wins, 6 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `textstat` | 3,834.000 | 5,788.000 W | 8,574.500 W | 6,022.500 W | 75,564.000 W |
| `ledger` | 4,882.500 | 5,995.000 W | 5,681.500 W | 5,668.000 W | 107,429.500 W |
| `manifest` | 3,529.000 | 4,122.500 W | 4,463.500 W | 14,725.500 W | 68,636.000 W |
| `balance` | 11,858.500 | 12,682.000 W | 12,430.000 ? | 12,265.000 ? | 68,302.500 W |
| `tokens` | 2,758.000 | 2,993.500 ? | 2,986.500 ? | 4,900.500 W | 61,177.000 W |
| `expenses` | 10,824.500 | 11,503.000 ? | 11,933.000 W | 13,747.000 W | 65,708.000 W |
| `http` | 8,204.500 | 9,009.000 W | 8,690.000 ? | 8,821.000 ? | 61,343.500 W |
| `http-patch` | 9,091.000 | 9,727.500 ? | 9,848.000 W | 10,114.500 W | 63,563.500 W |
| `tcp` | 3,240.500 | 4,110.000 W | 3,622.500 W | 3,650.000 W | 63,009.500 W |
| `fanout` | 5,142.000 | 7,588.000 W | 6,371.000 W | 4,929.000 ? | 57,411.500 W |

Raw samples in [apps](apps.json), [http](http.json), [structured](structured.json), [tcp](tcp.json), [fanout](fanout.json).

### Repeat

Against Blood and Rust, 18 wins, 2 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `textstat` | 3,223.500 | 4,786.000 W | 7,452.500 W | 5,020.000 W | 64,884.000 W |
| `ledger` | 3,558.500 | 4,225.500 W | 4,193.500 W | 3,992.000 W | 89,893.500 W |
| `manifest` | 2,739.000 | 3,225.000 W | 3,467.500 W | 12,158.000 W | 56,619.500 W |
| `balance` | 11,359.000 | 12,076.000 W | 12,009.000 W | 11,880.000 ? | 68,643.500 W |
| `tokens` | 2,175.500 | 2,411.500 W | 2,517.000 W | 4,092.500 W | 52,477.500 W |
| `expenses` | 9,539.500 | 9,999.500 W | 10,282.500 W | 12,387.500 W | 60,805.500 W |
| `http` | 8,477.000 | 9,058.500 ? | 9,275.000 W | 9,060.500 ? | 65,215.500 W |
| `http-patch` | 8,302.000 | 8,625.500 W | 8,694.000 ? | 8,529.500 ? | 60,777.000 W |
| `tcp` | 2,607.500 | 3,225.000 W | 3,061.500 W | 2,892.500 W | 55,146.500 W |
| `fanout` | 5,870.500 | 8,367.500 W | 7,432.000 W | 5,679.000 ? | 65,663.000 W |

Raw samples in [apps-repeat](apps-repeat.json), [http-repeat](http-repeat.json), [structured-repeat](structured-repeat.json), [tcp-repeat](tcp-repeat.json), [fanout-repeat](fanout-repeat.json).

## Notebook CPU

### First pass

Against Blood and Rust, 4 wins, 0 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `web_notes` | 80.929 | 100.801 W | 100.624 W | — | — |
| `web_notes_4` | 154.508 | 206.742 W | 207.813 W | — | — |

Raw samples in [web](web.json), [pool](pool.json).

### Repeat

Against Blood and Rust, 4 wins, 0 inconclusive, 0 losses.

| Workload | Vela µs | Blood µs | Rust µs | C µs | PHP µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `web_notes` | 73.026 | 94.281 W | 95.434 W | — | — |
| `web_notes_4` | 99.198 | 125.166 W | 125.869 W | — | — |

Raw samples in [web-repeat](web-repeat.json), [pool-repeat](pool-repeat.json).

## Before the paired NEON change

In the [four-way comparison](focus.json), the previous Vela executable is rebuilt from the prior sources. Every program computes the original result. Each row runs all 24 orders of the four executables, with five samples per process. The table shows median elapsed milliseconds. The final columns count how many of the 24 orders Vela finished faster than each rival.

| Workload | Previous Vela | New Vela | Blood | Rust | Change vs previous | Faster than Blood | Faster than Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| arena_alloc_20k | 0.412562 | 0.383458 | 0.413355 | 0.432438 | -7.05% | 19 | 20 |
| zstd_decompress | 3.243438 | 3.006979 | 3.133833 | 3.825667 | -7.29% | 15 | 23 |
| blake3_16mb | 9.529271 | 9.765021 | 6.608521 | 9.787687 | +2.47% | 0 | 12 |

The initial BLAKE3 worker used the unmodified 1.8.9 C library. It trailed Blood across all 24 orders. The provider change above was made after these initial runs.

The [instrumented codec run](codec.json) separates setup, native execution and remaining work, including checksum and cleanup. Each figure is the median of the final four calls from each of 12 processes. These probes add instrumentation. Separately computed medians need not sum to the full-suite timing.

| Workload | Setup µs | Native call µs | Finish µs | Native fraction of summed medians |
| --- | ---: | ---: | ---: | ---: |
| zstd_decompress | 26.541 | 2,234.646 | 610.667 | 77.81% |
| blake3_16mb | 0.250 | 8,344.479 | 0.500 | 99.99% |

## Initial suite with the stock hash provider

Each build passed all 41 published checksums. Every row uses six language orders with five timed samples per process. Values are medians of process medians in milliseconds. These elapsed-time rankings are descriptive. A smaller time leads, even if the difference is below 3%.

The first run overlapped heavy browser rendering and other machine activity. A repeat and an extra run checked the effect of this variability. A one-minute system load reading reached 48 on a 14-core host. The extra pass was scheduled before the repeat finished. All passes are retained. The benchmarks themselves ran one at a time.

| Pass | Ahead of both | Ahead of Blood | Ahead of Rust | Rows without an outright lead |
| --- | ---: | ---: | ---: | ---: |
| [First, high contention](full.json) | 35 | 37 | 37 | ast_enum_fold, blake3_16mb, heapsort, interner_100k, service_dispatch, zstd_decompress |
| [Repeat](full-repeat.json) | 38 | 40 | 38 | blake3_16mb, bytes_eq, nbody |
| [Extra](full-extra.json) | 39 | 39 | 41 | blake3_16mb, zstd_decompress |

Vela led both the repeat and extra pass on 37 rows. It led all three passes on 33 rows.

### First, high contention

| Workload | Vela ms | Blood ms | Rust ms | Leader |
| --- | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.495937 | 1.191458 | 0.562729 | Vela |
| `bytes_eq` | 0.183125 | 0.248084 | 0.194896 | Vela |
| `str_split_lines` | 0.611000 | 1.508312 | 1.277542 | Vela |
| `u64_to_str` | 23.661895 | 53.844105 | 76.554708 | Vela |
| `str_to_u64` | 0.730167 | 1.321229 | 3.189834 | Vela |
| `hex_encode` | 0.114562 | 0.160604 | 0.171375 | Vela |
| `hex_decode` | 0.269479 | 0.340604 | 1.649938 | Vela |
| `json_parse` | 1.484771 | 3.327083 | 14.169396 | Vela |
| `blake3_16mb` | 14.551917 | 10.450021 | 12.628250 | Blood |
| `arena_alloc_20k` | 0.473104 | 0.536458 | 0.606187 | Vela |
| `interner_100k` | 2.430188 | 1.424562 | 6.496228 | Blood |
| `bitset_and` | 0.049750 | 0.077979 | 0.060792 | Vela |
| `map_u64_lookup` | 0.081083 | 0.450875 | 0.571167 | Vela |
| `map_str_insert` | 3.410292 | 4.275438 | 8.185603 | Vela |
| `diff_10k` | 1.935937 | 3.762417 | 3.264541 | Vela |
| `str_push` | 0.094312 | 0.793458 | 0.492937 | Vela |
| `map_count_words` | 8.238812 | 11.288625 | 12.589666 | Vela |
| `vec_sort_str` | 1.319166 | 3.878208 | 3.516583 | Vela |
| `str_join` | 18.084688 | 18.280250 | 24.468062 | Vela |
| `vec_sort_u64` | 0.806063 | 0.926042 | 2.703041 | Vela |
| `bytes_push` | 0.159312 | 2.045271 | 2.205521 | Vela |
| `map_insert_u64` | 18.849563 | 27.156312 | 81.734916 | Vela |
| `vec_index_write` | 0.001959 | 1.623896 | 1.293916 | Vela |
| `vec_push_pop` | 0.911208 | 4.551541 | 7.705042 | Vela |
| `vec_push` | 0.435896 | 3.151833 | 5.688562 | Vela |
| `heapsort` | 770.610167 | 293.154375 | 449.148854 | Blood |
| `nbody` | 81.126896 | 147.887229 | 81.632291 | Vela |
| `particles` | 36.293625 | 184.852042 | 86.058688 | Vela |
| `hashmap` | 8.021667 | 11.312354 | 9.381834 | Vela |
| `ast_enum_fold` | 4.358729 | 4.611583 | 4.199854 | Rust |
| `closure_hof_chain` | 0.629876 | 0.934625 | 0.920084 | Vela |
| `fails_propagate` | 1.803625 | 2.656021 | 3.326230 | Vela |
| `service_dispatch` | 7.903270 | 8.074563 | 7.817083 | Rust |
| `alloc_churn_mixed` | 23.829104 | 32.669146 | 32.938271 | Vela |
| `nested_map_vec_mut` | 7.673208 | 10.303146 | 8.207167 | Vela |
| `bytes_find_any` | 12.102375 | 52.016562 | 13.816125 | Vela |
| `utf8_validate_16mb` | 0.831208 | 1.095063 | 1.479437 | Vela |
| `f64_parse_and_fmt` | 3.588853 | 3.832979 | 4.941126 | Vela |
| `wire_varint_codec` | 9.781875 | 10.669125 | 12.450938 | Vela |
| `zstd_decompress` | 4.315666 | 3.300063 | 4.949104 | Blood |
| `sha256_16mb` | 7.165709 | 8.619771 | 8.593021 | Vela |

### Repeat

| Workload | Vela ms | Blood ms | Rust ms | Leader |
| --- | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.285104 | 0.414750 | 0.398104 | Vela |
| `bytes_eq` | 0.152729 | 0.154708 | 0.150271 | Rust |
| `str_split_lines` | 0.303416 | 0.899646 | 0.938291 | Vela |
| `u64_to_str` | 12.657480 | 20.750104 | 27.451230 | Vela |
| `str_to_u64` | 0.646416 | 0.982146 | 2.359500 | Vela |
| `hex_encode` | 0.102917 | 0.137917 | 0.141792 | Vela |
| `hex_decode` | 0.230187 | 0.293354 | 0.951937 | Vela |
| `json_parse` | 1.252020 | 2.196667 | 7.647354 | Vela |
| `blake3_16mb` | 7.507542 | 5.148187 | 7.489813 | Blood |
| `arena_alloc_20k` | 0.339687 | 0.344146 | 0.366291 | Vela |
| `interner_100k` | 0.698604 | 0.863812 | 2.841687 | Vela |
| `bitset_and` | 0.022604 | 0.056354 | 0.050688 | Vela |
| `map_u64_lookup` | 0.068334 | 0.359166 | 0.466645 | Vela |
| `map_str_insert` | 2.218250 | 2.525063 | 4.386437 | Vela |
| `diff_10k` | 1.067896 | 2.367542 | 2.141729 | Vela |
| `str_push` | 0.074708 | 0.638958 | 0.388750 | Vela |
| `map_count_words` | 5.800708 | 7.306500 | 8.433291 | Vela |
| `vec_sort_str` | 0.933958 | 2.189687 | 2.043271 | Vela |
| `str_join` | 12.588667 | 13.068854 | 16.407917 | Vela |
| `vec_sort_u64` | 0.647270 | 0.753042 | 2.054833 | Vela |
| `bytes_push` | 0.136437 | 1.682667 | 1.501812 | Vela |
| `map_insert_u64` | 11.787562 | 19.260084 | 53.661625 | Vela |
| `vec_index_write` | 0.001563 | 1.232104 | 1.055042 | Vela |
| `vec_push_pop` | 0.763688 | 3.059833 | 4.782458 | Vela |
| `vec_push` | 0.309583 | 1.726438 | 3.750520 | Vela |
| `heapsort` | 110.171937 | 155.499458 | 152.573792 | Vela |
| `nbody` | 60.939187 | 101.482042 | 54.810000 | Rust |
| `particles` | 33.375312 | 164.940229 | 80.259604 | Vela |
| `hashmap` | 5.952438 | 6.725000 | 7.708375 | Vela |
| `ast_enum_fold` | 4.033145 | 4.233938 | 4.254167 | Vela |
| `closure_hof_chain` | 0.742605 | 0.998416 | 1.099000 | Vela |
| `fails_propagate` | 2.073937 | 2.922563 | 3.413750 | Vela |
| `service_dispatch` | 8.227063 | 8.366229 | 8.354541 | Vela |
| `alloc_churn_mixed` | 21.086250 | 24.729416 | 31.159958 | Vela |
| `nested_map_vec_mut` | 5.681563 | 6.705458 | 6.463583 | Vela |
| `bytes_find_any` | 11.374813 | 43.460541 | 12.677250 | Vela |
| `utf8_validate_16mb` | 0.794145 | 1.054041 | 1.414979 | Vela |
| `f64_parse_and_fmt` | 3.529937 | 3.701522 | 4.571417 | Vela |
| `wire_varint_codec` | 8.037104 | 9.726896 | 10.852063 | Vela |
| `zstd_decompress` | 3.006833 | 3.033438 | 3.850833 | Vela |
| `sha256_16mb` | 6.483583 | 7.594000 | 7.698271 | Vela |

### Extra

| Workload | Vela ms | Blood ms | Rust ms | Leader |
| --- | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.283147 | 0.396562 | 0.393042 | Vela |
| `bytes_eq` | 0.145375 | 0.152124 | 0.151688 | Vela |
| `str_split_lines` | 0.307771 | 0.884791 | 0.881083 | Vela |
| `u64_to_str` | 11.826875 | 19.943271 | 26.936750 | Vela |
| `str_to_u64` | 0.629791 | 0.992209 | 2.355104 | Vela |
| `hex_encode` | 0.098417 | 0.137834 | 0.142187 | Vela |
| `hex_decode` | 0.217563 | 0.295583 | 0.926958 | Vela |
| `json_parse` | 1.240708 | 2.139604 | 7.207542 | Vela |
| `blake3_16mb` | 7.378479 | 4.997604 | 7.400875 | Blood |
| `arena_alloc_20k` | 0.351521 | 0.360813 | 0.379084 | Vela |
| `interner_100k` | 0.755375 | 0.916604 | 3.052291 | Vela |
| `bitset_and` | 0.023458 | 0.056605 | 0.048126 | Vela |
| `map_u64_lookup` | 0.068479 | 0.368375 | 0.462021 | Vela |
| `map_str_insert` | 2.177916 | 2.548750 | 4.349042 | Vela |
| `diff_10k` | 1.087021 | 2.350125 | 2.069125 | Vela |
| `str_push` | 0.073229 | 0.649833 | 0.397354 | Vela |
| `map_count_words` | 5.800125 | 7.389583 | 8.385791 | Vela |
| `vec_sort_str` | 0.919854 | 2.169646 | 2.033958 | Vela |
| `str_join` | 12.470230 | 12.985979 | 16.272313 | Vela |
| `vec_sort_u64` | 0.627854 | 0.726500 | 1.982208 | Vela |
| `bytes_push` | 0.132646 | 1.099584 | 1.427229 | Vela |
| `map_insert_u64` | 10.537792 | 16.413104 | 48.197666 | Vela |
| `vec_index_write` | 0.001521 | 1.137958 | 1.023834 | Vela |
| `vec_push_pop` | 0.673500 | 2.679313 | 4.536208 | Vela |
| `vec_push` | 0.273187 | 1.552271 | 3.321916 | Vela |
| `heapsort` | 57.450250 | 63.915937 | 63.547230 | Vela |
| `nbody` | 39.467584 | 69.385812 | 39.838479 | Vela |
| `particles` | 22.503374 | 99.100521 | 53.200167 | Vela |
| `hashmap` | 4.549229 | 4.606084 | 4.939917 | Vela |
| `ast_enum_fold` | 2.989688 | 3.176938 | 3.406334 | Vela |
| `closure_hof_chain` | 0.565708 | 0.792063 | 0.803145 | Vela |
| `fails_propagate` | 1.510146 | 2.227584 | 2.635041 | Vela |
| `service_dispatch` | 6.132208 | 6.215229 | 6.266917 | Vela |
| `alloc_churn_mixed` | 15.507354 | 18.450520 | 22.042292 | Vela |
| `nested_map_vec_mut` | 4.529146 | 5.217000 | 5.278625 | Vela |
| `bytes_find_any` | 9.459354 | 35.981541 | 10.223479 | Vela |
| `utf8_validate_16mb` | 0.788501 | 0.986978 | 1.413813 | Vela |
| `f64_parse_and_fmt` | 4.084500 | 4.820375 | 6.552354 | Vela |
| `wire_varint_codec` | 10.604917 | 12.851646 | 14.449125 | Vela |
| `zstd_decompress` | 2.683604 | 2.679041 | 3.227645 | Blood |
| `sha256_16mb` | 5.957333 | 6.712791 | 6.728812 | Vela |

## Engineering trials

These [exploratory samples](pilots.json) compare alternatives during development. They used the previous optimized worker binaries for Blood and Rust, the original inputs and the same checksum gate. Orders were randomized in groups. Each value is the median of process medians in milliseconds. Candidate names identify experiments only. The results above were collected independently using fresh worker builds.

| Workload and experiment | Groups | Baseline | Blood | Rust | Candidate medians in ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| blake3_16mb · Clang and target flags | 10 | 8.3538 | 5.8550 | 8.7214 | llvm 9.2701, m1 8.9269, m4 8.4330, size 8.8106, fast 8.2982, unroll 9.1834, loopalign 8.4842, m4ll 8.4509, llsize 8.5210 |
| zstd_decompress · Bit widths, state transitions and initial guards | 11 | 2.5403 | 2.5454 | 3.0983 | zserial32 2.5402, zserial64 2.5087, zpacked 2.5534, zpackedorig 2.5513, zrev 2.5152, zrevorig 2.5457, zplain 2.5498, zplainorig 2.5485, zguard0 2.4958, zguard1 2.4958, zguard2 2.5248 |
| arena_alloc_20k · Digest grouping and loop constants | 40 | 0.3246 | 0.3394 | 0.3592 | arflat0 0.3275, arflat1 0.3215, arrow0 0.3271, arrow1 0.3224, arearly0 0.3271, arearly1 0.3240, arold1 0.3218 |
| blake3_16mb · Equivalent NEON intrinsics | 10 | 7.3315 | 4.9699 | 7.3833 | br0 7.2837, br1 7.8150, br2 7.6313, br3 7.6334, br4 7.9036, br5 7.6283, br6 7.2874, br7 7.3329, br8 7.6716, br9 8.1725 |
| arena_alloc_20k · Moving constants out of the generated loops | 41 | 0.3243 | 0.3394 | 0.3617 | kfill 0.3247, kread 0.3245, kall 0.3220 |
| zstd_decompress · Literal copies, guards and mask generation | 15 | 2.5088 | 2.5558 | 3.0838 | zng 2.4512, zng64 2.4458, zng32 2.4547, zngback 2.4398, znlbase 2.5077, znlg 2.4340, znlg64 2.4534, znwbase 2.4783, znwg 2.4203, znwg64 2.4563 |
| arena_alloc_20k · Grouped arena fill with scalar tails | 45 | 0.3180 | 0.3339 | 0.3495 | arold1 0.3154, arblock20 0.3147, arblock21 0.3151, arblock40 0.3139 |
| zstd_decompress · Confirmation of copy and guard candidates | 41 | 2.4303 | 2.4738 | 2.9763 | znwg 2.3807, znlg 2.3861, zng 2.3903, zng64 2.3988 |
| arena_alloc_20k · Shared mixing helper with one, two or four rows per step | 40 | 0.3263 | 0.3456 | 0.3635 | arcompact0 0.3275, arcompact1 0.3251, arcompact2 0.3254 |
| zstd_decompress · One, two, four or eight words per checksum step | 24 | 2.5433 | 2.5639 | 3.0998 | znwg 2.4876, zfold0 2.4792, zfold1 2.4706, zfold2 2.4919, zfold3 2.4904, zfold4 2.4742 |
| zstd_decompress · Stream reload and branch hints | 15 | 2.4945 | 2.5470 | 3.0891 | zwcontrol 2.4673, zwdirect 2.4775, zwshort 2.4669, zwtail 2.4702, zwmin 2.4978, zmorew 2.4832, zordinaryw 2.4892, zfallw 2.4902, zmoreg 2.4665, zordinaryg 2.4940, zfallg 2.4799 |
| blake3_16mb · Backend scheduling and register allocation | 10 | 7.3166 | 4.9867 | 7.3685 | b3reglo 7.3154, b3reghi 7.4023, b3top 7.2975, b3btm 7.4065, b3post 7.4432, b3nosc 7.2913, b3noclust 7.3157, b3regtop 7.3634, b3regbtm 7.3027, b3volatile 7.3503, b3mem 7.3552, b3limit 7.2622, b3postbtm 7.4990 |
| blake3_16mb · Wider library batches, with and without interleaving | 14 | 7.5576 | 5.1392 | 7.5522 | degree8 7.4533, duo1 4.8806, duo2 5.0739, duo7 6.4786, duovol 4.9288 |

## Reproduction

Use the [benchmark commands](../../README.md) with a fresh output directory and run the suites sequentially. To verify the saved samples without timing anything, run the following command at the project root.

```sh
python3 -B bench/check_stage.py --compiler-update bench/results/v0.6-native
```
