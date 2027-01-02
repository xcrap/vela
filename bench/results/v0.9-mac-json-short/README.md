# JSON streams on Apple Silicon, second official runs

**[Later runs](../v0.9-mac-json-third/README.md) measured a newer Vela against the same rivals.** The [fourth runs](../v0.9-mac-json-fourth/README.md) did that again. This page keeps the results of the second official runs.

We ran the comparisons of our [first official runs](../v0.9-mac-json-streams/README.md) again with a newer Vela. Its JSON kernel now reads short documents, and the last 512 bytes of longer ones, from a copy with free space behind it. Everything else is the same: the builds of Blood, Rust's serde_json and simdjson, the documents, the rules and the Mac. The first runs used Vela at `be71a81` and these use `bb4196c`.

The first results stay as they are, and this page shows both. **A faster Vela is not a win.** A win needs a rival that is slower in the same runs.

## Every comparison

- **Small documents:** Vela loses 17, has no clear lead in 2 and wins 8 of 27 comparisons. In the first runs, it lost 23, had no clear lead in 1 and won 3 of 27.
  - Loses to Blood: `[]` (6.23× / 6.17×), `[0.1]` (5.16× / 5.18×), `[6.02214076e23]` (6.47× / 6.54×), Two coordinates (3.02× / 3.03×), 8 decimals (1.05× / 1.05×) and Chat message (1.58× / 1.58×)
  - Loses to Rust: `[]` (13.1× / 12.9×), `[0.1]` (6.14× / 6.18×), `[6.02214076e23]` (5.68× / 6.00×), Two coordinates (2.17× / 2.17×) and 8 decimals (1.21× / 1.22×)
  - Loses to simdjson: `[]` (3.56× / 3.51×), `[0.1]` (3.49× / 3.49×), `[6.02214076e23]` (4.41× / 4.46×), Two coordinates (2.75× / 2.75×), 8 decimals (1.36× / 1.36×) and Chat message (1.84× / 1.84×)
  - No clear lead over Rust: Chat message (1.02× / 1.03×)
  - No clear lead over simdjson: Order (0.98× / 0.98×)
- **Public files:** Vela wins 9 of 9 comparisons. In the first runs, it won 9 of 9.
- **Number files:** Vela wins 12 of 12 comparisons. In the first runs, it won 12 of 12.
- **Single values:** Vela loses 12 of 12 comparisons. These were not in the first runs.
  - Loses to Blood: `true` (19.3× / 19.5×), `48213` (13.1× / 13.1×), `0.1` (12.2× / 12.2×) and `"ok"` (16.3× / 16.4×)
  - Loses to Rust: `true` (34.8× / 35.2×), `48213` (18.3× / 18.3×), `0.1` (14× / 14.1×) and `"ok"` (13.3× / 13.4×)
  - Loses to simdjson: `true` (11.2× / 11.3×), `48213` (4.46× / 4.52×), `0.1` (4.81× / 4.82×) and `"ok"` (8.64× / 8.70×)
- **More documents:** Vela wins 42 of 42 comparisons. In the first runs, it won 42 of 42.

The rivals are the same programs as before. Their CPU time differs between the two sets by 0.1% in the median and by at most 4.1%. That is how much the Mac alone can change a time.

Verdicts that changed since the first runs:

- **Worse:** none
- **Better:**
  - Against Blood: Order (from loss to win) and Decimals of 793 bytes (from loss to win)
  - Against Rust: Chat message (from loss to no clear lead), Order (from no clear lead to win) and Decimals of 793 bytes (from loss to win)
  - Against simdjson: Order (from loss to no clear lead) and Decimals of 793 bytes (from loss to win)

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

## Rules

We wrote these rules, the text of this page and its generator on 2 January 2027, before the first of these runs.

- Each group has two separate runs, and both count. The numbers of turns were fixed beforehand: 30 for the small documents and the single values, 24 for the other files and 42 for the controls. Every program comes first equally often, and equally often right after each other one.
- A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs. The same margin against Vela is a loss. Everything else is inconclusive.
- Each group is judged as a group of its own, as in the first runs.
- Every row stays on this page, whatever the result. A run that stops early starts again from the beginning, and the page says so. A finished run is never repeated.
- If time runs out, the controls are left out first, then the documents under "More documents" and then the single values. The results play no part in that.

## Small documents

