# Public workloads on Linux x86-64

We measured [Vela `c1bdf923`](https://github.com/xcrap/vela/commit/c1bdf92317e318713c7d40253abc1552af452863) on a shared AMD EPYC 9V74. All tables on this page show descriptive medians. See the [repeated CPU tests and checked parsing](../README.md) for verdicts.

Vela had the lowest median among the three languages on 11 of the 21 public rows. Blood led on the other 10, including all three search tasks and all three zlib compression levels. On the extended reading comparison, Vela led both rivals in both runs for 16 of 21 documents. The 119 MB mixed array changed order against Blood. On all ten JSON output tasks, Vela recorded a lower median than either language in the 128 MiB trials.

## Search, streams, compression, decimals, images and size

Lower values indicate less elapsed time or a smaller compressed WebAssembly module. The two JSON filter rows reuse the same language samples, as do the column sums. The last column changes the comparison tool in each pair. The compression and image programs share native adapters in Vela and Rust. Blood uses its own implementation. The [codec replay](media/replay.csv) includes output sizes. The Vela WebAssembly sizes include the linked Rust provider.

| Workload | Unit | Vela | Blood | Rust | Specialist tools |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Log pattern](search/wall.json) | ms | 64.9466 | 45.2261 | 193.9397 | ripgrep 93.5071, GNU grep 160.1722 |
| [Source code](search/wall.json) | ms | 128.6514 | 67.0817 | 199.6910 | ripgrep 110.7077 |
| [Whole folder](search/wall.json) | ms | 111.0334 | 80.9573 | 91.7441 | ripgrep 132.8272 |
| [JSON filter · jq](search/wall.json) | ms | 28.3203 | 46.1709 | 41.9785 | jq 568.9633 |
| [JSON filter · jaq](search/wall.json) | ms | 28.3203 | 46.1709 | 41.9785 | jaq 618.9031 |
| [Column sum · gawk](search/wall.json) | ms | 41.6036 | 46.1645 | 46.6509 | gawk 158.6252 |
| [Column sum · mawk](search/wall.json) | ms | 41.6036 | 46.1645 | 46.6509 | mawk 135.7567 |
| [GSoC 2018](streams/wall.json) | ms | 4.9637 | 6.4488 | 8.6305 | simdjson 7.1360 |
| [Canada](streams/wall.json) | ms | 2.5655 | 3.0149 | 9.4739 | simdjson 4.9097 |
| [CITM catalog](streams/wall.json) | ms | 0.8385 | 1.3300 | 2.7552 | simdjson 1.8601 |
| [Zlib Level 1](media/results.json) | ms | 2238.1819 | 1286.2970 | 2017.4595 | libdeflate 1854.7748 |
| [Zlib Level 6](media/results.json) | ms | 3990.2292 | 2879.8557 | 4416.8548 | libdeflate 4272.1386 |
| [Zlib Level 9](media/results.json) | ms | 10371.0819 | 5881.6933 | 10153.6486 | libdeflate 10783.3294 |
| [Zlib Decompress](media/results.json) | ms | 468.7636 | 476.2297 | 665.7850 | libdeflate 600.4591 |
| [Map coordinates](media/results.json) | ms | 4.4394 | 5.1377 | 6.9816 | fast_float 7.2040 |
| [Long decimals](media/results.json) | ms | 31.0200 | 51.3801 | 240.5964 | fast_float 77.6834 |
| [JPEG](media/results.json) | ms | 43.8062 | 49.6710 | 52.9544 | libjpeg-turbo 43.4241 |
| [Lossless WebP](media/results.json) | ms | 30.9850 | 19.5721 | 30.5379 | libwebp 27.0438 |
| [Wasm Speed](size/sizes.json) | bytes | 93,523 | 81,571 | 95,587 | — |
| [Wasm Size](size/sizes.json) | bytes | 73,230 | 59,201 | 74,677 | — |
| [Wasm Size + wasm-opt](size/sizes.json) | bytes | 72,170 | 51,052 | 71,472 | — |

## Stream passes

Each reader reports the thirteen parsing totals. In this public workload, Vela checks UTF-8 once per process. Other readers check on each pass. The [primary report](../README.md) adds validation on every Vela pass. Each cell below contains two independent medians in milliseconds per pass, with 12 rotations per run.

| Set | First | Second |
| --- | --- | --- |
| Main | [raw](streams/wall.json) | [raw](streams/primary-second.json) |
| Numbers | [raw](streams/numbers-wall.json) | [raw](streams/numbers-second.json) |
| Extended | [raw](streams/extended-wall.json) | [raw](streams/extended-second.json) |

