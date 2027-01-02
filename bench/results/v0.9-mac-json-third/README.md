# JSON on Apple Silicon, third official runs

We measured short documents, single values, the record filter and the transforms again with a newer Vela. Since our [second runs](../v0.9-mac-json-short/README.md), its UTF-8 check got a shorter way for texts of up to 18 bytes, and its JSON kernel now reads single values and checks the UTF-8 of short documents itself. The pages of the [record filter](../v0.9-mac-json-filter/README.md) and the [transforms](../v0.9-mac-json-transforms/README.md) still show the Vela of the first runs, so their new results are here. The builds of Blood, Rust and simdjson, the documents, the 3% margin and the Mac are the same as before.

These runs use Vela at `a1dc84c`. The record filter and the transforms were published at `be71a81`, and everything else at `bb4196c`. The published results stay as they are, and this page shows both. **A faster Vela is not a win.** A win needs a rival that is slower in the same runs.

## Every comparison

- **Small documents:** Vela loses 16 and wins 11 of 27 comparisons. In the published runs, it lost 17, had no clear lead in 2 and won 8 of 27.
  - Loses to Blood: `[]` (4.28× / 4.31×), `[0.1]` (3.49× / 3.37×), `[6.02214076e23]` (4.06× / 4.04×), Two coordinates (2.57× / 2.57×) and Chat message (1.47× / 1.48×)
  - Loses to Rust: `[]` (9.01× / 9.07×), `[0.1]` (4.18× / 4.04×), `[6.02214076e23]` (3.74× / 3.65×), Two coordinates (1.86× / 1.82×) and 8 decimals (1.08× / 1.07×)
  - Loses to simdjson: `[]` (2.45× / 2.46×), `[0.1]` (2.37× / 2.29×), `[6.02214076e23]` (2.77× / 2.77×), Two coordinates (2.33× / 2.34×), 8 decimals (1.21× / 1.22×) and Chat message (1.71× / 1.72×)
- **Single values:** Vela loses 12 of 12 comparisons. In the published runs, it lost 12 of 12.
  - Loses to Blood: `true` (6.59× / 6.60×), `48213` (4.48× / 4.48×), `0.1` (5.39× / 5.50×) and `"ok"` (6.15× / 6.14×)
  - Loses to Rust: `true` (11.9× / 11.9×), `48213` (6.24× / 6.25×), `0.1` (6.22× / 6.34×) and `"ok"` (5.03× / 5.01×)
  - Loses to simdjson: `true` (3.82× / 3.80×), `48213` (1.54× / 1.54×), `0.1` (2.13× / 2.17×) and `"ok"` (3.26× / 3.26×)
- **Record filter:** Vela has no clear lead in 2 and wins 26 of 28 comparisons. In the published runs, it had no clear lead in 2 and won 26 of 28.
  - No clear lead over Rust: `mixed` (1.02× / 1.02×)
  - No clear lead over Rust with LTO: `mixed` (1.04× / 1.02×)
- **Transforms:** Vela wins 41 of 41 comparisons. In the published runs, it won 41 of 41.
- **Transforms, programs that check less:** Vela loses 3 and has no clear lead in 1 of 4 comparisons. In the published runs, it lost 3 and had no clear lead in 1 of 4.
  - Loses to `simdjson::minify`: minify records (3.66× / 3.65×), minify irregular (7.41× / 7.42×) and minify citm_catalog (2.74× / 2.75×)
  - No clear lead over simdjson On-Demand: filter records (1.01× / 1.01×)
- **Transforms with a UTF-8 check in every pass:** Vela loses 4 and wins 17 of 21 comparisons. In the published runs, it lost 4 and won 17 of 21.
  - Loses to simdjson On-Demand: filter records (1.06× / 1.06×)
  - Loses to `simdjson::minify`: minify records (3.97× / 3.95×), minify irregular (7.45× / 7.53×) and minify citm_catalog (2.87× / 2.87×)
- **Public files:** Vela wins 9 of 9 comparisons. In the published runs, it won 9 of 9.
- **Number files:** Vela wins 12 of 12 comparisons. In the published runs, it won 12 of 12.

The rivals are the same programs as before. Their CPU time differs between the two sets by 0.2% in the median and by at most 3.0%. That is how much the Mac alone can change a time.

Verdicts that differ from the published runs:

- **Worse:** none
- **Better:**
  - Small documents against Blood: 8 decimals (from loss to win)
  - Small documents against Rust: Chat message (from no clear lead to win)
  - Small documents against simdjson: Order (from no clear lead to win)

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

