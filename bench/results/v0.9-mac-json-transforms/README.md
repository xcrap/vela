# Writing JSON on Apple Silicon

**[Later runs](../v0.9-mac-json-third/README.md) measured a newer Vela against the same rivals.** This page keeps the results of the first official runs.

Vela, Rust's serde_json, Blood and simdjson write JSON from strings, from selected fields and from whole documents. Every output has to equal Python's answer byte for byte. We made two separate runs of 20 turns, a number fixed beforehand, at Vela revision `be71a81`. The [stream results](../v0.9-mac-json-streams/README.md) name the Mac and the versions of all tools.

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

- **quote ascii:** Vela wins against all four. It uses 22 to 23% less CPU time than simdjson, the fastest rival.
- **quote escapes:** Vela wins against all four. It uses 88% less CPU time than Rust, the fastest rival.
- **quote unicode:** Vela wins against all four. It uses 21 to 23% less CPU time than simdjson, the fastest rival.
- **quote short:** Vela wins against all four. It uses 29% less CPU time than simdjson, the fastest rival.
- **quote mixed:** Vela wins against all four. It uses 37 to 39% less CPU time than simdjson, the fastest rival.
- **quote long:** Vela wins against all four. It uses 35 to 36% less CPU time than simdjson, the fastest rival.
- **filter records:** Vela has no clear lead over simdjson On-Demand (1.01× / 1.01× the CPU time), which does not check the contents of fields that it does not read. With a UTF-8 check in every pass, as On-Demand does, Vela loses to it (1.06× / 1.05× the CPU time). Vela wins against all five that validate the whole document. It uses 38% less CPU time than simdjson DOM, the fastest of them.
- **minify records:** Vela loses to `simdjson::minify` (3.63× / 3.65× the CPU time), which does not validate and accepts invalid documents. It wins against all four that decide this row. It uses 46 to 47% less CPU time than simdjson, the fastest of them. Blood's document reader accepts 1 of our 10 malformed documents: invalid UTF-8.
- **minify irregular:** Vela loses to `simdjson::minify` (7.42× / 7.42× the CPU time), which does not validate and accepts invalid documents. It wins against all four that decide this row. It uses 39% less CPU time than simdjson, the fastest of them. Blood's document reader accepts 1 of our 10 malformed documents: invalid UTF-8.
- **minify citm_catalog:** Vela loses to `simdjson::minify` (2.77× / 2.76× the CPU time), which does not validate and accepts invalid documents. It wins against all four that decide this row. It uses 27% less CPU time than simdjson, the fastest of them. Blood's document reader accepts 1 of our 10 malformed documents: invalid UTF-8.

Times are medians of user and system CPU time for one pass over the document, for run one and run two. Each sample is the difference between a process with many passes and one with a single pass, so startup and reading the file cancel out. A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs. If a rival has several ways to do the same work, Vela has to beat each of them.

## Quote strings

Write lines of text as one JSON array of strings.

