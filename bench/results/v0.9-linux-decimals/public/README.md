# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `65b66a0`](https://github.com/xcrap/vela/commit/65b66a095ebec2eed2da3c79eecdff5a8b0d6cb4), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Vela led 9 of the 21 rows, Blood led 12 and Rust led 0. Counting each set of language samples once gives 7 for Vela, 12 for Blood and 0 for Rust.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 56.5573 | 195.7085 | 44.2933 | ripgrep 85.3494, GNU grep 174.5571 |
| [Source code](search/wall.json) | ms | 127.4947 | 213.5718 | 67.1871 | ripgrep 110.6907 |
| [Whole folder](search/wall.json) | ms | 101.9403 | 98.5181 | 85.3215 | ripgrep 119.0441 |
| [JSON filter · jq](search/wall.json) | ms | 26.1076 | 39.4460 | 40.9971 | jq 664.9238 |
| [JSON filter · jaq](search/wall.json) | ms | 26.1076 | 39.4460 | 40.9971 | jaq 647.6814 |
| [Column sum · gawk](search/wall.json) | ms | 39.0120 | 63.9940 | 52.0853 | gawk 154.4523 |
| [Column sum · mawk](search/wall.json) | ms | 39.0120 | 63.9940 | 52.0853 | mawk 137.9796 |
| [GSoC 2018](streams/wall.json) | ms | 6.5812 | 8.9932 | 6.6147 | simdjson 8.6289 |
| [Canada](streams/wall.json) | ms | 2.3756 | 8.2892 | 3.2553 | simdjson 4.7047 |
| [CITM catalog](streams/wall.json) | ms | 1.3220 | 2.6135 | 1.3129 | simdjson 1.7167 |
| [Zlib Level 1](media/results.json) | ms | 1619.6795 | 2011.3708 | 1412.9876 | libdeflate 1780.8123 |
| [Zlib Level 6](media/results.json) | ms | 3950.3696 | 4134.5192 | 2811.9252 | libdeflate 4340.9676 |
| [Zlib Level 9](media/results.json) | ms | 10898.5128 | 10781.9872 | 6529.0940 | libdeflate 11568.5680 |
| [Zlib Decompress](media/results.json) | ms | 592.6314 | 771.8777 | 598.2747 | libdeflate 723.2823 |
| [Map coordinates](media/results.json) | ms | 11.8941 | 11.1597 | 10.3383 | fast_float 13.5940 |
| [Long decimals](media/results.json) | ms | 51.2157 | 271.6967 | 90.3652 | fast_float 102.3002 |
| [JPEG](media/results.json) | ms | 42.6078 | 49.0977 | 45.6669 | libjpeg-turbo 50.0297 |
| [Lossless WebP](media/results.json) | ms | 23.0899 | 29.5456 | 19.6668 | libwebp 29.9561 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

## What each comparison includes

- Search and CLI measurements include startup, file access and output. Each task ran 20 times per worker. Every output matched the expected result, allowing for traversal order where applicable.
- Each JSON reader reported all 13 counters for each stream. Vela hashes decoded UTF-8 bytes and processes batches of numbers, strings and object members. The fast decimal converter delegates uncertain rounding cases to the exact reader. We rotated the four readers over 12 trials and divided each elapsed median by the number of passes in that process.
- The Vela and Rust compression and image programs use the same native adapters. All three languages load the originals and the same compressed data for decompression. Vela reads the originals into reusable output space before codec initialization and passes checked byte ranges directly to the codec. Blood uses its own implementation. Compressed outputs can differ in size. See the [media checks](media/results.json) for the answers, byte counts and validation.
- The WebAssembly size includes the Rust provider linked into Vela’s module. All six fixtures passed without host imports.

## JSON output

