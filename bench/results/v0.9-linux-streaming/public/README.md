# Public workloads against Blood, Rust and specialist tools

These [seven charts](https://xcrap.github.io/vela/benchmarks/) use [Vela `4fa9f73`](https://github.com/xcrap/vela/commit/4fa9f73a6f66c06fc8530657b6c0761adaa82992), Blood 0.0.24 and Rust 1.101.0 on one shared AMD EPYC 9V74 running Linux x86-64. The [native suites](../README.md) report strict CPU results separately.

Among the three languages, Vela led 6 of the 21 rows, Blood led 12 and Rust led 3. Counting each set of language samples once gives 5 for Vela, 12 for Blood and 2 for Rust.

The table reports median elapsed milliseconds per pass except for the three gzip sizes in bytes. Lower is better. The two JSON filter rows share timings for Vela, Blood and Rust, as do the two column sums. The specialist program differs in each row.

| Workload | Unit | Vela | Rust | Blood | Other tools |
| --- | --- | ---: | ---: | ---: | --- |
| [Log pattern](search/wall.json) | ms | 71.7862 | 262.8841 | 52.4899 | ripgrep 95.5186, GNU grep 225.5190 |
| [Source code](search/wall.json) | ms | 133.8220 | 214.8439 | 74.3500 | ripgrep 121.2154 |
| [Whole folder](search/wall.json) | ms | 110.0486 | 91.8134 | 65.2128 | ripgrep 103.4646 |
| [JSON filter · jq](search/wall.json) | ms | 42.1729 | 42.4820 | 48.1094 | jq 715.1372 |
| [JSON filter · jaq](search/wall.json) | ms | 42.1729 | 42.4820 | 48.1094 | jaq 698.3416 |
| [Column sum · gawk](search/wall.json) | ms | 56.2360 | 51.7147 | 54.8381 | gawk 159.1489 |
| [Column sum · mawk](search/wall.json) | ms | 56.2360 | 51.7147 | 54.8381 | mawk 131.0468 |
| [GSoC 2018](streams/wall.json) | ms | 7.3785 | 8.4307 | 6.2458 | simdjson 8.0479 |
| [Canada](streams/wall.json) | ms | 3.0665 | 8.5934 | 3.4086 | simdjson 6.1176 |
| [CITM catalog](streams/wall.json) | ms | 1.3403 | 2.2257 | 1.4142 | simdjson 1.6331 |
| [Zlib Level 1](media/results.json) | ms | 1860.3364 | 2512.1655 | 1706.7350 | libdeflate 2214.1613 |
| [Zlib Level 6](media/results.json) | ms | 4103.1151 | 4907.6092 | 3539.8108 | libdeflate 4940.2868 |
| [Zlib Level 9](media/results.json) | ms | 11460.3871 | 12435.3504 | 7143.0675 | libdeflate 12871.7895 |
| [Zlib Decompress](media/results.json) | ms | 544.2281 | 732.9525 | 666.6462 | libdeflate 710.0473 |
| [Map coordinates](media/results.json) | ms | 9.5606 | 14.3450 | 9.6979 | fast_float 12.1117 |
| [Long decimals](media/results.json) | ms | 114.9601 | 235.5005 | 82.4641 | fast_float 99.9550 |
| [JPEG](media/results.json) | ms | 55.5666 | 51.6614 | 60.7236 | libjpeg-turbo 54.6100 |
| [Lossless WebP](media/results.json) | ms | 26.6115 | 27.2862 | 20.7974 | libwebp 26.4998 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 95,587 | 81,571 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 74,677 | 59,201 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 71,472 | 51,052 | — |

## What each comparison includes

- Search and CLI measurements include startup, file access and output. Each task ran 20 times per worker. Every output matched the expected result, allowing for traversal order where applicable.
- Each JSON reader reported all 13 counters for each stream. Vela hashes decoded UTF-8 bytes and processes batches of numbers and flat objects. The fast decimal converter delegates uncertain rounding cases to the exact reader. We rotated the four readers over 12 trials and divided each elapsed median by the number of passes in that process.
- The Vela and Rust compression and image programs use the same native adapters. All three languages load the originals and the same compressed data for decompression. Vela reads the originals into reusable output space before codec initialization and passes checked byte ranges directly to the codec. Blood uses its own implementation. Compressed outputs can differ in size. See the [media checks](media/results.json) for the answers, byte counts and validation.
- The WebAssembly size includes the Rust provider linked into Vela’s module. All six fixtures passed without host imports.

## JSON output

### Expanded run on [`9dbe952`](https://github.com/xcrap/vela/commit/9dbe952d690e48d68b9a1a126608ffc6e1eb0c7b)

The expanded run adds a document with irregular nesting, field names and values. All ten tasks ran on the merged build for 20 turns each. The nine shared tasks used identical inputs, expected output and rival binaries across builds. Vela used less CPU time per byte than both Blood and Rust on all ten tasks. On the new document, Vela took 2.07 ns per byte, Blood 2.97 and Rust 4.96. The fastest fully validating implementation on that document was simdjson at 1.54 ns per byte.

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 0.1894 | 0.3375 | 1.0907 | 0.2373 |
| Quote escapes | 0.4116 | 9.2875 | 5.7470 | 4.6126 |
| Quote Unicode | 0.2062 | 0.2787 | 1.2364 | 0.2383 |
| Quote short strings | 1.9903 | 2.4306 | 2.8073 | 1.6775 |
| Quote mixed text | 0.6856 | 1.4962 | 1.8094 | 0.9378 |
| Quote one long string | 0.0479 | 0.1188 | 1.3696 | 0.0124 |
| Filter records | 1.3845 | 2.1868 | 3.5139 | 1.7401 |
| Minify records | 1.1793 | 2.3308 | 3.3289 | 1.1108 |
| Minify irregular JSON | 2.0734 | 2.9689 | 4.9601 | 1.5393 |
| Minify CITM | 0.5735 | 0.8575 | 1.5866 | 0.5378 |

Lower is better. Each column gives the lowest median CPU nanoseconds per input byte among fully validating modes. We kept all 1,100 sample differences, including 42 at or below zero. Each turn targets 128 MiB of extra work after subtracting one round. Startup and output costs can obscure small differences. [All samples](streams/expanded.json) include the partial modes.

### Expanded run with longer batches

The lead on one long string changed from Blood in the original run to Vela in the expanded run. We repeated this task and the two other tasks where a worker had at least five nonpositive differences in 20 turns. The same programs and files ran for 20 more turns, targeting 1,024 MiB per sample. Vela used less CPU time per byte than both Blood and Rust on all three repeats. We kept all 300 differences, including 2 at or below zero. [Repeat samples](streams/expanded-longer.json) use the same units as the first table.

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote escapes | 0.3270 | 9.0558 | 5.8006 | 4.6322 |
| Quote Unicode | 0.1301 | 0.3600 | 1.1497 | 0.2708 |
| Quote one long string | 0.0529 | 0.0742 | 1.1085 | 0.0594 |

### Original run on `4fa9f73`

Vela used less CPU time per byte than Blood on 8 of nine tasks, Rust on 9 and both on 8. These are median CPU nanoseconds per input byte over 20 turns on Linux. Lower is better. Each column shows the fastest mode that checks the full input. Every program had to match an independent answer byte for byte.

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 0.1290 | 0.3788 | 1.1444 | 0.2712 |
| Quote escapes | 0.3241 | 9.5654 | 5.9725 | 4.6571 |
| Quote Unicode | 0.2140 | 0.3187 | 1.3577 | 0.2261 |
| Quote short strings | 1.7692 | 2.5892 | 3.2056 | 1.7743 |
| Quote mixed text | 0.5791 | 1.5662 | 1.6900 | 0.9880 |
| Quote one long string | 0.1207 | 0.0956 | 1.1841 | 0.0551 |
| Filter records | 1.4395 | 2.1240 | 3.3722 | 1.9254 |
| Minify records | 1.1434 | 2.2743 | 3.5652 | 1.0322 |
| Minify CITM | 0.6324 | 0.8898 | 1.8018 | 0.5285 |

Each turn subtracts one round from a longer run of the same program and divides by the additional rounds. Every worker on a given file processes the same number of extra rounds, targeting 128 MiB. We kept all 980 differences, including 35 at or below zero. Startup, file reads and printing can still obscure small gaps. The Vela filter copies field spellings. Other programs may decode and re-encode fields. These comparisons are separate from the strict CPU score and the 21 public rows. The [raw samples](streams/transform-cpu.json) include every variant. Follow the [build instructions](../../../homepage/json/README.md) and add `--mib 128` to reproduce this Linux run.

### Longer batches

We repeated every task where any worker had at least five nonpositive differences in 20 turns. The same binaries ran on the same files for 20 more turns, this time targeting 1,024 MiB per sample. Vela had a lower median than both Blood and Rust on 3 of 3 repeats. Of the 300 new differences, 0 were at or below zero. Both tables use CPU nanoseconds per input byte. View [all repeat samples](streams/longer.json).

| Task | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 0.1445 | 0.3458 | 1.1944 | 0.2436 |
| Quote escapes | 0.2964 | 8.8527 | 5.9304 | 5.0169 |
| Quote Unicode | 0.1418 | 0.3590 | 1.1851 | 0.2773 |

## More JSON streams

The [numeric files](streams/numbers-wall.json) and [extended documents](streams/extended-wall.json) use the same four binaries as the three public streams. Each supported reader had to match all 13 counters. These values are median elapsed milliseconds per pass over 12 trials. All readers loaded the entire 119 MB document. Vela used `fs.readAt` and validated the complete UTF-8 input before parsing. The 16 MiB prefix is a separate workload. The [stream guide](../../../homepage/streams/README.md) explains how to reproduce these Linux runs with `--numbers` and `--extended`.

| File | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| `doubles.json` | 6.7786 | 6.7594 | 10.9103 | 7.1527 |
| `exponents.json` | 4.2154 | 4.8979 | 12.4533 | 6.9443 |
| `science.json` | 11.5537 | 7.4875 | 10.6201 | 7.8230 |
| `integers.json` | 5.2432 | 8.5012 | 13.6722 | 11.6310 |
| `twitter.json` | 1.8473 | 0.9559 | 2.1302 | 1.3014 |
| `twitterescaped.json` | 1.5923 | 1.1150 | 2.0882 | 1.0976 |
| `github_events.json` | 0.1640 | 0.1102 | 0.1765 | 0.1171 |
| `update-center.json` | 2.1215 | 1.2189 | 2.3541 | 1.3826 |
| `apache_builds.json` | 0.3834 | 0.2084 | 0.3306 | 0.2299 |
| `random.json` | 2.0720 | 1.1034 | 1.7426 | 1.0669 |
| `instruments.json` | 0.5689 | 0.2910 | 0.5022 | 0.3188 |
| `numbers.json` | 0.1924 | 0.2061 | 0.4345 | 0.2623 |
| `mesh.json` | 1.4035 | 1.2657 | 1.9452 | 1.5519 |
| `mesh.pretty.json` | 1.5976 | 2.1581 | 3.6075 | 1.9320 |
| `marine_ik.json` | 7.9665 | 4.9163 | 7.8306 | 6.7594 |
| `semanticscholar-corpus.json` | 31.3374 | 20.8957 | 33.8720 | 28.9095 |
| `mixed-16m.json` | 53.9556 | 42.1206 | 60.0930 | 51.7892 |
| `mixed.json` | 976.7618 | 478.4336 | 681.6567 | 713.2317 |


## Full stream repeat

Across all 21 JSON files, Vela finished ahead of both Blood and Rust on 6 in the first run and 6 in the repeat. It led both rivals on the same 5 files twice and trailed both on 5 files twice. Vela recorded a lower median than Blood on 6 files in the first run and 6 in the repeat. Against Rust, those counts were 15 and 13.

- Lower than both twice — Canada, Exponents, Integers, Numbers, Mesh formatted.
- Higher than both twice — Science, Apache builds, Random, Instruments, Mixed · 119 MB.

All four programs used the same binaries, commands, inputs, number of passes and expected answers as before. We repeated the complete rotation of 12 trials for each file. These are elapsed medians in milliseconds per pass. The [three main files](streams/primary-second.json), [numeric files](streams/numbers-second.json) and [extended files](streams/extended-second.json) include all the repeat samples. File loading and startup are included. Vela checks the text encoding once per process. The other readers check each pass. See the [control runs](../../../homepage/streams/README.md#controls) for the differences between readers.

| File | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| GSoC 2018 | 8.5954 | 6.8514 | 9.0964 | 8.6367 |
| Canada | 2.9824 | 3.5362 | 9.8335 | 5.3372 |
| CITM catalog | 1.9624 | 1.7704 | 3.1260 | 2.0034 |
| Doubles | 6.7187 | 5.8442 | 10.8667 | 7.3863 |
| Exponents | 2.9188 | 4.7308 | 12.0975 | 6.7446 |
| Science | 11.1277 | 4.9987 | 9.1086 | 6.5520 |
| Integers | 4.1870 | 6.0898 | 8.4933 | 9.0070 |
| Twitter | 1.6601 | 1.0851 | 1.9156 | 1.5670 |
| Twitter escaped | 2.1218 | 1.4063 | 2.3072 | 1.4095 |
| GitHub events | 0.1871 | 0.1002 | 0.1933 | 0.1408 |
| Update center | 2.0412 | 0.9864 | 2.0152 | 1.3826 |
| Apache builds | 0.3463 | 0.1906 | 0.3395 | 0.2028 |
| Random | 2.0134 | 1.1848 | 1.7293 | 1.0561 |
| Instruments | 0.5667 | 0.2228 | 0.5008 | 0.3273 |
| Numbers | 0.1542 | 0.2017 | 0.3369 | 0.2447 |
| Mesh | 1.3209 | 1.5128 | 2.1746 | 1.4900 |
| Mesh formatted | 1.9201 | 2.4882 | 4.1067 | 1.9364 |
| Marine IK | 8.4376 | 6.0086 | 9.0156 | 7.4179 |
| Semantic Scholar | 27.4673 | 19.5582 | 27.4486 | 25.0511 |
| Mixed · 16 MiB | 45.2267 | 32.2580 | 44.4658 | 48.0801 |
| Mixed · 119 MB | 602.2915 | 361.6650 | 508.1394 | 535.5398 |

## Replay

Run the following commands at the repository root. See the [suite guide](../../../homepage/README.md) for the inputs, dependencies and fresh runs.

```sh
d=bench/results/v0.9-linux-streaming/public
python3 -B tools/home_comparisons.py --check
python3 -B bench/homepage/test_dashboard.py
python3 -B bench/homepage/media/run.py replay --json "$d/media/results.json"
```