## Rules

We wrote these rules, the text of this page and its generator on 2 January 2027, before the first of these runs.

- Each group has two separate runs, and both count. A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs. The same margin against Vela is a loss. Everything else is inconclusive.
- "Repeatable" means a paired sign test at 5%, divided by the number of comparisons in the group. The groups are the same as in the published runs.
- **The record filter has 30 turns, and not 24 as before.** Its five programs come first equally often, and equally often right after each other one, only with a multiple of ten. In one run, a program now has to be ahead in 24 of 30 turns, and before in 20 of 24. So a lead that is steady in fewer of the turns can now count, for Vela and against it. The 3% margin is the same. This matters most for the row `mixed`: in the published runs, Rust with LTO was about 3% ahead there, and only one of the two runs counted as a loss.
- **The transforms have complete orders, and not 20 turns in an uneven order as before.** These are 30 turns for the quote rows, 24 for the filter and 28 for the whitespace. A program has to be ahead in 25, 21 or 23 of them, and before in 18 of 20.
- The small documents and the single values have 30 turns and the public and number files 24, as in the second runs.
- A second build of the Vela transforms checks the UTF-8 of the whole document in every pass. It takes part in the filter and the whitespace rows, in the same turns. It has its own line at the top and replaces no result.
- simdjson On-Demand and `simdjson::minify` check less of a document than Vela. They decide no row, and their results stand at the top all the same.
- Every row stays on this page, whatever the result. A run that stops early starts again from the beginning, and the page says so. A finished run is never repeated.
- If time runs out, the number files are left out first and then the public files. The results play no part in that.

## Small documents

Each sample is the difference between a process with many passes over one document and one with a single pass, divided by the passes. Vela checks UTF-8 in every pass, like its rivals.

| Document | vs Blood, second runs | vs Blood, now | vs Rust, second runs | vs Rust, now | vs simdjson, second runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `[]`, 2 bytes | loss, 6.23× / 6.17× | loss, 4.28× / 4.31× | loss, 13.1× / 12.9× | loss, 9.01× / 9.07× | loss, 3.56× / 3.51× | loss, 2.45× / 2.46× |
| `[0.1]`, 5 bytes | loss, 5.16× / 5.18× | loss, 3.49× / 3.37× | loss, 6.14× / 6.18× | loss, 4.18× / 4.04× | loss, 3.49× / 3.49× | loss, 2.37× / 2.29× |
| `[6.02214076e23]`, 15 bytes | loss, 6.47× / 6.54× | loss, 4.06× / 4.04× | loss, 5.68× / 6.00× | loss, 3.74× / 3.65× | loss, 4.41× / 4.46× | loss, 2.77× / 2.77× |
| Two coordinates, 33 bytes | loss, 3.02× / 3.03× | loss, 2.57× / 2.57× | loss, 2.17× / 2.17× | loss, 1.86× / 1.82× | loss, 2.75× / 2.75× | loss, 2.33× / 2.34× |
| 8 decimals, 61 bytes | loss, 1.05× / 1.05× | win, 7% less | loss, 1.21× / 1.22× | loss, 1.08× / 1.07× | loss, 1.36× / 1.36× | loss, 1.21× / 1.22× |
| Chat message, 149 bytes | loss, 1.58× / 1.58× | loss, 1.47× / 1.48× | inconclusive, 1.02× / 1.03× | win, 4% less | loss, 1.84× / 1.84× | loss, 1.71× / 1.72× |
| Order, 602 bytes | win, 22% less | win, 25% less | win, 37% less | win, 40% less | inconclusive, 0.98× / 0.98× | win, 5% less |
| Decimals, 793 bytes | win, 32% less | win, 34% less | win, 49% less | win, 50% less | win, 28% less | win, 29% less |
| Decimals, 3,193 bytes | win, 37% less | win, 38 to 39% less | win, 54% less | win, 55% less | win, 34% less | win, 35% less |

Medians of the CPU time in ns, for run one and run two of each set:

| Document | Vela, second runs | Vela, now | Blood, second runs | Blood, now | Rust, second runs | Rust, now | simdjson, second runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `[]`, 2 bytes | 41.9 / 41.5 | 28.9 / 29.0 | 6.7 / 6.7 | 6.7 / 6.7 | 3.2 / 3.2 | 3.2 / 3.2 | 11.8 / 11.8 | 11.8 / 11.8 | -31% / -30% |
| `[0.1]`, 5 bytes | 60.9 / 61.0 | 41.3 / 39.9 | 11.8 / 11.8 | 11.8 / 11.8 | 9.9 / 9.9 | 9.9 / 9.9 | 17.5 / 17.5 | 17.4 / 17.4 | -32% / -35% |
| `[6.02214076e23]`, 15 bytes | 83.0 / 83.9 | 52.0 / 51.8 | 12.8 / 12.8 | 12.8 / 12.8 | 14.6 / 14.0 | 13.9 / 14.2 | 18.8 / 18.8 | 18.7 / 18.7 | -37% / -38% |
| Two coordinates, 33 bytes | 82.3 / 82.4 | 69.7 / 69.8 | 27.2 / 27.2 | 27.1 / 27.2 | 37.9 / 38.0 | 37.4 / 38.4 | 29.9 / 30.0 | 29.9 / 29.8 | -15% / -15% |
| 8 decimals, 61 bytes | 81.0 / 81.1 | 71.8 / 71.9 | 77.1 / 77.2 | 77.1 / 77.0 | 66.9 / 66.4 | 66.5 / 67.2 | 59.6 / 59.5 | 59.2 / 59.0 | -11% / -11% |
| Chat message, 149 bytes | 255.9 / 256.0 | 238.9 / 239.5 | 162.4 / 161.9 | 162.3 / 161.6 | 252.0 / 249.2 | 249.5 / 250.4 | 139.3 / 139.3 | 139.6 / 138.9 | -7% / -6% |
| Order, 602 bytes | 469.9 / 470.0 | 452.3 / 451.7 | 606.1 / 604.3 | 604.0 / 604.4 | 745.6 / 749.5 | 750.3 / 747.7 | 479.7 / 477.7 | 477.2 / 475.3 | -4% / -4% |
| Decimals, 793 bytes | 413.7 / 413.7 | 404.1 / 404.9 | 608.8 / 608.5 | 607.9 / 612.7 | 804.5 / 806.3 | 804.1 / 805.8 | 574.0 / 574.0 | 573.0 / 573.4 | -2% / -2% |
| Decimals, 3,193 bytes | 1483.0 / 1481.9 | 1451.8 / 1452.1 | 2360.8 / 2339.8 | 2366.9 / 2351.2 | 3226.7 / 3247.3 | 3235.5 / 3226.7 | 2252.7 / 2252.0 | 2247.8 / 2246.9 | -2% / -2% |

The last column compares two versions of Vela and says nothing about the rivals.

## Single values

| Document | vs Blood, second runs | vs Blood, now | vs Rust, second runs | vs Rust, now | vs simdjson, second runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `true` | loss, 19.3× / 19.5× | loss, 6.59× / 6.60× | loss, 34.8× / 35.2× | loss, 11.9× / 11.9× | loss, 11.2× / 11.3× | loss, 3.82× / 3.80× |
| `48213` | loss, 13.1× / 13.1× | loss, 4.48× / 4.48× | loss, 18.3× / 18.3× | loss, 6.24× / 6.25× | loss, 4.46× / 4.52× | loss, 1.54× / 1.54× |
| `0.1` | loss, 12.2× / 12.2× | loss, 5.39× / 5.50× | loss, 14× / 14.1× | loss, 6.22× / 6.34× | loss, 4.81× / 4.82× | loss, 2.13× / 2.17× |
| `"ok"` | loss, 16.3× / 16.4× | loss, 6.15× / 6.14× | loss, 13.3× / 13.4× | loss, 5.03× / 5.01× | loss, 8.64× / 8.70× | loss, 3.26× / 3.26× |

Medians of the CPU time in ns, for run one and run two of each set:

| Document | Vela, second runs | Vela, now | Blood, second runs | Blood, now | Rust, second runs | Rust, now | simdjson, second runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `true` | 85.8 / 86.8 | 29.2 / 29.2 | 4.4 / 4.4 | 4.4 / 4.4 | 2.5 / 2.5 | 2.5 / 2.5 | 7.6 / 7.7 | 7.6 / 7.7 | -66% / -66% |
| `48213` | 90.2 / 90.6 | 30.8 / 30.9 | 6.9 / 6.9 | 6.9 / 6.9 | 4.9 / 4.9 | 4.9 / 4.9 | 20.2 / 20.1 | 20.0 / 20.0 | -66% / -66% |
| `0.1` | 90.2 / 90.3 | 39.8 / 40.6 | 7.4 / 7.4 | 7.4 / 7.4 | 6.4 / 6.4 | 6.4 / 6.4 | 18.7 / 18.7 | 18.7 / 18.7 | -56% / -55% |
| `"ok"` | 104.4 / 105.0 | 39.4 / 39.3 | 6.4 / 6.4 | 6.4 / 6.4 | 7.8 / 7.8 | 7.8 / 7.8 | 12.1 / 12.1 | 12.1 / 12.1 | -62% / -63% |