Each process parses one document 5,314 to 4,000,000 times. We subtract a process with a single pass and divide by the passes. Vela runs [small.vel](../../homepage/streams/small.vel) here and checks UTF-8 in every pass, like its rivals.

| Document | vs Blood, first runs | vs Blood, now | vs Rust, first runs | vs Rust, now | vs simdjson, first runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `[]`, 2 bytes | loss, 13.4× / 13.5× | loss, 6.23× / 6.17× | loss, 28.2× / 28.3× | loss, 13.1× / 12.9× | loss, 7.82× / 7.86× | loss, 3.56× / 3.51× |
| `[0.1]`, 5 bytes | loss, 8.50× / 8.54× | loss, 5.16× / 5.18× | loss, 10.1× / 10.2× | loss, 6.14× / 6.18× | loss, 5.86× / 5.89× | loss, 3.49× / 3.49× |
| `[6.02214076e23]`, 15 bytes | loss, 14.8× / 14.7× | loss, 6.47× / 6.54× | loss, 13.8× / 13.7× | loss, 5.68× / 6.00× | loss, 10.2× / 10.2× | loss, 4.41× / 4.46× |
| Two coordinates, 33 bytes | loss, 6.15× / 6.13× | loss, 3.02× / 3.03× | loss, 4.41× / 4.27× | loss, 2.17× / 2.17× | loss, 5.63× / 5.62× | loss, 2.75× / 2.75× |
| 8 decimals, 61 bytes | loss, 4.16× / 4.15× | loss, 1.05× / 1.05× | loss, 4.90× / 4.83× | loss, 1.21× / 1.22× | loss, 5.47× / 5.55× | loss, 1.36× / 1.36× |
| Chat message, 149 bytes | loss, 3.63× / 3.64× | loss, 1.58× / 1.58× | loss, 2.35× / 2.37× | inconclusive, 1.02× / 1.03× | loss, 4.21× / 4.23× | loss, 1.84× / 1.84× |
| Order, 602 bytes | loss, 1.24× / 1.24× | win, 22% less | inconclusive, 1.01× / 1.00× | win, 37% less | loss, 1.57× / 1.57× | inconclusive, 0.98× / 0.98× |
| Decimals, 793 bytes | loss, 1.57× / 1.58× | win, 32% less | loss, 1.21× / 1.21× | win, 49% less | loss, 1.71× / 1.71× | win, 28% less |
| Decimals, 3,193 bytes | win, 18 to 19% less | win, 37% less | win, 40% less | win, 54% less | win, 14% less | win, 34% less |

Medians of the CPU time in ns, for run one and run two of each set:

| Document | Vela, first runs | Vela, now | Blood, first runs | Blood, now | Rust, first runs | Rust, now | simdjson, first runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `[]`, 2 bytes | 90.3 / 90.9 | 41.9 / 41.5 | 6.7 / 6.7 | 6.7 / 6.7 | 3.2 / 3.2 | 3.2 / 3.2 | 11.5 / 11.6 | 11.8 / 11.8 | -54% / -54% |
| `[0.1]`, 5 bytes | 100.8 / 101.2 | 60.9 / 61.0 | 11.9 / 11.8 | 11.8 / 11.8 | 10.0 / 10.0 | 9.9 / 9.9 | 17.2 / 17.2 | 17.5 / 17.5 | -40% / -40% |
| `[6.02214076e23]`, 15 bytes | 189.3 / 189.0 | 83.0 / 83.9 | 12.8 / 12.8 | 12.8 / 12.8 | 13.7 / 13.8 | 14.6 / 14.0 | 18.6 / 18.6 | 18.8 / 18.8 | -56% / -56% |
| Two coordinates, 33 bytes | 167.4 / 167.1 | 82.3 / 82.4 | 27.2 / 27.2 | 27.2 / 27.2 | 38.0 / 39.1 | 37.9 / 38.0 | 29.7 / 29.7 | 29.9 / 30.0 | -51% / -51% |
| 8 decimals, 61 bytes | 326.0 / 325.6 | 81.0 / 81.1 | 78.3 / 78.4 | 77.1 / 77.2 | 66.6 / 67.5 | 66.9 / 66.4 | 59.6 / 58.6 | 59.6 / 59.5 | -75% / -75% |
| Chat message, 149 bytes | 587.7 / 589.4 | 255.9 / 256.0 | 161.8 / 162.1 | 162.4 / 161.9 | 249.6 / 249.0 | 252.0 / 249.2 | 139.7 / 139.2 | 139.3 / 139.3 | -56% / -57% |
| Order, 602 bytes | 752.8 / 748.6 | 469.9 / 470.0 | 605.6 / 603.7 | 606.1 / 604.3 | 745.4 / 748.2 | 745.6 / 749.5 | 479.0 / 477.3 | 479.7 / 477.7 | -38% / -37% |
| Decimals, 793 bytes | 984.4 / 984.1 | 413.7 / 413.7 | 628.2 / 623.4 | 608.8 / 608.5 | 811.7 / 811.4 | 804.5 / 806.3 | 574.8 / 574.2 | 574.0 / 574.0 | -58% / -58% |
| Decimals, 3,193 bytes | 1945.2 / 1945.1 | 1483.0 / 1481.9 | 2381.9 / 2390.6 | 2360.8 / 2339.8 | 3221.6 / 3224.2 | 3226.7 / 3247.3 | 2253.9 / 2254.7 | 2252.7 / 2252.0 | -24% / -24% |

