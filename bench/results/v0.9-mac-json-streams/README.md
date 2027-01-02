# JSON streams on Apple Silicon

**[Later runs](../v0.9-mac-json-short/README.md) measured a newer Vela against the same rivals.** This page keeps the results of the first official runs.

Vela, Blood, Rust's serde_json and simdjson each read one document, validate it, visit every value and print 13 counters. Python computes the same answer independently, and every timed process had to print it. We made two separate runs of 24 turns, a number fixed beforehand, on an Apple M4 Pro (10 performance and 4 efficiency cores) with macOS 27.2.1, with blood 0.0.24 (store vintage #e480e909), rustc 1.98.1 and simdjson v5.4.1, at Vela revision `be71a81`.

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

On the three files of the public benchmark:

- **GSoC:** Vela wins against all three. It uses 77% less CPU time than Blood, the fastest rival. Most of this lead comes from the way Vela computes the sum of the hashes. With the same hash code and a UTF-8 check on every pass, it uses 26% less than simdjson, then the closest rival.
- **Canada:** Vela wins against all three. It uses 60% less CPU time than Blood, the fastest rival.
- **CITM:** Vela wins against all three. It uses 41% less CPU time than simdjson, the fastest rival.

On four files of numbers that we added:

- **Doubles:** Vela wins against all three. It uses 65% less CPU time than Blood, the fastest rival.
- **Exponents:** Vela wins against all three. It uses 32 to 33% less CPU time than Blood, the fastest rival.
- **Science:** Vela wins against all three. It uses 30% less CPU time than simdjson, the fastest rival.
- **Integers:** Vela wins against all three. It uses 58% less CPU time than Blood, the fastest rival.

On nine small documents, from 2 to about 3,200 bytes. Vela checks UTF-8 on every pass here, and its public program once per process:

- **Blood:** Vela loses 8 and wins 1 of 9 documents. It wins at 3,193 bytes. Its weakest result is 14.8× / 14.7× the CPU time. The public program loses 8 and wins 1 of 9 documents. It wins at 3,193 bytes. Its weakest result is 11.3× / 11.2× the CPU time.
- **Rust:** Vela loses 7, has no clear lead in 1 and wins 1 of 9 documents. It wins at 3,193 bytes. Its weakest result is 28.2× / 28.3× the CPU time. The public program loses 7 and wins 2 of 9 documents. It wins at 602 and 3,193 bytes. Its weakest result is 18.2× / 18.2× the CPU time.
- **simdjson:** Vela loses 8 and wins 1 of 9 documents. It wins at 3,193 bytes. Its weakest result is 10.2× / 10.2× the CPU time. The public program loses 8 and wins 1 of 9 documents. It wins at 3,193 bytes. Its weakest result is 7.76× / 7.73× the CPU time.

## Public workload

The programs are the public drivers. simdjson reuses its On Demand parser, Rust uses `float_roundtrip` and Blood uses its Pull reader. Each rival uses the fastest build settings we found for it. Times are medians of user and system CPU time for a whole process, for run one and run two. A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs.

| Document, CPU ms | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GSoC | 14.2 / 14.3 | 61.7 / 61.9 | 71.7 / 71.8 | 65.1 / 65.3 | win, 77% less | win, 80% less | win, 78% less |
| Canada | 11.8 / 11.8 | 29.2 / 29.5 | 68.6 / 69.7 | 32.9 / 33.0 | win, 60% less | win, 83% less | win, 64% less |
| CITM | 9.6 / 9.6 | 23.7 / 23.7 | 30.6 / 30.7 | 16.3 / 16.3 | win, 59 to 60% less | win, 69% less | win, 41% less |

## Number files

We chose these files because Vela's fast path for numbers did not cover them. They stay on this page whatever the result. A fixed seed generates about 2 MB for each: doubles as Python and JavaScript print them, doubles with exponents from -300 to 300, scientific records in several formats, and integers of 1 to 19 digits. Each process reads its file 10 times.