Vela used less CPU time per byte than both Blood and Rust on all ten tasks. The table shows median CPU nanoseconds per input byte over 20 runs on Linux. Lower is better. Each column shows the fastest mode that checks the full input. Every program had to match an independent answer byte for byte.

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 0.2108 | 0.3869 | 1.3516 | 0.2436 |
| Quote escapes | 0.3094 | 8.7912 | 6.2058 | 4.9638 |
| Quote Unicode | 0.1462 | 0.3599 | 1.2078 | 0.2809 |
| Quote short strings | 1.6058 | 2.4762 | 2.8790 | 1.5798 |
| Quote mixed text | 0.4565 | 1.4296 | 1.4552 | 0.8596 |
| Quote one long string | 0.0772 | 0.1145 | 1.1666 | 0.0470 |
| Filter records | 1.5024 | 2.3026 | 3.6177 | 1.8869 |
| Minify records | 1.3962 | 2.1038 | 3.8774 | 1.2121 |
| Minify irregular JSON | 1.9429 | 3.1847 | 5.3152 | 1.7100 |
| Minify CITM | 0.5185 | 0.9422 | 1.8454 | 0.5002 |

To estimate CPU cost per round, we subtract the time for one round from a longer run of the same program and divide by the number of extra rounds. Every worker on a given file processes the same number of extra rounds, targeting 128 MiB. We kept all 1100 differences, including 53 at or below zero. Startup, file reads and printing can still obscure small gaps. The Vela filter copies field spellings. Other programs may decode and re-encode fields. These comparisons are separate from the strict CPU score and the 21 public rows. The [raw samples](streams/expanded.json) include every variant. Follow the [build instructions](../../../homepage/json/README.md) and add `--mib 128` to reproduce this Linux run.

### Longer batches

We repeated the long string and every task where any worker had at least five nonpositive differences in 20 turns. The same binaries ran on the same files for 20 more turns, this time targeting 1,024 MiB per sample. Vela again recorded a lower median than Blood and Rust on all four tasks. Of the 420 new differences, 6 were at or below zero. Both tables use CPU nanoseconds per input byte. View [all repeat samples](streams/expanded-longer.json).

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 0.1224 | 0.3246 | 1.1395 | 0.2418 |
| Quote Unicode | 0.1315 | 0.3330 | 1.1745 | 0.2785 |
| Quote one long string | 0.0700 | 0.0792 | 1.1433 | 0.0584 |
| Minify irregular JSON | 1.8780 | 3.2277 | 5.1255 | 1.7563 |

## More JSON streams

The [numeric files](streams/numbers-wall.json) and [extended documents](streams/extended-wall.json) use the same four binaries as the three public streams. Each supported reader had to match all 13 counters. These values are median elapsed milliseconds per pass over 12 trials. All readers loaded the entire 119 MB document. Vela used `fs.readAt` and validated the complete UTF-8 input before parsing. The 16 MiB prefix is a separate workload. The [stream guide](../../../homepage/streams/README.md) explains how to reproduce these Linux runs with `--numbers` and `--extended`.

| File | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| `doubles.json` | 6.4792 | 5.6909 | 10.0214 | 7.0055 |
| `exponents.json` | 3.1593 | 4.3552 | 10.4690 | 4.8760 |
| `science.json` | 4.5174 | 3.6417 | 7.3826 | 5.6264 |
| `integers.json` | 2.6731 | 3.7428 | 6.3317 | 7.2457 |
| `twitter.json` | 0.9935 | 0.9018 | 1.8470 | 1.2707 |
| `twitterescaped.json` | 0.8939 | 1.1542 | 2.1858 | 1.4127 |
| `github_events.json` | 0.1348 | 0.0923 | 0.1941 | 0.1277 |
| `update-center.json` | 1.2822 | 0.9522 | 2.1602 | 1.4620 |
| `apache_builds.json` | 0.3029 | 0.1903 | 0.3540 | 0.2357 |
| `random.json` | 1.4702 | 1.1179 | 2.0758 | 1.1393 |
| `instruments.json` | 0.3414 | 0.2786 | 0.5251 | 0.3126 |
| `numbers.json` | 0.2000 | 0.2159 | 0.4513 | 0.2951 |
| `mesh.json` | 1.6281 | 1.4562 | 2.3979 | 1.9074 |
| `mesh.pretty.json` | 2.5050 | 2.5262 | 4.6462 | 2.4978 |
| `marine_ik.json` | 6.8025 | 5.3234 | 8.2166 | 7.8257 |
| `semanticscholar-corpus.json` | 18.2443 | 19.0819 | 29.3629 | 26.3599 |
| `mixed-16m.json` | 33.8880 | 31.2827 | 59.3926 | 44.6113 |
| `mixed.json` | 323.5996 | 367.3138 | 549.7141 | 569.8164 |