| Document, CPU ms | Vela | Rust | Blood | simdjson | simdjson, one by one | vs Rust | vs Blood | vs simdjson | vs simdjson, one by one |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ascii` | 0.22 / 0.22 | 1.27 / 1.27 | 0.49 / 0.49 | 0.28 / 0.28 | 0.32 / 0.32 | win, 83% less | win, 56% less | win, 22 to 23% less | win, 32% less |
| `escapes` | 0.85 / 0.85 | 7.26 / 7.27 | 14.64 / 14.59 | 7.53 / 7.55 | 7.58 / 7.57 | win, 88% less | win, 94% less | win, 89% less | win, 89% less |
| `unicode` | 0.21 / 0.21 | 1.25 / 1.25 | 0.49 / 0.49 | 0.27 / 0.28 | 0.32 / 0.31 | win, 83% less | win, 56% less | win, 21 to 23% less | win, 32 to 33% less |
| `short` | 0.75 / 0.75 | 2.00 / 2.00 | 1.81 / 1.82 | 1.06 / 1.06 | 1.40 / 1.40 | win, 62% less | win, 59% less | win, 29% less | win, 46% less |
| `mixed` | 0.61 / 0.61 | 1.65 / 1.65 | 1.63 / 1.63 | 0.99 / 0.97 | 1.02 / 1.04 | win, 63% less | win, 63% less | win, 37 to 39% less | win, 41 to 42% less |
| `long` | 0.07 / 0.07 | 1.03 / 1.03 | 0.14 / 0.14 | 0.11 / 0.11 | 0.21 / 0.19 | win, 93% less | win, 51% less | win, 35 to 36% less | win, 64 to 67% less |

Median cycles for each byte of input:

| Document | Vela | Rust | Blood | simdjson | simdjson, one by one |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ascii` | 0.25 / 0.25 | 1.49 / 1.48 | 0.58 / 0.58 | 0.33 / 0.33 | 0.37 / 0.37 |
| `escapes` | 1.05 / 1.06 | 9.03 / 9.03 | 18.24 / 18.18 | 9.38 / 9.40 | 9.44 / 9.43 |
| `unicode` | 0.25 / 0.25 | 1.49 / 1.49 | 0.58 / 0.58 | 0.32 / 0.33 | 0.38 / 0.37 |
| `short` | 1.69 / 1.69 | 4.49 / 4.48 | 4.07 / 4.07 | 2.36 / 2.39 | 3.15 / 3.14 |
| `mixed` | 0.90 / 0.90 | 2.45 / 2.45 | 2.42 / 2.41 | 1.47 / 1.43 | 1.52 / 1.55 |
| `long` | 0.07 / 0.07 | 1.06 / 1.05 | 0.14 / 0.14 | 0.11 / 0.11 | 0.21 / 0.20 |

## Filter records

The task is to validate the whole document and to write `id`, `name` and `score` of every record with an `age` of 60 or more. The raw programs copy the spelling of a field. The typed ones decode the value and write it again. Vela copies.

| Document, CPU ms | Vela | Rust, raw | Rust, typed | Blood, raw | Blood, typed | simdjson DOM | vs Rust, raw | vs Rust, typed | vs Blood, raw | vs Blood, typed | vs simdjson DOM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `records` | 2.27 / 2.27 | 7.39 / 7.41 | 7.61 / 7.54 | 5.72 / 5.72 | 9.74 / 9.68 | 3.68 / 3.68 | win, 69% less | win, 70% less | win, 60% less | win, 77% less | win, 38% less |

Median cycles for each byte of input:

| Document | Vela | Rust, raw | Rust, typed | Blood, raw | Blood, typed | simdjson DOM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `records` | 1.83 / 1.83 | 5.96 / 5.98 | 6.15 / 6.09 | 4.62 / 4.62 | 7.87 / 7.82 | 2.97 / 2.97 |

## Remove whitespace

The task is to validate a document and to write it without whitespace.

| Document, CPU ms | Vela | Rust | Blood document | Blood Pull | simdjson | vs Rust | vs Blood document | vs Blood Pull | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `records` | 2.12 / 2.13 | 10.34 / 10.35 | 6.80 / 6.79 | 9.30 / 9.30 | 3.98 / 3.96 | win, 79% less | win, 69% less | win, 77% less | win, 46 to 47% less |
| `irregular` | 2.24 / 2.24 | 7.62 / 7.63 | 6.77 / 6.80 | 6.49 / 6.49 | 3.67 / 3.68 | win, 71% less | win, 67% less | win, 65 to 66% less | win, 39% less |
| `citm_catalog` | 0.32 / 0.32 | 1.00 / 1.00 | 0.49 / 0.49 | 0.80 / 0.80 | 0.45 / 0.45 | win, 67 to 68% less | win, 34% less | win, 59 to 60% less | win, 27% less |

Median cycles for each byte of input:

| Document | Vela | Rust | Blood document | Blood Pull | simdjson |
| --- | ---: | ---: | ---: | ---: | ---: |
| `records` | 1.02 / 1.02 | 4.97 / 4.98 | 3.27 / 3.27 | 4.47 / 4.47 | 1.91 / 1.91 |
| `irregular` | 2.09 / 2.09 | 7.12 / 7.14 | 6.34 / 6.36 | 6.06 / 6.07 | 3.44 / 3.44 |
| `citm_catalog` | 0.76 / 0.76 | 2.33 / 2.33 | 1.16 / 1.15 | 1.87 / 1.87 | 1.04 / 1.04 |