In the same turns, the small program of the second runs took:

| Value, CPU ns | Vela of the second runs | Vela now | Vela against itself |
| --- | ---: | ---: | ---: |
| `true` | 85.6 / 87.0 | 29.2 / 29.2 | -66% / -66% |
| `48213` | 90.5 / 91.1 | 30.8 / 30.9 | -66% / -66% |
| `0.1` | 91.1 / 90.1 | 39.8 / 40.6 | -56% / -55% |
| `"ok"` | 104.3 / 103.5 | 39.4 / 39.3 | -62% / -62% |

## Record filter

Each program reads an array of records and prints the `id` of every record with a `status` of at least 500. The [first page](../v0.9-mac-json-filter/README.md) describes the documents and the programs. This suite has no simdjson program.

| Work | Program | CPU ms, published | CPU ms, now | Vela against it, published | Vela against it, now |
| --- | ---: | ---: | ---: | ---: | ---: |
| `array` | **Vela** | 6.6 / 6.7 | 6.6 / 6.7 |  | -1% / +0% itself |
|  | Rust | 10.8 / 10.8 | 10.7 / 10.9 | win, 38% less | win, 38 to 39% less |
|  | Rust with LTO | 10.8 / 10.7 | 10.8 / 10.8 | win, 38% less | win, 38 to 39% less |
|  | Blood | 15.2 / 15.2 | 15.2 / 15.2 | win, 56% less | win, 56 to 57% less |
|  | Blood with LTO | 15.4 / 15.3 | 15.4 / 15.4 | win, 57% less | win, 57% less |
| `spaced` | **Vela** | 7.0 / 7.0 | 7.0 / 7.0 |  | +0% / -0% itself |
|  | Rust | 11.5 / 11.5 | 11.6 / 11.7 | win, 39 to 40% less | win, 40% less |
|  | Rust with LTO | 11.6 / 11.5 | 11.5 / 11.6 | win, 39 to 40% less | win, 39 to 40% less |
|  | Blood | 15.6 / 15.7 | 15.6 / 15.7 | win, 55% less | win, 55 to 56% less |
|  | Blood with LTO | 15.8 / 15.8 | 15.7 / 15.8 | win, 56% less | win, 56% less |
| `pretty` | **Vela** | 7.8 / 7.9 | 7.8 / 7.9 |  | -0% / -0% itself |
|  | Rust | 13.1 / 13.1 | 13.1 / 13.2 | win, 40% less | win, 40% less |
|  | Rust with LTO | 13.0 / 13.1 | 13.1 / 13.3 | win, 40% less | win, 40 to 41% less |
|  | Blood | 22.5 / 22.5 | 22.6 / 22.5 | win, 65% less | win, 65% less |
|  | Blood with LTO | 22.7 / 22.7 | 22.7 / 22.7 | win, 65% less | win, 65 to 66% less |
| `nested` | **Vela** | 11.6 / 11.5 | 11.6 / 11.6 |  | -0% / +0% itself |
|  | Rust | 14.7 / 14.8 | 14.7 / 14.7 | win, 21 to 22% less | win, 21% less |
|  | Rust with LTO | 14.6 / 14.6 | 14.6 / 14.6 | win, 20 to 21% less | win, 21% less |
|  | Blood | 22.2 / 22.2 | 22.2 / 22.2 | win, 48% less | win, 48% less |
|  | Blood with LTO | 22.3 / 22.3 | 22.3 / 22.3 | win, 48% less | win, 48% less |
| `optional` | **Vela** | 8.4 / 8.4 | 8.4 / 8.4 |  | -0% / -0% itself |
|  | Rust | 10.2 / 10.3 | 10.2 / 10.3 | win, 18% less | win, 18% less |
|  | Rust with LTO | 10.2 / 10.2 | 10.2 / 10.3 | win, 17 to 18% less | win, 18% less |
|  | Blood | 14.6 / 14.6 | 14.7 / 14.8 | win, 43% less | win, 43% less |
|  | Blood with LTO | 14.9 / 14.8 | 14.8 / 14.9 | win, 43% less | win, 43 to 44% less |
| `shuffled` | **Vela** | 9.1 / 9.1 | 9.2 / 9.2 |  | +1% / +1% itself |
|  | Rust | 16.4 / 16.6 | 16.4 / 16.5 | win, 44 to 45% less | win, 44% less |
|  | Rust with LTO | 16.2 / 16.2 | 16.4 / 16.3 | win, 44% less | win, 43 to 44% less |
|  | Blood | 21.1 / 21.1 | 21.1 / 21.1 | win, 57% less | win, 56 to 57% less |
|  | Blood with LTO | 21.2 / 21.2 | 21.3 / 21.3 | win, 57% less | win, 57% less |
| `mixed` | **Vela** | 7.6 / 7.6 | 7.6 / 7.6 |  | +0% / +0% itself |
|  | Rust | 7.4 / 7.5 | 7.4 / 7.4 | inconclusive, 1.02× / 1.01× | inconclusive, 1.02× / 1.02× |
|  | Rust with LTO | 7.3 / 7.4 | 7.3 / 7.4 | inconclusive, 1.03× / 1.03×, loss in run one | inconclusive, 1.04× / 1.02×, loss in run one |
|  | Blood | 12.5 / 12.5 | 12.5 / 12.5 | win, 39% less | win, 39% less |
|  | Blood with LTO | 12.7 / 12.7 | 12.7 / 12.7 | win, 40% less | win, 40% less |

