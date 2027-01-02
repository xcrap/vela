# Public workloads against Blood, Rust and specialist tools

These measurements use [Vela `5ab1322`](https://github.com/xcrap/vela/commit/5ab13227a0ea76a8d5e6760d0da74361371dfe37), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

The lead counts here compare median values only. They are descriptive and carry no 3% verdict. Among the three languages, Vela led 10 of the 21 rows, Blood led 11 and Rust led 0. Counting each set of language samples once gives 8 for Vela, 11 for Blood and 0 for Rust.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 55.5836 | 195.1938 | 44.5204 | ripgrep 89.2322, GNU grep 168.6901 |
| [Source code](search/wall.json) | ms | 101.0145 | 188.4322 | 57.9273 | ripgrep 99.9030 |
| [Whole folder](search/wall.json) | ms | 66.7692 | 67.5915 | 63.9806 | ripgrep 85.9158 |
| [JSON filter · jq](search/wall.json) | ms | 23.6068 | 34.6025 | 42.0820 | jq 587.8299 |
| [JSON filter · jaq](search/wall.json) | ms | 23.6068 | 34.6025 | 42.0820 | jaq 619.8410 |
| [Column sum · gawk](search/wall.json) | ms | 34.8952 | 44.1705 | 49.5741 | gawk 145.0496 |
| [Column sum · mawk](search/wall.json) | ms | 34.8952 | 44.1705 | 49.5741 | mawk 128.3283 |
| [GSoC 2018](streams/wall.json) | ms | 5.2700 | 7.1074 | 5.6780 | simdjson 5.9875 |
| [Canada](streams/wall.json) | ms | 2.5771 | 7.7334 | 2.6559 | simdjson 4.4905 |
| [CITM catalog](streams/wall.json) | ms | 0.7403 | 2.0270 | 0.9729 | simdjson 1.2993 |
| [Zlib Level 1](media/results.json) | ms | 1764.7970 | 1808.1123 | 1484.8847 | libdeflate 1955.5064 |
| [Zlib Level 6](media/results.json) | ms | 3681.2357 | 4662.9027 | 3287.1545 | libdeflate 4508.9904 |
| [Zlib Level 9](media/results.json) | ms | 10095.6216 | 10696.9061 | 5633.2867 | libdeflate 10801.8205 |
| [Zlib Decompress](media/results.json) | ms | 418.5106 | 560.7372 | 398.4597 | libdeflate 503.3956 |
| [Map coordinates](media/results.json) | ms | 5.2313 | 7.6476 | 6.8111 | fast_float 7.9173 |
| [Long decimals](media/results.json) | ms | 27.6817 | 245.6524 | 42.5927 | fast_float 87.8381 |
| [JPEG](media/results.json) | ms | 47.6209 | 47.8832 | 49.0862 | libjpeg-turbo 53.2246 |
| [Lossless WebP](media/results.json) | ms | 23.6873 | 28.7361 | 20.4945 | libwebp 29.6174 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

## What each comparison includes

- Search and CLI measurements include startup, file access and output. Each task ran 20 times per worker. Every output matched the expected result, allowing for traversal order where applicable.
- Each JSON reader reported all 13 counters for each stream. Vela tracks nested containers in a single traversal and counts decoded string bytes. Vela checks UTF-8 once per process. Other readers check each pass. The fast decimal converter delegates uncertain rounding cases to the exact reader. We rotated the four readers over 12 trials and divided each elapsed median by the number of passes in that process.
- The Vela and Rust compression and image programs use the same native adapters. All three languages load the originals and the same compressed data for decompression. Vela reads the originals through a reusable 512 KiB window before decompression. Its compressor requests a huge page for the match table when available. Rust uses the default allocator. Blood uses its own implementation. Compressed outputs can differ in size. See the [media checks](media/results.json) for the answers, byte counts and validation.
- The WebAssembly size includes the Rust provider linked into Vela’s module. All six fixtures passed without host imports.

## JSON output

Vela had the lowest median CPU time per byte of the three languages on all 10 tasks. These are median CPU nanoseconds per input byte on Linux. We used 20 turns per program for quoting, 24 for minification and 28 for filtering to complete every rotation. Lower is better. Each column shows the fastest mode that checks the full input. Every program had to match an independent answer byte for byte.

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 0.1311 | 0.2833 | 0.9285 | 0.1911 |
| Quote escapes | 0.3259 | 7.9952 | 4.8976 | 3.9724 |
| Quote Unicode | 0.1213 | 0.2927 | 0.9443 | 0.1879 |
| Quote short strings | 1.0878 | 2.0358 | 2.6384 | 1.4419 |
| Quote mixed text | 0.5431 | 1.4227 | 1.6331 | 0.9453 |
| Quote one long string | 0.0422 | 0.0909 | 1.2675 | 0.0119 |
| Filter records | 1.2062 | 1.8748 | 3.2844 | 1.6548 |
| Minify records | 1.1663 | 1.9373 | 3.1579 | 0.9334 |
| Minify irregular JSON | 1.8765 | 3.1705 | 4.9288 | 1.5264 |
| Minify CITM | 0.5479 | 0.7738 | 1.5817 | 0.4776 |

Each turn subtracts one round from a longer run of the same program and divides by the additional rounds. Every worker on a given file processes the same number of extra rounds, targeting 128 MiB. We kept all 1228 differences, including 36 at or below zero. Startup, file reads and printing can still obscure small gaps. The Vela filter copies field spellings. Other programs may decode and re-encode fields. These comparisons are separate from the strict CPU score and the 21 public rows. The [raw samples](streams/expanded.json) include every variant. Follow the [build instructions](../../../homepage/json/README.md) and add `--mib 128` to reproduce this Linux run.

### Longer batches

We repeated the long string and every task where any worker had at least five nonpositive differences. The same binaries ran on the same files for another complete rotation, this time targeting 1,024 MiB per sample. Vela had a lower median than both Blood and Rust on 1 of 1 repeats. Of the 100 new differences, 5 were at or below zero. Both tables use CPU nanoseconds per input byte. View [all repeat samples](streams/expanded-longer.json).

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote one long string | 0.0530 | 0.0647 | 0.9418 | 0.0350 |

## More JSON streams

The [numeric files](streams/numbers-wall.json) and [extended documents](streams/extended-wall.json) use the same four binaries as the three public streams. Each supported reader had to match all 13 counters. These values are median elapsed milliseconds per pass over 12 trials. All readers loaded the entire 119 MB document. Vela used `fs.readAt` and validated the complete UTF-8 input before parsing. The 16 MiB prefix is a separate workload. The [stream guide](../../../homepage/streams/README.md) explains how to reproduce these Linux runs with `--numbers` and `--extended`.

| File | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| `doubles.json` | 3.3855 | 3.9590 | 6.9316 | 4.7267 |
| `exponents.json` | 3.4448 | 2.9459 | 7.8922 | 4.5109 |
| `science.json` | 3.0806 | 3.7198 | 7.2982 | 5.1201 |
| `integers.json` | 2.7786 | 4.0734 | 6.7169 | 6.9550 |
| `twitter.json` | 0.6408 | 0.8640 | 1.8368 | 0.9483 |
| `twitterescaped.json` | 0.6035 | 1.0495 | 1.9019 | 1.1396 |
| `github_events.json` | 0.0689 | 0.0740 | 0.1390 | 0.0871 |
| `update-center.json` | 0.6562 | 0.8446 | 1.7092 | 1.1270 |
| `apache_builds.json` | 0.1283 | 0.1492 | 0.2759 | 0.1790 |
| `random.json` | 0.5566 | 0.9595 | 1.6291 | 0.9160 |
| `instruments.json` | 0.2136 | 0.2812 | 0.4981 | 0.2988 |
| `numbers.json` | 0.1635 | 0.1809 | 0.3642 | 0.2824 |
| `mesh.json` | 0.9953 | 1.1170 | 1.9795 | 1.2284 |
| `mesh.pretty.json` | 1.7088 | 1.8582 | 2.7985 | 1.5130 |
| `marine_ik.json` | 3.2222 | 4.0110 | 7.0352 | 5.6404 |
| `semanticscholar-corpus.json` | 13.1241 | 16.1225 | 24.0198 | 21.7222 |
| `mixed-16m.json` | 21.0673 | 27.4734 | 50.3409 | 36.8419 |
| `mixed.json` | 275.2701 | 310.5987 | 487.0521 | 536.2207 |


## Full stream repeat

Across 21 files, Vela finished ahead of Rust on 21 in the first run and 21 in the second. It beat Blood on 20 and 18, respectively. Vela led both rivals in both runs on 17 files. On the 119 MB file, Vela took 275.3 and 249.5 ms. Blood took 310.6 and 287.9 ms. Rust took 487.1 and 480.4 ms.

- Lower than both twice — GSoC 2018, CITM catalog, Doubles, Science, Integers, Twitter, Twitter escaped, GitHub events, Update center, Apache builds, Random, Numbers, Mesh formatted, Marine IK, Semantic Scholar, Mixed · 16 MiB, Mixed · 119 MB.
- Led both rivals in one run — Canada, Exponents, Instruments, Mesh.

All four programs used the same binaries, commands, inputs, number of passes and expected answers as before. We repeated the complete rotation of 12 trials for each file. These are elapsed medians in milliseconds per pass. The [three main files](streams/primary-second.json), [numeric files](streams/numbers-second.json) and [extended files](streams/extended-second.json) include all the repeat samples. File loading and startup are included. Vela checks the text encoding once per process. The other readers check each pass. See the [control runs](../../../homepage/streams/README.md#controls) for the differences between readers.

| File | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| GSoC 2018 | 4.9657 | 5.7545 | 7.4163 | 7.1697 |
| Canada | 2.5844 | 2.4605 | 6.5190 | 3.7354 |
| CITM catalog | 0.8197 | 1.1241 | 2.1167 | 1.4762 |
| Doubles | 3.4756 | 5.1727 | 8.4187 | 6.2057 |
| Exponents | 3.2817 | 3.5744 | 9.4774 | 4.7517 |
| Science | 2.8260 | 4.1915 | 6.8676 | 4.6646 |
| Integers | 3.5169 | 4.7413 | 7.7128 | 7.4442 |
| Twitter | 0.5413 | 0.6614 | 1.6611 | 0.7866 |
| Twitter escaped | 0.5614 | 1.0239 | 2.4011 | 1.1443 |
| GitHub events | 0.1109 | 0.1495 | 0.2660 | 0.1475 |
| Update center | 0.7115 | 0.9133 | 2.0342 | 1.2420 |
| Apache builds | 0.1257 | 0.1363 | 0.2548 | 0.1614 |
| Random | 0.6107 | 0.8718 | 1.4768 | 0.8197 |
| Instruments | 0.1863 | 0.1853 | 0.3938 | 0.2543 |
| Numbers | 0.1523 | 0.2152 | 0.3614 | 0.2369 |
| Mesh | 1.2549 | 1.1772 | 1.9144 | 1.4246 |
| Mesh formatted | 2.0205 | 2.4924 | 4.4880 | 2.0975 |
| Marine IK | 3.9456 | 5.3053 | 8.2085 | 7.0902 |
| Semantic Scholar | 19.6626 | 23.9040 | 32.2829 | 36.2276 |
| Mixed · 16 MiB | 30.5431 | 42.2660 | 63.5655 | 56.2919 |
| Mixed · 119 MB | 249.5183 | 287.8786 | 480.3933 | 510.7107 |

## Replay

Run the following commands at the repository root. See the [suite guide](../../../homepage/README.md) for the inputs, dependencies and fresh runs.

```sh
d=bench/results/v0.9-linux-documents/public
python3 -B -c 'from pathlib import Path; from tools.home_comparisons import render; render(Path("bench/results/v0.9-linux-documents/public"))'
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