| Document, CPU ms | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Doubles | 7.2 / 7.3 | 21.0 / 21.1 | 32.2 / 32.3 | 26.0 / 26.1 | win, 65% less | win, 77 to 78% less | win, 72% less |
| Exponents | 11.1 / 11.1 | 16.4 / 16.5 | 35.8 / 35.8 | 18.7 / 18.8 | win, 32 to 33% less | win, 69% less | win, 41% less |
| Science | 13.3 / 13.3 | 21.5 / 21.6 | 27.8 / 27.9 | 19.0 / 19.0 | win, 38% less | win, 52% less | win, 30% less |
| Integers | 8.3 / 8.3 | 19.6 / 19.6 | 27.9 / 28.1 | 36.6 / 36.6 | win, 58% less | win, 70% less | win, 77% less |

These are the same four programs, builds and rules as above, judged as a group of their own. Vela checks UTF-8 once per process here too.

## Small documents

Small messages are common, and a large file hides what it costs to start on a new document. Each process parses one document 4,647 to 4,000,000 times, chosen for each program so that it runs for about 20 ms. We subtract a process with a single pass and divide by the passes, which removes startup, reading the file and printing.

The measured loop is the same for all. Each pass starts a new parser state, validates the document and its UTF-8, decodes every key, string and number, hashes the decoded bytes and adds to 13 totals. Blood, Rust and simdjson run their public drivers. simdjson reuses its parser, Blood its text buffer and Vela its columns. Rust starts a new `Deserializer`. Vela runs [small.vel](../../homepage/streams/small.vel) here.

| Document, CPU ns | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `[]`, 2 bytes | 90 / 91 | 7 / 7 | 3 / 3 | 12 / 12 | loss, 13.4× / 13.5× | loss, 28.2× / 28.3× | loss, 7.82× / 7.86× |
| `[0.1]`, 5 bytes | 101 / 101 | 12 / 12 | 10 / 10 | 17 / 17 | loss, 8.50× / 8.54× | loss, 10.1× / 10.2× | loss, 5.86× / 5.89× |
| `[6.02214076e23]`, 15 bytes | 189 / 189 | 13 / 13 | 14 / 14 | 19 / 19 | loss, 14.8× / 14.7× | loss, 13.8× / 13.7× | loss, 10.2× / 10.2× |
| Two coordinates, 33 bytes | 167 / 167 | 27 / 27 | 38 / 39 | 30 / 30 | loss, 6.15× / 6.13× | loss, 4.41× / 4.27× | loss, 5.63× / 5.62× |
| 8 decimals, 61 bytes | 326 / 326 | 78 / 78 | 67 / 67 | 60 / 59 | loss, 4.16× / 4.15× | loss, 4.90× / 4.83× | loss, 5.47× / 5.55× |
| Chat message, 149 bytes | 588 / 589 | 162 / 162 | 250 / 249 | 140 / 139 | loss, 3.63× / 3.64× | loss, 2.35× / 2.37× | loss, 4.21× / 4.23× |
| Order, 602 bytes | 753 / 749 | 606 / 604 | 745 / 748 | 479 / 477 | loss, 1.24× / 1.24× | inconclusive, 1.01× / 1.00× | loss, 1.57× / 1.57× |
| Decimals, 793 bytes | 984 / 984 | 628 / 623 | 812 / 811 | 575 / 574 | loss, 1.57× / 1.58× | loss, 1.21× / 1.21× | loss, 1.71× / 1.71× |
| Decimals, 3193 bytes | 1945 / 1945 | 2382 / 2391 | 3222 / 3224 | 2254 / 2255 | win, 18 to 19% less | win, 40% less | win, 14% less |

The public Vela program checks UTF-8 once per process and keeps a second set of totals for each document. That hardly matters for a large file. These are the medians in cycles with that program beside the others:

| Document, cycles | Vela | Vela, public program | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: | ---: |
| `[]`, 2 bytes | 364 / 367 | 235 / 236 | 27 / 27 | 13 / 13 | 47 / 47 |
| `[0.1]`, 5 bytes | 407 / 408 | 292 / 295 | 48 / 48 | 40 / 40 | 70 / 69 |
| `[6.02214076e23]`, 15 bytes | 764 / 763 | 581 / 581 | 52 / 52 | 55 / 56 | 75 / 75 |
| Two coordinates, 33 bytes | 676 / 675 | 564 / 562 | 110 / 110 | 154 / 158 | 120 / 120 |
| 8 decimals, 61 bytes | 1318 / 1315 | 1206 / 1208 | 317 / 317 | 269 / 273 | 241 / 237 |
| Chat message, 149 bytes | 2375 / 2382 | 2242 / 2256 | 654 / 655 | 1008 / 1005 | 564 / 563 |
| Order, 602 bytes | 3043 / 3022 | 2882 / 2887 | 2445 / 2438 | 3011 / 3021 | 1934 / 1929 |
| Decimals, 793 bytes | 3973 / 3975 | 3803 / 3807 | 2537 / 2518 | 3279 / 3274 | 2321 / 2319 |
| Decimals, 3193 bytes | 7857 / 7860 | 7500 / 7513 | 9613 / 9663 | 13028 / 13028 | 9105 / 9105 |

The chat message and the order have names, escapes, integers and nested values. We wrote both before we measured them. The decimals come from a fixed seed. These rows are judged as a group of their own.

## Where the GSoC result comes from

Most of this document is long strings, and the workload hashes every decoded byte. The drivers hash one string after another, which limits all of them to about one byte every four cycles.

Vela uses `json.hashSpans` instead. The workload prints only the sum of all string hashes. `hashSpans` uses that to process many strings side by side with one 64-bit multiplication for a whole row of bytes. **It computes the same sum with less work.** That is a property of this workload and says nothing about parsing.

So we also gave the rivals faster hashes. In the 8-lane builds each rival hashes eight strings at a time in its own language. In the `hash.s` builds all their keys and strings go through the same native code that Vela uses. The parse-only builds skip the hash and still validate, convert and decode everything. The rows marked "every pass" repeat Vela's UTF-8 check, as explained below.

| GSoC, CPU ms | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Public workload | 14.2 / 14.3 | 61.7 / 61.9 | 71.7 / 71.8 | 65.1 / 65.3 | win, 77% less | win, 80% less | win, 78% less |
| 8 lanes | 14.1 / 14.1 | 26.1 / 26.1 | 33.1 / 33.1 | 25.0 / 25.0 | win, 46% less | win, 57% less | win, 43% less |
| `hash.s`, UTF-8 every pass | 14.8 / 14.7 | 21.7 / 21.7 | 29.0 / 29.0 | 19.9 / 19.9 | win, 32% less | win, 49% less | win, 26% less |
| Parse only, UTF-8 every pass | 9.8 / 9.8 | 13.7 / 13.6 | 19.5 / 19.5 | 13.8 / 13.9 | win, 28 to 29% less | win, 50% less | win, 29 to 30% less |

**Vela also parses this document faster.** With its UTF-8 check on every pass, it wins against every rival that uses the same hash and against every parse-only build. The closest is simdjson + `hash.s`, where Vela uses 26% less CPU time. The rest of its lead on the public workload comes from the hash.

## UTF-8 checks

Vela checks a string once, when it is read, because every Vela string is valid UTF-8. The rivals check the document again on each of the 20 or 30 passes, so the public workload spreads Vela's check over all passes. This table shows what Vela costs when it reads the same bytes with `json.streamBytes`, which checks them on every pass.

| Document, cycles in millions | Checked once | Checked every pass | Added |
| --- | ---: | ---: | ---: |
| GSoC | 57.0 / 57.0 | 59.7 / 59.2 | 5 / 4% |
| Canada | 47.4 / 47.4 | 49.0 / 49.0 | 3 / 3% |
| CITM | 38.4 / 38.5 | 40.4 / 40.4 | 5 / 5% |

## All programs

Median cycles in millions, for run one and run two. Lower is better. The controls have two runs of 24 turns of their own, after all the others. The four public programs take part again, so that every row shares the same turns. Their results in the first table decide, and the other rows help to explain them.