The last column compares two versions of Vela and says nothing about the rivals.

The public Vela program checks UTF-8 once per process and keeps a second set of totals for each document. These are the median cycles with that program beside the others, in these runs:

| Document, cycles | Vela | Vela, public program | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: | ---: |
| `[]`, 2 bytes | 169 / 167 | 195 / 196 | 27 / 27 | 13 / 13 | 48 / 48 |
| `[0.1]`, 5 bytes | 246 / 246 | 285 / 284 | 48 / 48 | 40 / 40 | 70 / 71 |
| `[6.02214076e23]`, 15 bytes | 335 / 339 | 310 / 311 | 52 / 52 | 59 / 56 | 76 / 76 |
| Two coordinates, 33 bytes | 332 / 333 | 375 / 375 | 110 / 110 | 153 / 153 | 120 / 121 |
| 8 decimals, 61 bytes | 327 / 327 | 386 / 384 | 311 / 312 | 270 / 268 | 240 / 240 |
| Chat message, 149 bytes | 1033 / 1033 | 1056 / 1051 | 655 / 654 | 1017 / 1007 | 562 / 560 |
| Order, 602 bytes | 1897 / 1896 | 1923 / 1918 | 2439 / 2441 | 3008 / 3023 | 1933 / 1930 |
| Decimals, 793 bytes | 1668 / 1670 | 1704 / 1704 | 2447 / 2461 | 3250 / 3258 | 2317 / 2318 |
| Decimals, 3193 bytes | 5985 / 5987 | 5883 / 5881 | 9528 / 9454 | 13021 / 13110 | 9094 / 9095 |

## Single values

A JSON document can also be a single number, string or word. Our own measurements before these runs showed the new Vela up to 11% slower there than the old one, and none of our official documents covered that. So we added four of them before the runs. The small program of the first runs took part in the same turns.

| Value, CPU ns | Vela | Blood | Rust | simdjson | Vela of the first runs | vs Blood | vs Rust | vs simdjson | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `true` | 85.8 / 86.8 | 4.4 / 4.4 | 2.5 / 2.5 | 7.6 / 7.7 | 84.3 / 85.7 | loss, 19.3× / 19.5× | loss, 34.8× / 35.2× | loss, 11.2× / 11.3× | +2% / +1% |
| `48213` | 90.2 / 90.6 | 6.9 / 6.9 | 4.9 / 4.9 | 20.2 / 20.1 | 89.3 / 89.1 | loss, 13.1× / 13.1× | loss, 18.3× / 18.3× | loss, 4.46× / 4.52× | +1% / +2% |
| `0.1` | 90.2 / 90.3 | 7.4 / 7.4 | 6.4 / 6.4 | 18.7 / 18.7 | 90.2 / 89.3 | loss, 12.2× / 12.2× | loss, 14× / 14.1× | loss, 4.81× / 4.82× | -0% / +1% |
| `"ok"` | 104.4 / 105.0 | 6.4 / 6.4 | 7.8 / 7.8 | 12.1 / 12.1 | 103.1 / 102.6 | loss, 16.3× / 16.4× | loss, 13.3× / 13.4× | loss, 8.64× / 8.70× | +1% / +2% |

## Public files