| Document | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| GSoC 2018 | 4.9637 / 4.7724 | 6.4488 / 6.0242 | 8.6305 / 7.8846 | 7.1360 / 6.8960 |
| Canada | 2.5655 / 2.4858 | 3.0149 / 3.2862 | 9.4739 / 8.7470 | 4.9097 / 5.0382 |
| CITM catalog | 0.8385 / 0.7036 | 1.3300 / 1.0631 | 2.7552 / 2.3297 | 1.8601 / 1.5363 |
| Doubles | 4.4683 / 4.3784 | 5.0854 / 5.9749 | 8.1774 / 8.2731 | 6.9724 / 6.9357 |
| Exponents | 3.1748 / 3.1439 | 3.6115 / 4.0904 | 9.0959 / 9.4098 | 4.4914 / 5.8230 |
| Science | 4.8817 / 2.9005 | 4.8026 / 3.2811 | 8.2357 / 6.8866 | 5.9209 / 4.7083 |
| Integers | 3.8190 / 3.6790 | 4.9548 / 4.2465 | 7.0356 / 7.0882 | 7.0911 / 7.2673 |
| Twitter | 0.5753 / 0.5515 | 0.7283 / 0.8100 | 1.6506 / 1.7315 | 0.8893 / 0.9891 |
| Twitter escaped | 0.3899 / 0.5766 | 0.8562 / 1.2484 | 1.4964 / 1.8473 | 0.8424 / 1.2792 |
| GitHub events | 0.0730 / 0.0826 | 0.0779 / 0.0915 | 0.1360 / 0.1519 | 0.0872 / 0.0985 |
| Update center | 0.7165 / 0.8190 | 0.7700 / 0.8294 | 1.6703 / 1.6361 | 1.0749 / 1.0628 |
| Apache builds | 0.1732 / 0.1439 | 0.1700 / 0.1598 | 0.3050 / 0.2898 | 0.1928 / 0.1766 |
| Random | 0.8311 / 0.7810 | 0.9973 / 0.9126 | 1.7209 / 1.5583 | 1.1035 / 0.9254 |
| Instruments | 0.2037 / 0.1731 | 0.2296 / 0.1906 | 0.4251 / 0.3716 | 0.2579 / 0.2448 |
| Numbers | 0.1743 / 0.1693 | 0.1979 / 0.1836 | 0.3582 / 0.3076 | 0.2553 / 0.2747 |
| Mesh | 1.3590 / 1.3259 | 1.2961 / 1.3306 | 2.0095 / 1.9168 | 1.4895 / 1.5327 |
| Mesh formatted | 1.8001 / 2.4769 | 1.9368 / 2.8729 | 3.0786 / 3.4154 | 1.6411 / 2.1226 |
| Marine IK | 4.9467 / 4.8602 | 4.7751 / 4.7640 | 8.6572 / 8.1131 | 6.9952 / 7.3031 |
| Semantic Scholar | 14.6783 / 12.5958 | 16.8214 / 14.4527 | 24.8704 / 22.8547 | 23.6498 / 21.5904 |
| Mixed · 16 MiB | 25.3491 / 25.0461 | 30.5586 / 29.6420 | 51.9985 / 45.5545 | 41.0886 / 42.7070 |
| Mixed · 119 MB | 262.6214 / 333.7564 | 380.1070 / 275.9469 | 439.7452 / 431.8349 | 551.6043 / 422.2704 |

## JSON output

Values are child CPU nanoseconds per input byte. The [128 MiB trials](streams/expanded.json) use the fastest fully validating mode per reader. We retained all signed differences, including 31 of 1228 nonpositive samples.

| Operation | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 0.1174 | 0.3220 | 1.1289 | 0.2547 |
| Quote escapes | 0.4000 | 8.2918 | 5.0488 | 4.2895 |
| Quote Unicode | 0.1543 | 0.2986 | 1.0993 | 0.2359 |
| Quote short strings | 1.4045 | 2.2441 | 2.7773 | 1.6708 |
| Quote mixed text | 0.4658 | 1.2551 | 1.3523 | 0.8284 |
| Quote one long string | 0.0262 | 0.0677 | 0.9105 | 0.0411 |
| Filter records | 1.1321 | 1.8938 | 2.9980 | 1.6306 |
| Minify records | 1.1702 | 1.9540 | 2.9266 | 0.9638 |
| Minify irregular JSON | 1.6509 | 2.9525 | 4.4525 | 1.6784 |
| Minify CITM | 0.4940 | 0.8235 | 1.6351 | 0.5322 |

The [1,024 MiB control](streams/expanded-longer.json) repeats long string quoting and every operation with at least five nonpositive differences for any mode. This run had 2 of 100 nonpositive samples.

| Operation | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote one long string | 0.0532 | 0.0752 | 1.1474 | 0.0527 |