| Program | GSoC | Canada | CITM |
| --- | ---: | ---: | ---: |
| Vela | 57.0 / 57.0 | 47.4 / 47.4 | 38.4 / 38.5 |
| Vela, UTF-8 check every pass | 59.7 / 59.2 | 49.0 / 49.0 | 40.4 / 40.4 |
| Vela, `stream.vel` | 325.7 / 325.8 | 48.4 / 48.5 | 135.7 / 135.4 |
| Vela, parse only | 36.1 / 36.3 | 47.6 / 47.6 | 36.4 / 36.4 |
| Vela, parse only, UTF-8 check every pass | 39.4 / 39.3 | 49.2 / 49.1 | 39.0 / 39.0 |
| Blood | 249.8 / 249.7 | 117.8 / 117.5 | 95.7 / 95.7 |
| Rust | 290.0 / 290.1 | 283.1 / 281.1 | 123.4 / 123.9 |
| simdjson | 263.5 / 263.6 | 132.6 / 133.0 | 65.5 / 65.5 |
| Blood, 8 lanes | 105.5 / 105.5 | 117.7 / 117.5 | 96.1 / 96.1 |
| Rust, 8 lanes | 133.8 / 133.8 | 279.6 / 277.2 | 124.9 / 124.9 |
| simdjson, 8 lanes | 100.9 / 100.9 | 131.5 / 131.5 | 65.6 / 65.9 |
| Blood + `hash.s` | 87.6 / 87.6 | 118.2 / 118.3 | 102.3 / 102.1 |
| Rust + `hash.s` | 117.2 / 117.2 | 277.6 / 277.3 | 133.5 / 133.1 |
| simdjson + `hash.s` | 80.3 / 80.3 | 131.8 / 132.0 | 69.4 / 69.4 |
| Rust + `hash.s`, one check | 95.2 / 95.1 | 280.6 / 274.4 | 110.4 / 110.8 |
| simdjson + `hash.s`, one check | 79.3 / 79.2 | 129.0 / 128.9 | 66.7 / 66.6 |
| Rust, one check | 272.5 / 272.4 | 280.2 / 277.5 | 104.9 / 104.8 |
| simdjson, one check | 262.8 / 262.7 | 131.6 / 131.7 | 64.6 / 64.5 |
| Blood, parse only | 55.2 / 55.0 | 117.3 / 118.3 | 95.3 / 95.4 |
| Rust, parse only | 78.6 / 78.7 | 271.8 / 273.3 | 115.2 / 115.9 |
| simdjson, parse only | 55.8 / 56.0 | 132.5 / 132.8 | 59.4 / 59.3 |

"One check" means that simdjson or Rust checks UTF-8 once per process, like Vela. Blood has no reader that skips the check.

## More documents

These twelve documents and two generated streams were not used to choose any build setting. Cells show median CPU milliseconds for run one and run two.

