# Public workloads on Linux x86-64

We measured [Vela `9a503249`](https://github.com/xcrap/vela/commit/9a5032496389c36d2e83164dafec367dd0b77fbc) on a shared AMD EPYC 9V74. All tables on this page show descriptive medians. See the [repeated CPU tests and checked parsing](../README.md) for verdicts.

## Search, streams, compression, decimals, images and size

Lower values indicate less elapsed time or a smaller compressed WebAssembly module. The two JSON filter rows reuse the same language samples, as do the column sums. The last column changes the comparison tool in each pair. The compression and image programs share native adapters in Vela and Rust. Blood uses its own implementation. The [codec replay](media/replay.csv) includes output sizes. The Vela WebAssembly sizes include the linked Rust provider.

| Workload | Unit | Vela | Blood | Rust | Specialist tools |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Log pattern](search/wall.json) | ms | 49.5664 | 45.5232 | 169.5777 | ripgrep 70.6649, GNU grep 144.8657 |
| [Source code](search/wall.json) | ms | 77.0383 | 46.2238 | 153.8674 | ripgrep 68.3591 |
| [Whole folder](search/wall.json) | ms | 58.0431 | 49.9292 | 55.4224 | ripgrep 71.0480 |
| [JSON filter · jq](search/wall.json) | ms | 18.0529 | 36.7779 | 34.9826 | jq 529.8446 |
| [JSON filter · jaq](search/wall.json) | ms | 18.0529 | 36.7779 | 34.9826 | jaq 549.6418 |
| [Column sum · gawk](search/wall.json) | ms | 36.2066 | 36.1988 | 37.5814 | gawk 136.0670 |
| [Column sum · mawk](search/wall.json) | ms | 36.2066 | 36.1988 | 37.5814 | mawk 113.1099 |
| [GSoC 2018](streams/wall.json) | ms | 4.3325 | 6.0350 | 7.2554 | simdjson 6.2976 |
| [Canada](streams/wall.json) | ms | 2.2003 | 2.8592 | 7.5722 | simdjson 4.3590 |
| [CITM catalog](streams/wall.json) | ms | 1.0995 | 1.3196 | 2.5408 | simdjson 1.8377 |
| [Zlib Level 1](media/results.json) | ms | 1298.7280 | 998.4690 | 1730.5069 | libdeflate 1379.1028 |
| [Zlib Level 6](media/results.json) | ms | 3455.8812 | 2597.1492 | 3485.2437 | libdeflate 3698.2341 |
| [Zlib Level 9](media/results.json) | ms | 8877.9556 | 5188.5688 | 9469.3831 | libdeflate 10041.1000 |
| [Zlib Decompress](media/results.json) | ms | 433.8417 | 394.7259 | 544.7494 | libdeflate 509.0482 |
| [Map coordinates](media/results.json) | ms | 5.3897 | 6.1536 | 9.5687 | fast_float 11.2035 |
| [Long decimals](media/results.json) | ms | 65.0760 | 63.0418 | 217.2014 | fast_float 91.0884 |
| [JPEG](media/results.json) | ms | 36.7757 | 42.7578 | 39.2133 | libjpeg-turbo 40.0742 |
| [Lossless WebP](media/results.json) | ms | 19.9480 | 15.9253 | 23.2378 | libwebp 22.5200 |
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
| GSoC 2018 | 4.3325 / 4.1833 | 6.0350 / 5.7461 | 7.2554 / 7.3033 | 6.2976 / 6.7866 |
| Canada | 2.2003 / 2.0767 | 2.8592 / 3.1354 | 7.5722 / 7.8991 | 4.3590 / 4.6531 |
| CITM catalog | 1.0995 / 0.8743 | 1.3196 / 1.4485 | 2.5408 / 2.8688 | 1.8377 / 1.6581 |
| Doubles | 3.6906 / 4.7946 | 4.5359 / 5.7499 | 7.5333 / 10.1369 | 6.2352 / 6.6170 |
| Exponents | 3.2013 / 3.9025 | 4.0112 / 3.7785 | 9.4962 / 9.8851 | 4.3828 / 5.0135 |
| Science | 3.0120 / 4.0839 | 3.4377 / 4.6714 | 6.6271 / 7.7484 | 4.5658 / 6.6623 |
| Integers | 3.2284 / 3.6043 | 4.0021 / 4.4465 | 6.4148 / 7.3710 | 6.5954 / 6.7331 |
| Twitter | 0.5093 / 0.5284 | 0.7329 / 0.7206 | 1.6292 / 1.5709 | 0.7984 / 0.8719 |
| Twitter escaped | 0.4545 / 0.5386 | 0.8309 / 0.9152 | 1.6303 / 1.7354 | 0.8532 / 1.0226 |
| GitHub events | 0.0637 / 0.0696 | 0.0665 / 0.0734 | 0.1256 / 0.1283 | 0.0864 / 0.0882 |
| Update center | 0.7996 / 0.7397 | 0.8710 / 0.7789 | 1.6587 / 1.4764 | 1.1847 / 0.9365 |
| Apache builds | 0.1522 / 0.1561 | 0.1601 / 0.1581 | 0.2712 / 0.3277 | 0.1706 / 0.1913 |
| Random | 0.7308 / 0.8223 | 0.9009 / 1.0532 | 1.5008 / 1.8146 | 0.9554 / 1.1955 |
| Instruments | 0.1603 / 0.1674 | 0.1876 / 0.2219 | 0.4071 / 0.4293 | 0.2350 / 0.2693 |
| Numbers | 0.1619 / 0.1602 | 0.1749 / 0.1912 | 0.3473 / 0.3604 | 0.2574 / 0.2379 |
| Mesh | 1.0244 / 1.1764 | 1.1441 / 1.2160 | 1.6922 / 1.9105 | 1.3967 / 1.3083 |
| Mesh formatted | 2.4301 / 1.6150 | 2.4219 / 1.6170 | 3.4920 / 2.8766 | 2.2552 / 1.3846 |
| Marine IK | 4.2763 / 4.3249 | 4.7331 / 4.9445 | 7.8784 / 7.1793 | 6.4515 / 5.8066 |
| Semantic Scholar | 12.9876 / 12.6758 | 15.1144 / 15.2369 | 23.9962 / 22.7298 | 24.1741 / 20.5764 |
| Mixed · 16 MiB | 22.5036 / 22.1572 | 27.9526 / 27.5128 | 48.2530 / 43.3166 | 39.4255 / 36.4667 |
| Mixed · 119 MB | 214.0905 / 202.7248 | 317.6715 / 267.5797 | 415.9468 / 396.8876 | 510.7444 / 406.5506 |