## Programs that check less

simdjson On-Demand skips the contents of fields it does not read, and `simdjson::minify` accepts invalid documents. We fixed before the runs that they do not decide whether Vela wins a row. The list at the top names their results all the same, and these are the numbers.

| Work | Program | Vela, CPU ms | Program, CPU ms | Vela |
| --- | ---: | ---: | ---: | ---: |
| filter records | simdjson On-Demand | 2.27 / 2.27 | 2.25 / 2.25 | inconclusive, 1.01× / 1.01× |
| minify records | `simdjson::minify` | 2.12 / 2.13 | 0.58 / 0.58 | loss, 3.63× / 3.65× |
| minify irregular | `simdjson::minify` | 2.24 / 2.24 | 0.30 / 0.30 | loss, 7.42× / 7.42× |
| minify citm_catalog | `simdjson::minify` | 0.32 / 0.32 | 0.12 / 0.12 | loss, 2.77× / 2.76× |

## Malformed documents

We gave the same programs ten short documents, one mistake in each, and a valid document of the same layout that every program reads correctly. This was a separate check without timing. Most mistakes are in a field that the filter does not need.

- **Filter records:** Vela, Rust raw, Rust typed, Blood raw, Blood typed and simdjson DOM refuse all 10. simdjson On-Demand accepts 5 of our 10 malformed documents: the number `1-2e+`, the number `01`, the number `1.`, the escape `\q` and the escape `\u12x4`.
- **Remove whitespace:** Vela, Rust, Blood Pull and simdjson refuse all 10. Blood's document reader accepts 1 of our 10 malformed documents: invalid UTF-8. `simdjson::minify` accepts all 10 of our malformed documents.

[malformed.json](malformed.json) holds every result. A program that refuses all ten can still miss other mistakes. The [stream results](../v0.9-mac-json-streams/README.md) show what the programs do with long malformed documents.

## Balanced order and a UTF-8 check in every pass

The order of the published runs was not balanced, and their times leave out Vela's UTF-8 check. So we ran the filter and the whitespace rows twice more, between 2027-01-02 08:44 and 2027-01-02 08:46 UTC, with the same programs and inputs. Every program now came first equally often and ran equally often right after each other one, in 24 turns for the filter and 28 for the whitespace. A second build of the Vela program also checked the UTF-8 of the whole document in every pass. We fixed the rules for this section before the runs. They do not replace the figures above.

- **Order:** Every verdict is the same as in the published runs.
- **UTF-8 check:** With the check in every pass, Vela still wins against every rival that decides a row. Compared with the same runs without it, these verdicts change: filter records against simdjson On-Demand (inconclusive, 1.01× / 1.01×, now loss, 1.06× / 1.05×).
- **Cost of the check:** 4.9 / 4.9% for filter records, 8.4 / 8.1% for minify records, 0.6 / 2.2% for minify irregular and 3.8 / 4.3% for minify citm_catalog, in run one and run two.