| Document | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| twitter, 0.6 MB | 13.6 / 13.5 | 32.9 / 32.8 | 47.1 / 46.9 | 30.3 / 30.3 | win, 59% less | win, 71% less | win, 55% less |
| twitterescaped, 0.6 MB | 22.4 / 22.4 | 39.8 / 39.7 | 59.8 / 59.8 | 38.1 / 38.2 | win, 44% less | win, 63% less | win, 41% less |
| github_events, 0.1 MB | 14.0 / 14.1 | 34.1 / 34.2 | 47.2 / 47.1 | 35.4 / 35.4 | win, 59% less | win, 70% less | win, 60% less |
| update-center, 0.5 MB | 17.2 / 17.2 | 42.7 / 42.7 | 59.7 / 59.6 | 43.4 / 43.4 | win, 60% less | win, 71% less | win, 60% less |
| apache_builds, 0.1 MB | 14.2 / 14.2 | 35.5 / 35.5 | 47.1 / 47.1 | 31.7 / 31.7 | win, 60% less | win, 70% less | win, 55% less |
| random, 0.5 MB | 19.5 / 19.4 | 55.1 / 55.2 | 58.5 / 58.5 | 39.9 / 39.8 | win, 65% less | win, 67% less | win, 51% less |
| instruments, 0.2 MB | 13.8 / 13.8 | 27.4 / 27.4 | 38.2 / 38.2 | 21.8 / 21.7 | win, 49 to 50% less | win, 64% less | win, 36 to 37% less |
| numbers, 0.2 MB | 15.1 / 15.1 | 33.7 / 33.9 | 43.9 / 43.8 | 26.7 / 26.8 | win, 55% less | win, 65 to 66% less | win, 43% less |
| mesh, 0.7 MB | 21.2 / 21.2 | 41.6 / 41.3 | 48.8 / 48.7 | 36.5 / 36.1 | win, 49% less | win, 56% less | win, 41 to 42% less |
| mesh.pretty, 1.6 MB | 12.1 / 12.1 | 33.8 / 33.8 | 42.7 / 42.1 | 20.3 / 20.3 | win, 64% less | win, 71 to 72% less | win, 40 to 41% less |
| marine_ik, 3.0 MB | 22.1 / 22.1 | 46.1 / 46.2 | 50.1 / 50.2 | 41.2 / 41.3 | win, 52% less | win, 56% less | win, 46% less |
| semanticscholar-corpus, 8.6 MB | 21.0 / 21.0 | 48.0 / 48.1 | 58.6 / 58.6 | 53.7 / 53.7 | win, 56% less | win, 64% less | win, 61% less |
| mixed-16m, 16.8 MB | 25.8 / 25.8 | 57.8 / 57.9 | 76.5 / 76.7 | 60.9 / 60.8 | win, 55% less | win, 66% less | win, 58% less |
| mixed, 118.9 MB | 54.4 / 54.3 | 110.0 / 110.1 | 143.0 / 143.1 | 120.5 / 120.6 | win, 51% less | win, 62% less | win, 55% less |

Every program reads the whole file. On mixed the peak memory in MB was Vela 121 / 121, Blood 121 / 121, Rust 121 / 121 and simdjson 234 / 234. That file is read once, so there all four check UTF-8 equally often.

## Long malformed documents

A reader with a loop that does not stop at the end of its text can crash, and short test files hide that. So every program also gets 100 malformed documents of one and two megabytes, after 4 valid ones of the same sizes and layouts that it has to answer correctly. Each holds 40 correct records, then a record, value, string, number or array that stays open, and then one byte up to the end: 0x01, a space, a quote, a backslash or a digit. The table also has the programs of the [record filter](../v0.9-mac-json-filter/README.md) and the [transforms](../v0.9-mac-json-transforms/README.md).

| Work | Program | Refused | Aborted | Accepted | Crashed | Not finished |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Read all values | Vela | 100 | 0 | 0 | 0 | 0 |
| Read all values | Blood | 100 | 0 | 0 | 0 | 0 |
| Read all values | Rust | 100 | 0 | 0 | 0 | 0 |
| Read all values | simdjson | 100 | 0 | 0 | 0 | 0 |
| Read all values | Vela, small | 100 | 0 | 0 | 0 | 0 |
| Read all values | Vela, `stream.vel` | 100 | 0 | 0 | 0 | 0 |
| Read all values | Vela, parse only | 100 | 0 | 0 | 0 | 0 |
| Read all values | Vela, UTF-8 check every pass | 100 | 0 | 0 | 0 | 0 |
| Read all values | Vela, parse only, UTF-8 check every pass | 100 | 0 | 0 | 0 | 0 |
| Record filter | Vela | 100 | 0 | 0 | 0 | 0 |
| Record filter | Rust | 100 | 0 | 0 | 0 | 0 |
| Record filter | Rust, lto | 100 | 0 | 0 | 0 | 0 |
| Record filter | Blood | 100 | 0 | 0 | 0 | 0 |
| Record filter | Blood, lto | 100 | 0 | 0 | 0 | 0 |
| Transform, filter | Vela | 100 | 0 | 0 | 0 | 0 |
| Transform, filter | Rust, raw | 100 | 0 | 0 | 0 | 0 |
| Transform, filter | Rust, typed | 100 | 0 | 0 | 0 | 0 |
| Transform, filter | Blood, raw | 100 | 0 | 0 | 0 | 0 |
| Transform, filter | Blood, typed | 100 | 0 | 0 | 0 | 0 |
| Transform, filter | simdjson, dom | 100 | 0 | 0 | 0 | 0 |
| Transform, filter | simdjson, on-demand | 100 | 0 | 0 | 0 | 0 |
| Transform, minify | Vela | 100 | 0 | 0 | 0 | 0 |
| Transform, minify | Rust | 100 | 0 | 0 | 0 | 0 |
| Transform, minify | Blood, doc | 100 | 0 | 0 | 0 | 0 |
| Transform, minify | Blood, pull | 100 | 0 | 0 | 0 | 0 |
| Transform, minify | simdjson, parse + minify | 100 | 0 | 0 | 0 | 0 |
| Transform, minify | simdjson, minify | 20 | 0 | 80 | 0 | 0 |