These are the three files of the public benchmark. Vela checks UTF-8 once per process and its rivals in every pass. The section about the controls shows what that saves, and how much of the lead on GSoC comes from the hash.

| Document | vs Blood, first runs | vs Blood, now | vs Rust, first runs | vs Rust, now | vs simdjson, first runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GSoC | win, 77% less | win, 77% less | win, 80% less | win, 80% less | win, 78% less | win, 78% less |
| Canada | win, 60% less | win, 60% less | win, 83% less | win, 83% less | win, 64% less | win, 64% less |
| CITM | win, 59 to 60% less | win, 60% less | win, 69% less | win, 69% less | win, 41% less | win, 41% less |

Medians of the CPU time in ms, for run one and run two of each set:

| Document | Vela, first runs | Vela, now | Blood, first runs | Blood, now | Rust, first runs | Rust, now | simdjson, first runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GSoC | 14.2 / 14.3 | 14.3 / 14.2 | 61.7 / 61.9 | 61.9 / 61.9 | 71.7 / 71.8 | 71.8 / 71.8 | 65.1 / 65.3 | 65.3 / 65.2 | +0% / -1% |
| Canada | 11.8 / 11.8 | 11.8 / 11.8 | 29.2 / 29.5 | 29.6 / 29.5 | 68.6 / 69.7 | 69.7 / 69.8 | 32.9 / 33.0 | 32.9 / 32.8 | -0% / -0% |
| CITM | 9.6 / 9.6 | 9.6 / 9.6 | 23.7 / 23.7 | 23.7 / 23.7 | 30.6 / 30.7 | 30.7 / 30.5 | 16.3 / 16.3 | 16.2 / 16.3 | -0% / +0% |

## Number files

| Document | vs Blood, first runs | vs Blood, now | vs Rust, first runs | vs Rust, now | vs simdjson, first runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Doubles | win, 65% less | win, 65% less | win, 77 to 78% less | win, 77% less | win, 72% less | win, 72% less |
| Exponents | win, 32 to 33% less | win, 33% less | win, 69% less | win, 69% less | win, 41% less | win, 41% less |
| Science | win, 38% less | win, 38 to 39% less | win, 52% less | win, 52% less | win, 30% less | win, 30% less |
| Integers | win, 58% less | win, 58% less | win, 70% less | win, 70% less | win, 77% less | win, 77% less |

Medians of the CPU time in ms, for run one and run two of each set:

| Document | Vela, first runs | Vela, now | Blood, first runs | Blood, now | Rust, first runs | Rust, now | simdjson, first runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Doubles | 7.2 / 7.3 | 7.3 / 7.3 | 21.0 / 21.1 | 21.0 / 21.1 | 32.2 / 32.3 | 32.2 / 32.3 | 26.0 / 26.1 | 26.1 / 25.9 | +0% / -0% |
| Exponents | 11.1 / 11.1 | 11.1 / 11.1 | 16.4 / 16.5 | 16.5 / 16.5 | 35.8 / 35.8 | 35.8 / 35.8 | 18.7 / 18.8 | 18.8 / 18.7 | +0% / -0% |
| Science | 13.3 / 13.3 | 13.3 / 13.2 | 21.5 / 21.6 | 21.6 / 21.5 | 27.8 / 27.9 | 27.9 / 27.8 | 19.0 / 19.0 | 19.0 / 19.0 | +0% / -1% |
| Integers | 8.3 / 8.3 | 8.3 / 8.3 | 19.6 / 19.6 | 19.6 / 19.6 | 27.9 / 28.1 | 28.1 / 28.1 | 36.6 / 36.6 | 36.5 / 36.6 | +0% / +0% |

## More documents