## Full stream repeat

Vela beat Rust on all 21 files in both runs. It beat Blood on nine files in the first run and eight in the second. Six files held that lead twice. On the 119 MB file, Vela led Blood by 43.7 ms in the first run. Blood led Vela by 29.9 ms in the second.

- Lower than both twice — Canada, Exponents, Integers, Twitter escaped, Numbers, Mesh formatted.
- Led both rivals in one run — GSoC 2018, CITM catalog, Semantic Scholar, Mixed · 16 MiB, Mixed · 119 MB.
- Never led both — Doubles, Science, Twitter, GitHub events, Update center, Apache builds, Random, Instruments, Mesh, Marine IK.

All four programs used the same binaries, commands, inputs, number of passes and expected answers as before. We repeated the complete rotation of 12 trials for each file. These are elapsed medians in milliseconds per pass. The [three main files](streams/primary-second.json), [numeric files](streams/numbers-second.json) and [extended files](streams/extended-second.json) include all the repeat samples. File loading and startup are included. Vela checks the text encoding once per process. The other readers check each pass. See the [Apple Silicon controls](../../../homepage/streams/README.md#controls) for the differences between readers.

| File | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| GSoC 2018 | 7.1239 | 6.7161 | 9.7193 | 8.1065 |
| Canada | 2.8338 | 3.1721 | 8.7723 | 4.8672 |
| CITM catalog | 1.3399 | 1.3919 | 2.7589 | 1.7727 |
| Doubles | 6.4877 | 5.0317 | 8.5378 | 6.6606 |
| Exponents | 3.1512 | 3.9957 | 10.2717 | 4.6772 |
| Science | 4.1395 | 4.0069 | 7.8406 | 6.0575 |
| Integers | 3.5530 | 6.0201 | 9.1785 | 9.3357 |
| Twitter | 1.1315 | 1.0579 | 2.2763 | 1.2434 |
| Twitter escaped | 0.9246 | 1.2778 | 2.0700 | 1.3822 |
| GitHub events | 0.1272 | 0.0938 | 0.1678 | 0.1178 |
| Update center | 1.0056 | 0.8780 | 1.6730 | 1.1232 |
| Apache builds | 0.2624 | 0.1754 | 0.3580 | 0.2342 |
| Random | 1.3784 | 1.0801 | 2.1273 | 1.1896 |
| Instruments | 0.3320 | 0.2248 | 0.4773 | 0.2958 |
| Numbers | 0.1789 | 0.2312 | 0.3605 | 0.2927 |
| Mesh | 1.6135 | 1.4055 | 2.0000 | 1.6371 |
| Mesh formatted | 2.6679 | 3.1381 | 4.2796 | 2.4611 |
| Marine IK | 6.7509 | 6.3026 | 9.7562 | 7.8036 |
| Semantic Scholar | 18.0597 | 17.7850 | 29.3096 | 29.7900 |
| Mixed · 16 MiB | 33.7179 | 35.6416 | 60.7370 | 45.7377 |
| Mixed · 119 MB | 350.7086 | 320.8263 | 497.7432 | 593.2442 |

## Replay

Run the following commands at the repository root. See the [suite guide](../../../homepage/README.md) for the inputs, dependencies and fresh runs.

```sh
d=bench/results/v0.9-linux-decimals/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