- Transform, minify, simdjson, minify, accepted: an open record with 0x01, spaces, quotes, backslashes and digits; a missing value with 0x01, spaces, quotes, backslashes and digits; an open number with 0x01, spaces, quotes, backslashes and digits; an open array with 0x01, spaces, quotes, backslashes and digits.

We added this check after Vela itself had failed it. At commit `10aef477`, six of these documents crashed its record filter and its filter transform: 0x01 after varied records and an open record, a missing value or an open array. A loop in the kernel for records read past the end of the text. Commit `e118d88e` fixed it.

Vela has to refuse all of them with its own message, or we publish nothing. "Aborted" means that the program stopped itself on an error, which is what Rust does after a panic in these builds. A program is not finished if it needs more than 20 seconds.

## Compilers and rival build settings

- **simdjson:** Homebrew's Clang, Homebrew clang version 22.1.8, with `-O3 -mcpu=native -flto -fuse-ld=lld -std=c++17 -DSIMDJSON_EXCEPTIONS=0`
- **Rust:** rustc 1.98.1 (48a229cea 2026-09-01), LLVM version: 22.1.8, with `RUSTFLAGS="-C target-cpu=native" --config profile.release.lto="fat"`
- **Blood:** blood 0.0.24 (store vintage #e480e909), with `BLOOD_CPU=apple-m4 --release --opt 3 --lto full`
- **Vela:** the Vela compiler at the revision above, which writes assembly. The JSON kernels are hand-written assembly. Apple's assembler, Apple clang version 21.0.0 (clang-2100.5.3.3), and Apple's linker finish the program. It contains no compiled C.

Every rival has the fastest compiler and settings of our search, even where the lead was within the noise. The C adapter in the `hash.s` builds comes from Apple's Clang.

Cycles are in millions, medians of 48 alternating trials on the three files above. The last column is the geometric mean over the files, relative to the fastest build on each. We use simdjson `llvm22-O3-full`, Rust `fat` and Blood `O3-full-apple-m4` everywhere.

- simdjson: `llvm22-O3-full` was ahead of `apple-O3-full` in 29 trials and behind in 19. **That order is not stable.**
- Rust: `fat` was ahead of `thin` in 31 trials and behind in 17. **That order is not stable.**
- Blood: `O3-full-apple-m4` was ahead of `O2-full` in 31 trials and behind in 17. **That order is not stable.**
- Blood: `O3-full-apple-m4`, `O3-full` and `full` contain the same machine code, so the difference between them is noise.
- Blood: `O3-full-apple-m1` and `O3-full-generic` contain the same machine code, so the difference between them is noise.
- Blood: `O3-thin` and `thin` contain the same machine code, so the difference between them is noise.

| Build | GSoC | Canada | CITM | Relative |
| --- | ---: | ---: | ---: | ---: |
| simdjson llvm22-O3-full | 271.2 | 138.0 | 70.2 | 1.000 |
| simdjson apple-O3-full | 273.0 | 139.1 | 71.0 | 1.009 |
| simdjson apple-O3-thin | 273.8 | 140.2 | 71.4 | 1.014 |
| simdjson llvm22-O3-thin | 273.3 | 141.2 | 71.4 | 1.016 |
| simdjson llvm22-O2-thin | 272.6 | 141.9 | 71.5 | 1.018 |
| simdjson apple-O2-thin | 274.3 | 140.7 | 71.8 | 1.018 |
| simdjson apple-O3 | 274.1 | 144.9 | 70.7 | 1.022 |
| simdjson llvm22-O3 | 274.0 | 141.3 | 72.8 | 1.024 |
| Rust fat | 303.4 | 283.7 | 129.4 | 1.001 |
| Rust thin | 302.3 | 287.8 | 129.5 | 1.005 |
| Rust fat-O2 | 304.4 | 284.7 | 130.4 | 1.006 |
| Rust thin-O2 | 304.6 | 292.9 | 132.0 | 1.020 |
| Rust off | 306.9 | 293.9 | 133.0 | 1.026 |
| Blood O3-full-apple-m4 | 266.5 | 124.9 | 100.1 | 1.001 |
| Blood O2-full | 265.8 | 126.3 | 100.4 | 1.005 |
| Blood O3-full-apple-m1 | 265.8 | 125.6 | 101.3 | 1.006 |
| Blood O3-full | 266.3 | 125.6 | 101.1 | 1.006 |
| Blood O3-full-generic | 266.4 | 125.8 | 101.0 | 1.006 |
| Blood full | 265.8 | 126.0 | 101.9 | 1.009 |
| Blood off | 270.3 | 132.0 | 105.3 | 1.042 |
| Blood O2-thin | 275.1 | 147.9 | 105.5 | 1.089 |
| Blood O3-thin | 277.0 | 148.0 | 105.8 | 1.093 |
| Blood thin | 276.9 | 149.3 | 105.4 | 1.095 |

## Limits

- fseventsd, a macOS service, kept one of the 14 cores busy the whole time. It used 4:00.6 minutes of processor time in run one and 4:00.5 in run two. The runs took 4:00 and 3:59 minutes. That was the same for all programs, but we do not know what it costs them. Our other projects on this Mac paused for both runs. [conditions.txt](conditions.txt) holds these readings. The runs took place between 2027-01-02 05:08 and 2027-01-02 05:16 UTC. The one-minute load average ranged from 2.4 to 3.8 in that time. The reports hold the start and the load of every turn. Turns keep the programs of one file next to each other, so they share most of the noise that is left.
- The two runs followed each other directly on the same Mac, so they show repeatability only.
- The programs ran one after the other without a pause. We recomputed the clock speed from the cycles and the CPU time of every sample. Its median was 4.03 to 4.05 GHz for every program, and the slowest single sample ran at 3.60 GHz.
- For the public files, the number files and the controls, no uncounted run came first. The first sample of a program took 0.2% more CPU time than its own median in the middle case and 7.6% more in the worst.
- The order in the table of all programs was not balanced: 18 of its 21 programs came first in 1 or 2 of the 24 turns and 3 never did. In the tables with four programs, each came first 6 times. With the small documents, it was 4 or 5 times.
- The search for the rival builds ran at loads of 42 to 253, and the order it found was not stable for any rival. Profile-guided builds were not tried.
- A process includes startup, reading the file and printing.
- We did not measure branch misses. macOS gives these counters only to privileged tools.
- These results are for Apple Silicon. [Linux x86-64](../v0.9-linux-streaming/public/README.md) runs a different Vela program and has its own results.

## Files

- [one.json](one.json) and [two.json](two.json) hold every sample of the three public files, with the order of the programs, tool versions and hashes of inputs and binaries.
- [controls-one.json](controls-one.json) and [controls-two.json](controls-two.json) hold the same files with all controls.
- [numbers-one.json](numbers-one.json) and [numbers-two.json](numbers-two.json) hold the number files.
- [small-one.json](small-one.json) and [small-two.json](small-two.json) hold the small documents.
- [extended-one.json](extended-one.json) and [extended-two.json](extended-two.json) hold the other documents.
- [broken.json](broken.json) holds what every program did with each malformed document.
- [variants.json](variants.json) holds the search for rival builds.

Check this page against the samples with `python3 -B bench/homepage/streams/report.py bench/results/v0.9-mac-json-streams --check`. The [harness guide](../../homepage/streams/README.md) explains how to repeat the runs.