- **Vela** validates the whole document and checks its UTF-8. It rejects all 10 of our malformed documents.
- **The Rust port only finds where values end.** It never checks UTF-8. It accepts 6 of our 10 malformed documents: the number `1-2e+`, the number `01`, the number `1.`, the escape `\q`, the escape `\u12x4` and invalid UTF-8.
- **Blood** reads every record with its own parser. It accepts 3 of our 10 malformed documents: the number `01`, the number `1.` and invalid UTF-8.

Losses to a program that checks less still count as losses.

## Transforms

The programs quote lines of text, filter records and remove whitespace. The [first page](../v0.9-mac-json-transforms/README.md) describes the work and names what each program leaves out. Vela and Rust check UTF-8 once, when they read a file, and these times leave that out. The last column shows Vela with that check in every pass.

| Work | Program | CPU ms, published | CPU ms, now | Vela against it, published | Vela against it, now | With a UTF-8 check in every pass |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| quote ascii | **Vela** | 0.22 / 0.22 | 0.22 / 0.22 |  | +2% / +0% itself |  |
|  | Rust | 1.27 / 1.27 | 1.27 / 1.27 | win, 83% less | win, 83% less |  |
|  | Blood | 0.49 / 0.49 | 0.49 / 0.49 | win, 56% less | win, 55 to 56% less |  |
|  | simdjson | 0.28 / 0.28 | 0.28 / 0.28 | win, 22 to 23% less | win, 22% less |  |
|  | simdjson, one by one | 0.32 / 0.32 | 0.31 / 0.32 | win, 32% less | win, 29 to 31% less |  |
| quote escapes | **Vela** | 0.85 / 0.85 | 0.85 / 0.85 |  | +0% / -0% itself |  |
|  | Rust | 7.26 / 7.27 | 7.27 / 7.30 | win, 88% less | win, 88% less |  |
|  | Blood | 14.64 / 14.59 | 14.59 / 14.62 | win, 94% less | win, 94% less |  |
|  | simdjson | 7.53 / 7.55 | 7.54 / 7.55 | win, 89% less | win, 89% less |  |
|  | simdjson, one by one | 7.58 / 7.57 | 7.58 / 7.60 | win, 89% less | win, 89% less |  |
| quote unicode | **Vela** | 0.21 / 0.21 | 0.21 / 0.21 |  | +1% / +1% itself |  |
|  | Rust | 1.25 / 1.25 | 1.25 / 1.26 | win, 83% less | win, 83% less |  |
|  | Blood | 0.49 / 0.49 | 0.49 / 0.48 | win, 56% less | win, 56% less |  |
|  | simdjson | 0.27 / 0.28 | 0.27 / 0.27 | win, 21 to 23% less | win, 19 to 20% less |  |
|  | simdjson, one by one | 0.32 / 0.31 | 0.31 / 0.31 | win, 32 to 33% less | win, 30 to 31% less |  |
| quote short | **Vela** | 0.75 / 0.75 | 0.75 / 0.74 |  | -0% / -1% itself |  |
|  | Rust | 2.00 / 2.00 | 2.01 / 2.01 | win, 62% less | win, 63% less |  |
|  | Blood | 1.81 / 1.82 | 1.81 / 1.80 | win, 59% less | win, 59% less |  |
|  | simdjson | 1.06 / 1.06 | 1.06 / 1.06 | win, 29% less | win, 29 to 30% less |  |
|  | simdjson, one by one | 1.40 / 1.40 | 1.41 / 1.41 | win, 46% less | win, 47% less |  |
| quote mixed | **Vela** | 0.61 / 0.61 | 0.62 / 0.61 |  | +2% / +1% itself |  |
|  | Rust | 1.65 / 1.65 | 1.66 / 1.65 | win, 63% less | win, 63% less |  |
|  | Blood | 1.63 / 1.63 | 1.62 / 1.62 | win, 63% less | win, 62% less |  |
|  | simdjson | 0.99 / 0.97 | 1.00 / 0.97 | win, 37 to 39% less | win, 37 to 38% less |  |
|  | simdjson, one by one | 1.02 / 1.04 | 1.05 / 1.04 | win, 41 to 42% less | win, 41% less |  |
| quote long | **Vela** | 0.07 / 0.07 | 0.07 / 0.07 |  | -0% / +0% itself |  |
|  | Rust | 1.03 / 1.03 | 1.03 / 1.04 | win, 93% less | win, 93% less |  |
|  | Blood | 0.14 / 0.14 | 0.14 / 0.14 | win, 51% less | win, 51% less |  |
|  | simdjson | 0.11 / 0.11 | 0.11 / 0.11 | win, 35 to 36% less | win, 35% less |  |
|  | simdjson, one by one | 0.21 / 0.19 | 0.19 / 0.20 | win, 64 to 67% less | win, 65% less |  |
| filter records | **Vela** | 2.27 / 2.27 | 2.27 / 2.27 |  | +0% / +0% itself |  |
|  | Rust, raw | 7.39 / 7.41 | 7.39 / 7.38 | win, 69% less | win, 69% less | win, 68% less |
|  | Rust, typed | 7.61 / 7.54 | 7.49 / 7.64 | win, 70% less | win, 70% less | win, 68 to 69% less |
|  | Blood, raw | 5.72 / 5.72 | 5.73 / 5.72 | win, 60% less | win, 60% less | win, 58% less |
|  | Blood, typed | 9.74 / 9.68 | 9.72 / 9.78 | win, 77% less | win, 77% less | win, 75 to 76% less |
|  | simdjson DOM | 3.68 / 3.68 | 3.68 / 3.68 | win, 38% less | win, 38% less | win, 35% less |
|  | simdjson On-Demand | 2.25 / 2.25 | 2.25 / 2.25 | inconclusive, 1.01× / 1.01× | inconclusive, 1.01× / 1.01× | loss, 1.06× / 1.06× |
| minify records | **Vela** | 2.12 / 2.13 | 2.13 / 2.13 |  | +0% / -0% itself |  |
|  | Rust | 10.34 / 10.35 | 10.36 / 10.39 | win, 79% less | win, 79 to 80% less | win, 78% less |
|  | Blood document | 6.80 / 6.79 | 6.80 / 6.78 | win, 69% less | win, 69% less | win, 66% less |
|  | Blood Pull | 9.30 / 9.30 | 9.31 / 9.32 | win, 77% less | win, 77% less | win, 75% less |
|  | simdjson | 3.98 / 3.96 | 3.98 / 3.96 | win, 46 to 47% less | win, 46 to 47% less | win, 42% less |
|  | `simdjson::minify` | 0.58 / 0.58 | 0.58 / 0.58 | loss, 3.63× / 3.65× | loss, 3.66× / 3.65× | loss, 3.97× / 3.95× |
| minify irregular | **Vela** | 2.24 / 2.24 | 2.23 / 2.24 |  | -0% / -0% itself |  |
|  | Rust | 7.62 / 7.63 | 7.68 / 7.67 | win, 71% less | win, 71% less | win, 70 to 71% less |
|  | Blood document | 6.77 / 6.80 | 6.78 / 6.81 | win, 67% less | win, 67% less | win, 67% less |
|  | Blood Pull | 6.49 / 6.49 | 6.45 / 6.48 | win, 65 to 66% less | win, 65% less | win, 65% less |
|  | simdjson | 3.67 / 3.68 | 3.67 / 3.67 | win, 39% less | win, 39% less | win, 38 to 39% less |
|  | `simdjson::minify` | 0.30 / 0.30 | 0.30 / 0.30 | loss, 7.42× / 7.42× | loss, 7.41× / 7.42× | loss, 7.45× / 7.53× |
| minify citm_catalog | **Vela** | 0.32 / 0.32 | 0.32 / 0.32 |  | -1% / -0% itself |  |
|  | Rust | 1.00 / 1.00 | 1.00 / 1.00 | win, 67 to 68% less | win, 68% less | win, 66% less |
|  | Blood document | 0.49 / 0.49 | 0.49 / 0.49 | win, 34% less | win, 34 to 35% less | win, 31 to 32% less |
|  | Blood Pull | 0.80 / 0.80 | 0.80 / 0.80 | win, 59 to 60% less | win, 60% less | win, 58% less |
|  | simdjson | 0.45 / 0.45 | 0.45 / 0.44 | win, 27% less | win, 27 to 28% less | win, 24% less |
|  | `simdjson::minify` | 0.12 / 0.12 | 0.12 / 0.12 | loss, 2.77× / 2.76× | loss, 2.74× / 2.75× | loss, 2.87× / 2.87× |