## JSON output

Values are child CPU nanoseconds per input byte. The [128 MiB trials](streams/expanded.json) use the fastest fully validating mode per reader. We retained all signed differences, including 35 of 1228 nonpositive samples.

| Operation | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote ASCII | 0.1721 | 0.3068 | 1.1255 | 0.2491 |
| Quote escapes | 0.1772 | 7.7143 | 5.1855 | 4.0133 |
| Quote Unicode | 0.1566 | 0.2857 | 1.0581 | 0.2519 |
| Quote short strings | 1.0897 | 2.1208 | 2.4834 | 1.5126 |
| Quote mixed text | 0.4895 | 1.0853 | 1.2596 | 0.7792 |
| Quote one long string | 0.0113 | 0.1109 | 1.0883 | 0.0394 |
| Filter records | 1.0491 | 1.9266 | 3.0065 | 1.6965 |
| Minify records | 0.9603 | 1.9567 | 2.6562 | 0.8217 |
| Minify irregular JSON | 1.6817 | 2.6158 | 4.1163 | 1.4917 |
| Minify CITM | 0.5020 | 0.7327 | 1.4953 | 0.4372 |

The [1,024 MiB control](streams/expanded-longer.json) repeats long string quoting and every operation with at least five nonpositive differences for any mode. This run had 3 of 100 nonpositive samples.

| Operation | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: |
| Quote one long string | 0.0550 | 0.0634 | 0.9761 | 0.0409 |