| Document | vs Blood, first runs | vs Blood, now | vs Rust, first runs | vs Rust, now | vs simdjson, first runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| twitter | win, 59% less | win, 59% less | win, 71% less | win, 71% less | win, 55% less | win, 55% less |
| twitterescaped | win, 44% less | win, 44% less | win, 63% less | win, 63% less | win, 41% less | win, 41% less |
| github_events | win, 59% less | win, 59% less | win, 70% less | win, 71% less | win, 60% less | win, 61% less |
| update-center | win, 60% less | win, 60% less | win, 71% less | win, 71% less | win, 60% less | win, 60% less |
| apache_builds | win, 60% less | win, 60% less | win, 70% less | win, 70% less | win, 55% less | win, 55% less |
| random | win, 65% less | win, 65% less | win, 67% less | win, 67% less | win, 51% less | win, 51% less |
| instruments | win, 49 to 50% less | win, 50% less | win, 64% less | win, 64% less | win, 36 to 37% less | win, 37% less |
| numbers | win, 55% less | win, 56% less | win, 65 to 66% less | win, 66% less | win, 43% less | win, 44% less |
| mesh | win, 49% less | win, 48 to 49% less | win, 56% less | win, 56% less | win, 41 to 42% less | win, 41 to 42% less |
| mesh.pretty | win, 64% less | win, 64% less | win, 71 to 72% less | win, 72% less | win, 40 to 41% less | win, 41% less |
| marine_ik | win, 52% less | win, 52% less | win, 56% less | win, 56% less | win, 46% less | win, 46% less |
| semanticscholar-corpus | win, 56% less | win, 56% less | win, 64% less | win, 64% less | win, 61% less | win, 61% less |
| mixed-16m | win, 55% less | win, 55% less | win, 66% less | win, 66% less | win, 58% less | win, 58% less |
| mixed | win, 51% less | win, 50 to 51% less | win, 62% less | win, 62% less | win, 55% less | win, 55% less |

Medians of the CPU time in ms, for run one and run two of each set:

| Document | Vela, first runs | Vela, now | Blood, first runs | Blood, now | Rust, first runs | Rust, now | simdjson, first runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| twitter | 13.6 / 13.5 | 13.5 / 13.5 | 32.9 / 32.8 | 32.8 / 32.8 | 47.1 / 46.9 | 47.1 / 47.0 | 30.3 / 30.3 | 30.3 / 30.2 | -0% / -0% |
| twitterescaped | 22.4 / 22.4 | 22.3 / 22.4 | 39.8 / 39.7 | 39.7 / 39.7 | 59.8 / 59.8 | 59.7 / 59.7 | 38.1 / 38.2 | 38.1 / 38.1 | -0% / -0% |
| github_events | 14.0 / 14.1 | 13.9 / 13.9 | 34.1 / 34.2 | 34.2 / 34.1 | 47.2 / 47.1 | 47.2 / 47.2 | 35.4 / 35.4 | 35.5 / 35.4 | -1% / -1% |
| update-center | 17.2 / 17.2 | 17.1 / 17.2 | 42.7 / 42.7 | 42.7 / 42.6 | 59.7 / 59.6 | 59.6 / 59.7 | 43.4 / 43.4 | 43.3 / 43.3 | -0% / +0% |
| apache_builds | 14.2 / 14.2 | 14.2 / 14.2 | 35.5 / 35.5 | 35.5 / 35.5 | 47.1 / 47.1 | 47.1 / 47.1 | 31.7 / 31.7 | 31.7 / 31.7 | +0% / -0% |
| random | 19.5 / 19.4 | 19.4 / 19.4 | 55.1 / 55.2 | 55.2 / 55.3 | 58.5 / 58.5 | 58.5 / 58.6 | 39.9 / 39.8 | 39.7 / 39.8 | -0% / +0% |
| instruments | 13.8 / 13.8 | 13.8 / 13.8 | 27.4 / 27.4 | 27.4 / 27.4 | 38.2 / 38.2 | 38.2 / 38.2 | 21.8 / 21.7 | 21.7 / 21.7 | -0% / -0% |
| numbers | 15.1 / 15.1 | 15.1 / 15.1 | 33.7 / 33.9 | 34.1 / 34.2 | 43.9 / 43.8 | 43.9 / 44.0 | 26.7 / 26.8 | 26.8 / 26.7 | -1% / -1% |
| mesh | 21.2 / 21.2 | 21.3 / 21.2 | 41.6 / 41.3 | 41.4 / 41.0 | 48.8 / 48.7 | 48.7 / 48.6 | 36.5 / 36.1 | 36.3 / 36.2 | +0% / -0% |
| mesh.pretty | 12.1 / 12.1 | 12.1 / 12.1 | 33.8 / 33.8 | 34.0 / 34.1 | 42.7 / 42.1 | 42.3 / 42.7 | 20.3 / 20.3 | 20.3 / 20.4 | -0% / +0% |
| marine_ik | 22.1 / 22.1 | 22.1 / 22.1 | 46.1 / 46.2 | 45.8 / 45.9 | 50.1 / 50.2 | 49.8 / 50.3 | 41.2 / 41.3 | 41.2 / 41.2 | +0% / +0% |
| semanticscholar-corpus | 21.0 / 21.0 | 21.0 / 21.0 | 48.0 / 48.1 | 48.1 / 48.1 | 58.6 / 58.6 | 58.6 / 58.7 | 53.7 / 53.7 | 53.8 / 53.8 | +0% / +0% |
| mixed-16m | 25.8 / 25.8 | 25.9 / 25.8 | 57.8 / 57.9 | 57.8 / 57.9 | 76.5 / 76.7 | 76.7 / 76.6 | 60.9 / 60.8 | 60.9 / 60.9 | +0% / +0% |
| mixed | 54.4 / 54.3 | 55.4 / 54.5 | 110.0 / 110.1 | 111.0 / 110.3 | 143.0 / 143.1 | 144.0 / 143.2 | 120.5 / 120.6 | 122.1 / 120.6 | +2% / +0% |