The check in every pass changes Vela's CPU time by +5% / +5% for filter records, +8% / +8% for minify records, +0% / +2% for minify irregular and +5% / +4% for minify citm_catalog.

- **Filter records:** Vela, Rust raw, Rust typed, Blood raw, Blood typed and simdjson DOM refuse all 10. simdjson On-Demand accepts 5 of our 10 malformed documents: the number `1-2e+`, the number `01`, the number `1.`, the escape `\q` and the escape `\u12x4`.
- **Remove whitespace:** Vela, Rust, Blood Pull and simdjson refuse all 10. Blood's document reader accepts 1 of our 10 malformed documents: invalid UTF-8. `simdjson::minify` accepts all 10 of our malformed documents.

## Public files

| Document | vs Blood, second runs | vs Blood, now | vs Rust, second runs | vs Rust, now | vs simdjson, second runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GSoC | win, 77% less | win, 77% less | win, 80% less | win, 80% less | win, 78% less | win, 78% less |
| Canada | win, 60% less | win, 59 to 60% less | win, 83% less | win, 83% less | win, 64% less | win, 64% less |
| CITM | win, 60% less | win, 59 to 60% less | win, 69% less | win, 69% less | win, 41% less | win, 41% less |

Medians of the CPU time in ms, for run one and run two of each set:

| Document | Vela, second runs | Vela, now | Blood, second runs | Blood, now | Rust, second runs | Rust, now | simdjson, second runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GSoC | 14.3 / 14.2 | 14.2 / 14.2 | 61.9 / 61.9 | 62.0 / 62.0 | 71.8 / 71.8 | 71.9 / 71.9 | 65.3 / 65.2 | 65.3 / 65.4 | -1% / +0% |
| Canada | 11.8 / 11.8 | 11.8 / 11.9 | 29.6 / 29.5 | 29.6 / 29.3 | 69.7 / 69.8 | 69.7 / 68.9 | 32.9 / 32.8 | 32.9 / 33.0 | +0% / +1% |
| CITM | 9.6 / 9.6 | 9.6 / 9.6 | 23.7 / 23.7 | 23.8 / 23.7 | 30.7 / 30.5 | 30.7 / 31.0 | 16.2 / 16.3 | 16.3 / 16.3 | +0% / +0% |

## Number files

| Document | vs Blood, second runs | vs Blood, now | vs Rust, second runs | vs Rust, now | vs simdjson, second runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Doubles | win, 65% less | win, 65% less | win, 77% less | win, 77% less | win, 72% less | win, 72% less |
| Exponents | win, 33% less | win, 32 to 33% less | win, 69% less | win, 69% less | win, 41% less | win, 41% less |
| Science | win, 38 to 39% less | win, 38% less | win, 52% less | win, 52% less | win, 30% less | win, 30% less |
| Integers | win, 58% less | win, 57 to 58% less | win, 70% less | win, 70% less | win, 77% less | win, 77% less |

Medians of the CPU time in ms, for run one and run two of each set:

| Document | Vela, second runs | Vela, now | Blood, second runs | Blood, now | Rust, second runs | Rust, now | simdjson, second runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Doubles | 7.3 / 7.3 | 7.3 / 7.3 | 21.0 / 21.1 | 21.1 / 21.1 | 32.2 / 32.3 | 32.2 / 32.3 | 26.1 / 25.9 | 26.1 / 26.0 | +1% / +0% |
| Exponents | 11.1 / 11.1 | 11.1 / 11.1 | 16.5 / 16.5 | 16.5 / 16.5 | 35.8 / 35.8 | 35.8 / 35.8 | 18.8 / 18.7 | 18.8 / 18.8 | +0% / +0% |
| Science | 13.3 / 13.2 | 13.3 / 13.3 | 21.6 / 21.5 | 21.6 / 21.6 | 27.9 / 27.8 | 27.8 / 27.9 | 19.0 / 19.0 | 19.0 / 19.0 | +0% / +0% |
| Integers | 8.3 / 8.3 | 8.4 / 8.4 | 19.6 / 19.6 | 19.6 / 19.7 | 28.1 / 28.1 | 28.1 / 28.2 | 36.5 / 36.6 | 37.0 / 36.8 | +0% / +0% |

## Long malformed documents

Before any time was measured, every program got 4 valid documents of one and two megabytes, which it had to answer correctly, and 100 malformed ones. Vela has to refuse all of those with its own message, or we publish nothing. The [first stream page](../v0.9-mac-json-streams/README.md#long-malformed-documents) describes them. A program is not finished if it needs more than 20 seconds.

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

## Compilers

- **simdjson:** Homebrew's Clang, Homebrew clang version 22.1.8, with `-O3 -mcpu=native -flto -fuse-ld=lld -std=c++17 -DSIMDJSON_EXCEPTIONS=0`
- **Rust:** rustc 1.98.1 (48a229cea 2026-09-01), LLVM version: 22.1.8, with `RUSTFLAGS="-C target-cpu=native" --config profile.release.lto="fat"`
- **Blood:** blood 0.0.24 (store vintage #e480e909), with `BLOOD_CPU=apple-m4 --release --opt 3 --lto full`
- **Vela:** the Vela compiler at the revision above, which writes assembly. The JSON kernels are hand-written assembly. Apple's assembler, Apple clang version 21.0.0 (clang-2100.5.3.3), and Apple's linker finish the program. It contains no compiled C.

The rivals of the record filter and the transforms have the settings that their pages name.

## Limits

- fseventsd, a macOS service, used 101% of one core while they ran. No run was stopped or repeated. [conditions.txt](conditions.txt) holds the readings before and after every run. The runs took place between 2027-01-02 12:15 and 2027-01-02 12:20 UTC on an Apple M4 Pro (10 performance and 4 efficiency cores) with macOS 27.2.1, with blood 0.0.24 (store vintage #e480e909), rustc 1.98.1 and simdjson v5.4.1. The one-minute load average ranged from 2.1 to 3.7.
- The published runs took place at other times, so a difference between two sets can also come from the Mac. The verdicts only compare programs that ran in the same turns.
- The two runs of a group followed each other directly, so they show repeatability only.
- The programs ran one after the other without a pause. We recomputed the clock speed from the cycles and the CPU time of every sample. Its median was 4.03 to 4.05 GHz for every program, and the slowest single sample ran at 3.50 GHz.
- Before its first counted turn, every program ran at least once on each file without being counted.
- We added this point after the runs: on `48213`, `0.1` and `[0.1]`, Vela ran at two speeds. In 5 to 11 of the 30 turns of a run, its process needed 20 to 31% more cycles for the same instructions. The medians show the faster state. Rust did the same on `[6.02214076e23]` and the two coordinates, with 11 to 20% more cycles in 3 to 7 turns. We do not know the cause.
- We did not repeat the larger documents or the controls of the stream programs. The [second runs](../v0.9-mac-json-short/README.md#more-documents) have the latest ones.
- We did not measure branch misses. macOS gives these counters only to privileged tools.

## Files

`small`, `values`, `filter`, `transforms` and `numbers` each have a file for run one and run two, such as [small-one.json](small-one.json). The public files are in `one.json` and `two.json`. They contain every sample with its order, load and start and the hashes of inputs and programs. [broken.json](broken.json) and [malformed.json](malformed.json) hold what every program did with the malformed documents.

Check this page against the samples with `python3 -B bench/homepage/streams/third.py bench/results/v0.9-mac-json-third --check`. [rerun.py](../../homepage/streams/rerun.py) builds the programs and runs all groups.