| Work | Program | Published | Balanced order | With the UTF-8 check |
| --- | ---: | ---: | ---: | ---: |
| filter records | Rust, raw | win, 69% less | win, 69% less | win, 68% less |
| filter records | Rust, typed | win, 70% less | win, 70% less | win, 68 to 69% less |
| filter records | Blood, raw | win, 60% less | win, 60% less | win, 58 to 59% less |
| filter records | Blood, typed | win, 77% less | win, 77% less | win, 76% less |
| filter records | simdjson DOM | win, 38% less | win, 38% less | win, 35% less |
| filter records | simdjson On-Demand | inconclusive, 1.01× / 1.01× | inconclusive, 1.01× / 1.01× | loss, 1.06× / 1.05× |
| minify records | Rust | win, 79% less | win, 79% less | win, 78% less |
| minify records | Blood document | win, 69% less | win, 69% less | win, 66% less |
| minify records | Blood Pull | win, 77% less | win, 77% less | win, 75% less |
| minify records | simdjson | win, 46 to 47% less | win, 46 to 47% less | win, 42% less |
| minify records | `simdjson::minify` | loss, 3.63× / 3.65× | loss, 3.64× / 3.65× | loss, 3.94× / 3.95× |
| minify irregular | Rust | win, 71% less | win, 71% less | win, 70% less |
| minify irregular | Blood document | win, 67% less | win, 67% less | win, 67% less |
| minify irregular | Blood Pull | win, 65 to 66% less | win, 65 to 66% less | win, 65% less |
| minify irregular | simdjson | win, 39% less | win, 39 to 40% less | win, 38% less |
| minify irregular | `simdjson::minify` | loss, 7.42× / 7.42× | loss, 7.45× / 7.36× | loss, 7.49× / 7.52× |
| minify citm_catalog | Rust | win, 67 to 68% less | win, 67 to 68% less | win, 66% less |
| minify citm_catalog | Blood document | win, 34% less | win, 34% less | win, 31 to 32% less |
| minify citm_catalog | Blood Pull | win, 59 to 60% less | win, 59 to 60% less | win, 58% less |
| minify citm_catalog | simdjson | win, 27% less | win, 27% less | win, 24% less |
| minify citm_catalog | `simdjson::minify` | loss, 2.77× / 2.76× | loss, 2.76× / 2.76× | loss, 2.87× / 2.88× |

The programs ran one after the other without a pause. We recomputed the clock speed from the cycles and the CPU time of every sample. Its median was 4.04 GHz for every program, and the slowest single sample ran at 3.65 GHz. fseventsd, a macOS service, used 99% of one core in run one and 102% in run two. The one-minute load average ranged from 2.5 to 3.1. [balanced-one.json](balanced-one.json) and [balanced-two.json](balanced-two.json) hold every sample, and [balanced-conditions.txt](balanced-conditions.txt) the readings around both runs.

## Limits

- fseventsd, a macOS service, kept one of the 14 cores busy the whole time. It used 4:00.6 minutes of processor time in run one and 4:00.5 in run two. The runs took 4:00 and 3:59 minutes. That was the same for all programs, but we do not know what it costs them. Our other projects on this Mac paused for both runs. [conditions.txt](conditions.txt) holds these readings. The runs took place between 2027-01-02 05:09 and 2027-01-02 05:14 UTC. The one-minute load average ranged from 2.5 to 3.3 in that time. The reports hold the start and the load of every sample.
- Filtering and removing whitespace: Vela and Rust check the UTF-8 of a file once, when they read it, so their check is not part of these times. simdjson and Blood check it in every pass, except Blood's document reader and `simdjson::minify`, which never do. [Two later runs](#balanced-order-and-a-utf-8-check-in-every-pass) show what a check in every pass costs.
- The two runs followed each other directly on the same Mac, so they show repeatability only.
- The programs ran one after the other without a pause. We recomputed the clock speed from the cycles and the CPU time of every sample. Its median was 4.04 GHz for every program, and the slowest single sample ran at 3.77 GHz.
- The order of the programs was not balanced. In the rows that remove whitespace, only Rust, Blood Pull and `simdjson::minify` ever came first. In the filter row, a program came first 2 to 4 times, and in the quote rows 4 times. Every program followed only two others. In the median, the CPU time in each place of a turn was within 0.1% of the program's own median. [Two later runs](#balanced-order-and-a-utf-8-check-in-every-pass) repeat the filter and the whitespace rows in a balanced order.
- The rivals use the build settings that were fastest on the stream documents. We did not search for better ones on this work. The search for the rival builds ran at loads of 42 to 253, and the order it found was not stable for any rival. Profile-guided builds were not tried.
- The [harness guide](../../homepage/json/README.md) describes the inputs, the work of each program and how to repeat the runs.

[transforms-one.json](transforms-one.json) and [transforms-two.json](transforms-two.json) hold every sample and the hashes of inputs and binaries. Check this page against them with `python3 -B bench/homepage/streams/pages.py transforms bench/results/v0.9-mac-json-transforms --check`.