## Controls

The [first page](../v0.9-mac-json-streams/README.md#where-the-gsoc-result-comes-from) explains these builds.

- **GSoC:** Vela wins against all three. It uses 77% less CPU time than Blood, the fastest rival. Most of this lead comes from the way Vela computes the sum of the hashes. With the same hash code and a UTF-8 check on every pass, it uses 26% less than simdjson, then the closest rival.

| GSoC, CPU ms | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Public workload | 14.3 / 14.2 | 61.9 / 61.9 | 71.8 / 71.8 | 65.3 / 65.2 | win, 77% less | win, 80% less | win, 78% less |
| 8 lanes | 14.2 / 14.2 | 26.1 / 26.1 | 33.1 / 33.1 | 25.0 / 25.0 | win, 46% less | win, 57% less | win, 43% less |
| `hash.s`, UTF-8 every pass | 14.7 / 14.7 | 21.7 / 21.7 | 29.0 / 29.0 | 19.9 / 19.9 | win, 32% less | win, 49% less | win, 26% less |
| Parse only, UTF-8 every pass | 9.9 / 9.9 | 13.7 / 13.6 | 19.5 / 19.5 | 13.8 / 13.9 | win, 27 to 28% less | win, 49% less | win, 28% less |

**Vela also parses this document faster.** With its UTF-8 check on every pass, it wins against every rival that uses the same hash and against every parse-only build. The closest is simdjson + `hash.s`, where Vela uses 26% less CPU time. The rest of its lead on the public workload comes from the hash.

What Vela costs if it checks UTF-8 in every pass, as the rivals do:

| Document, cycles in millions | Checked once | Checked every pass | Added |
| --- | ---: | ---: | ---: |
| GSoC | 57.1 / 57.1 | 59.2 / 59.3 | 4 / 4% |
| Canada | 47.5 / 47.4 | 49.2 / 49.2 | 4 / 4% |
| CITM | 38.5 / 38.5 | 40.7 / 40.7 | 6 / 6% |

All programs, median cycles in millions:

| Program | GSoC | Canada | CITM |
| --- | ---: | ---: | ---: |
| Vela | 57.1 / 57.1 | 47.5 / 47.4 | 38.5 / 38.5 |
| Vela, UTF-8 check every pass | 59.2 / 59.3 | 49.2 / 49.2 | 40.7 / 40.7 |
| Vela, `stream.vel` | 325.7 / 325.8 | 48.5 / 48.5 | 135.6 / 135.7 |
| Vela, parse only | 36.5 / 36.7 | 47.6 / 47.6 | 36.1 / 36.1 |
| Vela, parse only, UTF-8 check every pass | 39.8 / 39.9 | 49.1 / 49.1 | 38.9 / 39.0 |
| Blood | 249.9 / 250.2 | 118.8 / 118.4 | 95.7 / 95.6 |
| Rust | 289.8 / 290.2 | 280.3 / 281.8 | 123.8 / 123.6 |
| simdjson | 263.4 / 263.4 | 132.7 / 132.5 | 65.5 / 65.4 |
| Blood, 8 lanes | 105.5 / 105.5 | 118.1 / 118.7 | 95.9 / 95.9 |
| Rust, 8 lanes | 133.8 / 133.8 | 280.5 / 283.1 | 124.5 / 124.6 |
| simdjson, 8 lanes | 100.8 / 100.9 | 131.5 / 131.5 | 65.7 / 65.7 |
| Blood + `hash.s` | 87.7 / 87.6 | 118.0 / 118.3 | 102.1 / 102.1 |
| Rust + `hash.s` | 117.1 / 117.0 | 275.5 / 278.0 | 133.6 / 134.0 |
| simdjson + `hash.s` | 80.3 / 80.2 | 131.0 / 130.9 | 69.4 / 69.4 |
| Rust + `hash.s`, one check | 95.1 / 95.2 | 280.4 / 283.6 | 110.3 / 110.8 |
| simdjson + `hash.s`, one check | 79.2 / 79.1 | 128.9 / 128.9 | 66.6 / 66.6 |
| Rust, one check | 272.3 / 272.4 | 282.8 / 272.8 | 104.4 / 104.3 |
| simdjson, one check | 262.8 / 262.7 | 131.9 / 131.6 | 64.6 / 64.6 |
| Blood, parse only | 55.1 / 55.0 | 118.5 / 118.5 | 95.3 / 95.4 |
| Rust, parse only | 78.7 / 78.7 | 273.5 / 272.1 | 115.3 / 115.2 |
| simdjson, parse only | 55.7 / 55.9 | 132.3 / 132.8 | 59.3 / 59.4 |

## Long malformed documents

Before any time was measured, every program got 4 valid documents of one and two megabytes, which it had to answer correctly, and 100 malformed ones. Vela has to refuse all of those with its own message, or we publish nothing. The [first page](../v0.9-mac-json-streams/README.md#long-malformed-documents) describes them. A program is not finished if it needs more than 20 seconds.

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

The record filter and the transforms in this table are also built from the newer Vela. We did not measure their times again, so the pages of the [record filter](../v0.9-mac-json-filter/README.md) and the [transforms](../v0.9-mac-json-transforms/README.md) show the older Vela.

## Compilers

- **simdjson:** Homebrew's Clang, Homebrew clang version 22.1.8, with `-O3 -mcpu=native -flto -fuse-ld=lld -std=c++17 -DSIMDJSON_EXCEPTIONS=0`
- **Rust:** rustc 1.98.1 (48a229cea 2026-09-01), LLVM version: 22.1.8, with `RUSTFLAGS="-C target-cpu=native" --config profile.release.lto="fat"`
- **Blood:** blood 0.0.24 (store vintage #e480e909), with `BLOOD_CPU=apple-m4 --release --opt 3 --lto full`
- **Vela:** the Vela compiler at the revision above, which writes assembly. The JSON kernels are hand-written assembly. Apple's assembler, Apple clang version 21.0.0 (clang-2100.5.3.3), and Apple's linker finish the program. It contains no compiled C.

## Limits

- fseventsd, a macOS service, used 101% of one core while they ran. No run was stopped or repeated. [conditions.txt](conditions.txt) holds the readings before and after every run. The runs took place between 2027-01-02 09:17 and 2027-01-02 09:25 UTC on an Apple M4 Pro (10 performance and 4 efficiency cores) with macOS 27.2.1, with blood 0.0.24 (store vintage #e480e909), rustc 1.98.1 and simdjson v5.4.1. The one-minute load average ranged from 2.3 to 3.4.
- The two sets ran at different times of the day, so a difference between them can also come from the Mac. The verdicts only compare programs that ran in the same turns.
- The two runs of a group followed each other directly, so they show repeatability only.
- The programs ran one after the other without a pause. We recomputed the clock speed from the cycles and the CPU time of every sample. Its median was 4.03 to 4.04 GHz for every program, and the slowest single sample ran at 3.61 GHz.
- Before the first turn of a run, every program ran at least once on each file without being counted.
- We did not measure branch misses. macOS gives these counters only to privileged tools.

## Files

`small`, `values`, `numbers`, `extended` and `controls` each have a file for run one and run two, such as [small-one.json](small-one.json). [one.json](one.json) and [two.json](two.json) hold the public files. They contain every sample with its order, load and start, the tool versions and the hashes of inputs and programs. [broken.json](broken.json) holds what every program did with the malformed documents.

Check this page against the samples with `python3 -B bench/homepage/streams/short.py bench/results/v0.9-mac-json-short --check`. [rerun.py](../../homepage/streams/rerun.py) builds the programs and runs all groups.
