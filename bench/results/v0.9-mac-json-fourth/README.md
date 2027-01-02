# JSON on Apple Silicon, fourth official runs

We measured a newer Vela against Blood, Rust and simdjson again. Since our [third runs](../v0.9-mac-json-third/README.md), this has changed in Vela:

- **Numbers in short documents:** The JSON kernel no longer waits for the calculated position of a number at the start of a document. This wait was the cause of the two speeds that Vela showed in the [third runs](../v0.9-mac-json-third/README.md#limits). The section [Two speeds](#two-speeds) shows whether they are gone. Rust showed two speeds as well, and we do not know why.
- **Hash of keys and strings:** Up to seven strings have a loop of their own. For more short strings, Vela only computes as many groups of 16 as there are, and before it always computed four. It also builds its tables in fewer steps after each other.
- **Record filter:** We changed the Vela program itself. [Its section](#record-filter) says how.

These runs use Vela at `5f321be`, and the third ones used `a1dc84c`. The builds of Blood, Rust and simdjson, the documents, the number of turns, their order, the 3% margin and the Mac are the same. The published results stay as they are, and this page shows both. **A faster Vela is not a win.** A win needs a rival that is slower in the same runs.

## Every comparison

- **Small documents:** Vela loses 14 and wins 13 of 27 comparisons. In the published runs, it lost 16 and won 11 of 27.
  - Loses to Blood: `[]` (4.40× / 4.40×), `[0.1]` (3.34× / 3.36×), `[6.02214076e23]` (3.90× / 3.89×) and Two coordinates (2.16× / 2.17×)
  - Loses to Rust: `[]` (9.29× / 9.26×), `[0.1]` (3.99× / 3.98×), `[6.02214076e23]` (3.59× / 3.55×), Two coordinates (1.55× / 1.57×) and 8 decimals (1.06× / 1.07×)
  - Loses to simdjson: `[]` (2.54× / 2.55×), `[0.1]` (2.26× / 2.28×), `[6.02214076e23]` (2.66× / 2.65×), Two coordinates (1.98× / 1.99×) and 8 decimals (1.21× / 1.21×)
- **Single values:** Vela loses 12 of 12 comparisons. In the published runs, it lost 12 of 12.
  - Loses to Blood: `true` (6.70× / 6.66×), `48213` (5.65× / 5.65×), `0.1` (5.39× / 5.39×) and `"ok"` (6.38× / 6.36×)
  - Loses to Rust: `true` (12.1× / 12×), `48213` (7.87× / 7.88×), `0.1` (6.21× / 6.21×) and `"ok"` (5.19× / 5.19×)
  - Loses to simdjson: `true` (3.93× / 3.93×), `48213` (1.94× / 1.94×), `0.1` (2.13× / 2.13×) and `"ok"` (3.45× / 3.43×)
- **Record filter:** Vela wins 28 of 28 comparisons. In the published runs, it had no clear lead in 2 and won 26 of 28.
- **Public files:** Vela wins 9 of 9 comparisons. In the published runs, it won 9 of 9.
- **Number files:** Vela wins 12 of 12 comparisons. In the published runs, it won 12 of 12.

The rivals are the same programs as before. Their CPU time differs between the two sets by 0.5% in the median and by at most 1.9%. That is how much the Mac alone can change a time.

**Added after the runs:** This limit does not hold for Vela. The unchanged Vela program of the third runs differs by up to 27%, and we do not know why. [Two speeds](#two-speeds) has the details.

Verdicts that differ from the published runs, which are the third ones here:

- **Worse:** none
- **Better:**
  - Small documents against Blood: Chat message (from loss to win)
  - Small documents against simdjson: Chat message (from loss to win)
  - Record filter against Rust: `mixed` (from no clear lead to win)
  - Record filter against Rust with LTO: `mixed` (from no clear lead to win)

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

## Not in these runs

We left these out to keep the runs short, and chose that before the first one.

- **Transforms:** The [third runs](../v0.9-mac-json-third/README.md#transforms) have the latest results. Their Vela program has changed as well, because it shares code with the others. So the results of the third runs are those of an older program.
- **Larger documents:** The [second runs](../v0.9-mac-json-short/README.md#more-documents) have the latest results, with an older Vela.
- **Controls of the stream programs:** The [second runs](../v0.9-mac-json-short/README.md#controls) have the latest ones. Some of them link Vela's hash code into the rivals. They use Vela's hash code from before this change.

## Rules

We wrote these rules, the text of this page and its generator on 2 January 2027, before the first of these runs.

- Each group has two separate runs, and both count. A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs. The same margin against Vela is a loss. Everything else is inconclusive.
- "Repeatable" means a paired sign test at 5%, divided by the number of comparisons in the group. In one run, a program has to be ahead in 24 of 30 turns, or in 20 of 24.
- The small documents, the single values and the record filter have 30 turns, and the public and number files 24. In every group, each program comes first equally often, and equally often right after each other one.
- The record filter only takes part if its new Vela program is ready before the first run of any group.
- A process counts as slow if it needs over 12% more cycles than the lower quartile of its program in the same run. We list every program with at least three slow processes in one run, on any small document or single value. This decides no verdict.
- Every row stays on this page, whatever the result. A run that stops early starts again from the beginning, and the page says so. A finished run is never repeated.
- If time runs out, the number files are left out first and then the public files. The results play no part in that.

## Small documents

Each sample is the difference between a process with many passes over one document and one with a single pass, divided by the passes. Vela checks UTF-8 in every pass, like its rivals.

| Document | vs Blood, third runs | vs Blood, now | vs Rust, third runs | vs Rust, now | vs simdjson, third runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `[]`, 2 bytes | loss, 4.28× / 4.31× | loss, 4.40× / 4.40× | loss, 9.01× / 9.07× | loss, 9.29× / 9.26× | loss, 2.45× / 2.46× | loss, 2.54× / 2.55× |
| `[0.1]`, 5 bytes | loss, 3.49× / 3.37× | loss, 3.34× / 3.36× | loss, 4.18× / 4.04× | loss, 3.99× / 3.98× | loss, 2.37× / 2.29× | loss, 2.26× / 2.28× |
| `[6.02214076e23]`, 15 bytes | loss, 4.06× / 4.04× | loss, 3.90× / 3.89× | loss, 3.74× / 3.65× | loss, 3.59× / 3.55× | loss, 2.77× / 2.77× | loss, 2.66× / 2.65× |
| Two coordinates, 33 bytes | loss, 2.57× / 2.57× | loss, 2.16× / 2.17× | loss, 1.86× / 1.82× | loss, 1.55× / 1.57× | loss, 2.33× / 2.34× | loss, 1.98× / 1.99× |
| 8 decimals, 61 bytes | win, 7% less | win, 8% less | loss, 1.08× / 1.07× | loss, 1.06× / 1.07× | loss, 1.21× / 1.22× | loss, 1.21× / 1.21× |
| Chat message, 149 bytes | loss, 1.47× / 1.48× | win, 18% less | win, 4% less | win, 47% less | loss, 1.71× / 1.72× | win, 5% less |
| Order, 602 bytes | win, 25% less | win, 31 to 32% less | win, 40% less | win, 45% less | win, 5% less | win, 13% less |
| Decimals, 793 bytes | win, 34% less | win, 34% less | win, 50% less | win, 50% less | win, 29% less | win, 29% less |
| Decimals, 3,193 bytes | win, 38 to 39% less | win, 38 to 39% less | win, 55% less | win, 55% less | win, 35% less | win, 35% less |

Medians of the CPU time in ns, for run one and run two of each set:

| Document | Vela, third runs | Vela, now | Blood, third runs | Blood, now | Rust, third runs | Rust, now | simdjson, third runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `[]`, 2 bytes | 28.9 / 29.0 | 29.6 / 29.7 | 6.7 / 6.7 | 6.7 / 6.7 | 3.2 / 3.2 | 3.2 / 3.2 | 11.8 / 11.8 | 11.7 / 11.7 | +3% / +2% |
| `[0.1]`, 5 bytes | 41.3 / 39.9 | 39.5 / 39.7 | 11.8 / 11.8 | 11.8 / 11.8 | 9.9 / 9.9 | 9.9 / 10.0 | 17.4 / 17.4 | 17.5 / 17.4 | -4% / -0% |
| `[6.02214076e23]`, 15 bytes | 52.0 / 51.8 | 50.0 / 49.9 | 12.8 / 12.8 | 12.8 / 12.8 | 13.9 / 14.2 | 13.9 / 14.1 | 18.7 / 18.7 | 18.8 / 18.8 | -4% / -4% |
| Two coordinates, 33 bytes | 69.7 / 69.8 | 58.9 / 59.1 | 27.1 / 27.2 | 27.2 / 27.2 | 37.4 / 38.4 | 37.9 / 37.6 | 29.9 / 29.8 | 29.7 / 29.7 | -16% / -15% |
| 8 decimals, 61 bytes | 71.8 / 71.9 | 70.8 / 71.0 | 77.1 / 77.0 | 77.3 / 77.3 | 66.5 / 67.2 | 66.8 / 66.6 | 59.2 / 59.0 | 58.6 / 58.7 | -1% / -1% |
| Chat message, 149 bytes | 238.9 / 239.5 | 132.5 / 133.0 | 162.3 / 161.6 | 162.3 / 162.4 | 249.5 / 250.4 | 250.2 / 250.8 | 139.6 / 138.9 | 139.7 / 139.6 | -45% / -44% |
| Order, 602 bytes | 452.3 / 451.7 | 415.2 / 413.8 | 604.0 / 604.4 | 604.9 / 605.3 | 750.3 / 747.7 | 748.2 / 750.1 | 477.2 / 475.3 | 479.1 / 477.9 | -8% / -8% |
| Decimals, 793 bytes | 404.1 / 404.9 | 406.3 / 406.0 | 607.9 / 612.7 | 612.1 / 614.5 | 804.1 / 805.8 | 811.1 / 807.5 | 573.0 / 573.4 | 574.7 / 573.3 | +1% / +0% |
| Decimals, 3,193 bytes | 1451.8 / 1452.1 | 1458.3 / 1455.9 | 2366.9 / 2351.2 | 2334.2 / 2368.2 | 3235.5 / 3226.7 | 3235.0 / 3235.4 | 2247.8 / 2246.9 | 2253.2 / 2253.3 | +0% / +0% |

The last column compares two versions of Vela and says nothing about the rivals.

## Single values

| Document | vs Blood, third runs | vs Blood, now | vs Rust, third runs | vs Rust, now | vs simdjson, third runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `true` | loss, 6.59× / 6.60× | loss, 6.70× / 6.66× | loss, 11.9× / 11.9× | loss, 12.1× / 12× | loss, 3.82× / 3.80× | loss, 3.93× / 3.93× |
| `48213` | loss, 4.48× / 4.48× | loss, 5.65× / 5.65× | loss, 6.24× / 6.25× | loss, 7.87× / 7.88× | loss, 1.54× / 1.54× | loss, 1.94× / 1.94× |
| `0.1` | loss, 5.39× / 5.50× | loss, 5.39× / 5.39× | loss, 6.22× / 6.34× | loss, 6.21× / 6.21× | loss, 2.13× / 2.17× | loss, 2.13× / 2.13× |
| `"ok"` | loss, 6.15× / 6.14× | loss, 6.38× / 6.36× | loss, 5.03× / 5.01× | loss, 5.19× / 5.19× | loss, 3.26× / 3.26× | loss, 3.45× / 3.43× |

Medians of the CPU time in ns, for run one and run two of each set:

| Document | Vela, third runs | Vela, now | Blood, third runs | Blood, now | Rust, third runs | Rust, now | simdjson, third runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `true` | 29.2 / 29.2 | 29.7 / 29.6 | 4.4 / 4.4 | 4.4 / 4.4 | 2.5 / 2.5 | 2.5 / 2.5 | 7.6 / 7.7 | 7.6 / 7.5 | +2% / +1% |
| `48213` | 30.8 / 30.9 | 38.9 / 38.9 | 6.9 / 6.9 | 6.9 / 6.9 | 4.9 / 4.9 | 4.9 / 4.9 | 20.0 / 20.0 | 20.1 / 20.0 | +26% / +26% |
| `0.1` | 39.8 / 40.6 | 39.8 / 39.8 | 7.4 / 7.4 | 7.4 / 7.4 | 6.4 / 6.4 | 6.4 / 6.4 | 18.7 / 18.7 | 18.7 / 18.7 | -0% / -2% |
| `"ok"` | 39.4 / 39.3 | 40.8 / 40.7 | 6.4 / 6.4 | 6.4 / 6.4 | 7.8 / 7.8 | 7.9 / 7.8 | 12.1 / 12.1 | 11.8 / 11.9 | +3% / +4% |

In the same turns, the small program of the third runs took:

| Value, CPU ns | Vela of the third runs | Vela now | Vela against itself |
| --- | ---: | ---: | ---: |
| `true` | 29.2 / 29.3 | 29.7 / 29.6 | +2% / +1% |
| `48213` | 39.3 / 39.3 | 38.9 / 38.9 | -1% / -1% |
| `0.1` | 42.7 / 42.8 | 39.8 / 39.8 | -7% / -7% |
| `"ok"` | 44.1 / 44.2 | 40.8 / 40.7 | -8% / -8% |

## Two speeds

In the third runs, some processes of the same program needed many more cycles than others for the same instructions. These are all programs with at least three slow processes in one run of 30, for run one and run two:

| Document | Program | Slow processes, third runs | Median cycles, third runs | Slow processes, now | Median cycles, now |
| --- | ---: | ---: | ---: | ---: | ---: |
| `[0.1]` | Vela | 7 / 5, +27% cycles | 167 / 161 | 0 / 0 | 160 / 160 |
| `[6.02214076e23]` | Rust | 7 / 3, +19% cycles | 56 / 57 | 4 / 7, +27% cycles | 56 / 57 |
| Two coordinates | Rust | 4 / 3, +12% cycles | 151 / 155 | 0 / 1 | 153 / 152 |
| `48213` | Vela | 8 / 11, +20% cycles | 125 / 125 | 0 / 0 | 157 / 157 |
| `48213` | Rust | 2 / 1 | 20 / 20 | 4 / 0, +15% cycles | 20 / 20 |
| `0.1` | Vela | 10 / 11, +31% cycles | 161 / 164 | 0 / 0 | 161 / 161 |
| `0.1` | Vela of the third runs, in the same turns |  |  | 4 / 4, +29% cycles | 172 / 172 |

**Added after the runs, with the median cycles in the table:** A process only counts as slow beside faster ones of the same run. On `48213` the fast ones are missing now, so Vela is slower there than before, and the counts alone would hide it. Its fastest process needed 154 cycles, and the slowest one of the third runs 151. The median rose from 125 / 125 to 157 / 157 cycles, or from 30.8 / 30.9 to 38.9 / 38.9 ns.

The program of the third runs, byte for byte the same, took part in the same turns. It is slower on `48213` as well, with 159 / 159 cycles. We do not know why. Over both runs, its CPU time differs from that in the third runs by +0% for `true`, +27% for `48213`, +6% for `0.1` and +12% for `"ok"`. At the top, we take the largest difference of the rivals as the most that a time can change while the program stays the same. This program shows that it can be far more.

Before the runs, we wrote at the top that the wait for the position of a number was the cause of Vela's two speeds. The runs support that for only one of the three documents:

- **`0.1`:** They support it. Vela had no slow process, and the program of the third runs had 4 / 4 in the same turns.
- **`[0.1]`:** They agree with it but do not show it. No process was slow and the median did not rise, but the program of the third runs did not run on this document.
- **`48213`:** They do not support it. The program with the wait and the one without it are about equally slow.

## Record filter

Each program reads an array of records and prints the `id` of every record with a `status` of at least 500. The [first page](../v0.9-mac-json-filter/README.md) describes the documents and the programs. This suite has no simdjson program.

**The Vela program is not the one of the published runs.** Two things are new:

- It reads up to 4,096 records at a time into one buffer, with the new function `json.streamRows`. The published program reserved room for as many records as a document of this size can hold, and it fails without a message on documents above 79,691,756 bytes.
- It puts the digits of every match into one buffer and writes that once. The published program made a string for each match and wrote up to 128 lines at a time.

Both check the whole document before they print anything, and the output is the same. So a difference between the two sets comes from the program as well as from the JSON library. The rivals are unchanged.

| Work | Program | CPU ms, published | CPU ms, now | Vela against it, published | Vela against it, now |
| --- | ---: | ---: | ---: | ---: | ---: |
| `array` | **Vela** | 6.6 / 6.7 | 5.2 / 5.2 |  | -21% / -21% itself |
|  | Rust | 10.7 / 10.9 | 10.9 / 10.9 | win, 38 to 39% less | win, 52% less |
|  | Rust with LTO | 10.8 / 10.8 | 11.0 / 10.9 | win, 38 to 39% less | win, 52% less |
|  | Blood | 15.2 / 15.2 | 15.4 / 15.4 | win, 56 to 57% less | win, 66% less |
|  | Blood with LTO | 15.4 / 15.4 | 15.6 / 15.6 | win, 57% less | win, 66% less |
| `spaced` | **Vela** | 7.0 / 7.0 | 5.5 / 5.4 |  | -22% / -22% itself |
|  | Rust | 11.6 / 11.7 | 11.7 / 11.6 | win, 40% less | win, 53 to 54% less |
|  | Rust with LTO | 11.5 / 11.6 | 11.6 / 11.7 | win, 39 to 40% less | win, 53% less |
|  | Blood | 15.6 / 15.7 | 15.9 / 15.9 | win, 55 to 56% less | win, 66% less |
|  | Blood with LTO | 15.7 / 15.8 | 15.9 / 15.9 | win, 56% less | win, 66% less |
| `pretty` | **Vela** | 7.8 / 7.9 | 6.1 / 6.1 |  | -22% / -23% itself |
|  | Rust | 13.1 / 13.2 | 13.2 / 13.3 | win, 40% less | win, 54% less |
|  | Rust with LTO | 13.1 / 13.3 | 13.2 / 13.4 | win, 40 to 41% less | win, 54 to 55% less |
|  | Blood | 22.6 / 22.5 | 22.8 / 22.8 | win, 65% less | win, 73% less |
|  | Blood with LTO | 22.7 / 22.7 | 22.9 / 22.9 | win, 65 to 66% less | win, 73 to 74% less |
| `nested` | **Vela** | 11.6 / 11.6 | 9.9 / 9.9 |  | -15% / -15% itself |
|  | Rust | 14.7 / 14.7 | 14.8 / 14.9 | win, 21% less | win, 33 to 34% less |
|  | Rust with LTO | 14.6 / 14.6 | 14.7 / 14.7 | win, 21% less | win, 33% less |
|  | Blood | 22.2 / 22.2 | 22.3 / 22.3 | win, 48% less | win, 56% less |
|  | Blood with LTO | 22.3 / 22.3 | 22.5 / 22.5 | win, 48% less | win, 56% less |
| `optional` | **Vela** | 8.4 / 8.4 | 7.3 / 7.4 |  | -13% / -12% itself |
|  | Rust | 10.2 / 10.3 | 10.4 / 10.4 | win, 18% less | win, 29 to 30% less |
|  | Rust with LTO | 10.2 / 10.3 | 10.4 / 10.4 | win, 18% less | win, 29 to 30% less |
|  | Blood | 14.7 / 14.8 | 14.8 / 14.8 | win, 43% less | win, 50 to 51% less |
|  | Blood with LTO | 14.8 / 14.9 | 14.9 / 15.0 | win, 43 to 44% less | win, 51% less |
| `shuffled` | **Vela** | 9.2 / 9.2 | 7.9 / 7.9 |  | -14% / -14% itself |
|  | Rust | 16.4 / 16.5 | 16.7 / 16.8 | win, 44% less | win, 52 to 53% less |
|  | Rust with LTO | 16.4 / 16.3 | 16.4 / 16.4 | win, 43 to 44% less | win, 52% less |
|  | Blood | 21.1 / 21.1 | 21.3 / 21.3 | win, 56 to 57% less | win, 63% less |
|  | Blood with LTO | 21.3 / 21.3 | 21.4 / 21.4 | win, 57% less | win, 63% less |
| `mixed` | **Vela** | 7.6 / 7.6 | 6.5 / 6.5 |  | -15% / -15% itself |
|  | Rust | 7.4 / 7.4 | 7.5 / 7.6 | inconclusive, 1.02× / 1.02× | win, 14 to 15% less |
|  | Rust with LTO | 7.3 / 7.4 | 7.5 / 7.4 | inconclusive, 1.04× / 1.02×, loss in run one | win, 13 to 14% less |
|  | Blood | 12.5 / 12.5 | 12.6 / 12.6 | win, 39% less | win, 49% less |
|  | Blood with LTO | 12.7 / 12.7 | 12.8 / 12.8 | win, 40% less | win, 49 to 50% less |

- **Vela** validates the whole document and checks its UTF-8. It rejects all 10 of our malformed documents.
- **The Rust port only finds where values end.** It never checks UTF-8. It accepts 6 of our 10 malformed documents: the number `1-2e+`, the number `01`, the number `1.`, the escape `\q`, the escape `\u12x4` and invalid UTF-8.
- **Blood** reads every record with its own parser. It accepts 3 of our 10 malformed documents: the number `01`, the number `1.` and invalid UTF-8.

Losses to a program that checks less still count as losses.

The largest memory of a whole process in MB, the median of each run. It decides nothing:

| Document | Document, MB | Vela, third runs | Vela, now | Rust, now | Blood, now |
| --- | ---: | ---: | ---: | ---: | ---: |
| `array` | 15.1 | 30.6 / 30.6 | 17.3 / 17.3 | 17.2 / 17.2 | 18.6 / 18.6 |
| `spaced` | 16.9 | 33.9 / 33.9 | 19.1 / 19.1 | 19.0 / 19.0 | 20.5 / 20.5 |
| `pretty` | 21.1 | 41.8 / 41.8 | 23.3 / 23.3 | 23.2 / 23.2 | 24.7 / 24.7 |
| `nested` | 19.1 | 38.0 / 38.0 | 21.3 / 21.3 | 21.2 / 21.2 | 22.7 / 22.7 |
| `optional` | 13.8 | 28.2 / 28.2 | 16.1 / 16.1 | 15.9 / 15.9 | 17.4 / 17.4 |
| `shuffled` | 15.1 | 30.6 / 30.6 | 17.3 / 17.3 | 17.2 / 17.2 | 18.6 / 18.6 |
| `mixed` | 8.2 | 18.5 / 18.5 | 10.7 / 10.7 | 10.3 / 10.3 | 11.9 / 11.9 |

## Public files

| Document | vs Blood, third runs | vs Blood, now | vs Rust, third runs | vs Rust, now | vs simdjson, third runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GSoC | win, 77% less | win, 77% less | win, 80% less | win, 80% less | win, 78% less | win, 78% less |
| Canada | win, 59 to 60% less | win, 60% less | win, 83% less | win, 83% less | win, 64% less | win, 64% less |
| CITM | win, 59 to 60% less | win, 60% less | win, 69% less | win, 69% less | win, 41% less | win, 41% less |

Medians of the CPU time in ms, for run one and run two of each set:

| Document | Vela, third runs | Vela, now | Blood, third runs | Blood, now | Rust, third runs | Rust, now | simdjson, third runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GSoC | 14.2 / 14.2 | 14.1 / 14.1 | 62.0 / 62.0 | 62.0 / 62.0 | 71.9 / 71.9 | 71.9 / 71.9 | 65.3 / 65.4 | 65.3 / 65.4 | -0% / -1% |
| Canada | 11.8 / 11.9 | 11.9 / 11.9 | 29.6 / 29.3 | 29.6 / 29.4 | 69.7 / 68.9 | 70.2 / 69.9 | 32.9 / 33.0 | 33.0 / 33.0 | +0% / -0% |
| CITM | 9.6 / 9.6 | 9.6 / 9.6 | 23.8 / 23.7 | 23.9 / 23.9 | 30.7 / 31.0 | 30.7 / 30.8 | 16.3 / 16.3 | 16.3 / 16.3 | +0% / -0% |

## Number files

| Document | vs Blood, third runs | vs Blood, now | vs Rust, third runs | vs Rust, now | vs simdjson, third runs | vs simdjson, now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Doubles | win, 65% less | win, 65% less | win, 77% less | win, 77% less | win, 72% less | win, 72% less |
| Exponents | win, 32 to 33% less | win, 32 to 33% less | win, 69% less | win, 69% less | win, 41% less | win, 40 to 41% less |
| Science | win, 38% less | win, 38% less | win, 52% less | win, 52% less | win, 30% less | win, 29 to 30% less |
| Integers | win, 57 to 58% less | win, 57% less | win, 70% less | win, 70% less | win, 77% less | win, 77% less |

Medians of the CPU time in ms, for run one and run two of each set:

| Document | Vela, third runs | Vela, now | Blood, third runs | Blood, now | Rust, third runs | Rust, now | simdjson, third runs | simdjson, now | Vela against itself |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Doubles | 7.3 / 7.3 | 7.4 / 7.5 | 21.1 / 21.1 | 21.2 / 21.2 | 32.2 / 32.3 | 32.4 / 32.5 | 26.1 / 26.0 | 26.2 / 26.3 | +1% / +2% |
| Exponents | 11.1 / 11.1 | 11.2 / 11.3 | 16.5 / 16.5 | 16.6 / 16.7 | 35.8 / 35.8 | 35.9 / 36.0 | 18.8 / 18.8 | 18.8 / 18.9 | +0% / +2% |
| Science | 13.3 / 13.3 | 13.4 / 13.6 | 21.6 / 21.6 | 21.6 / 21.8 | 27.8 / 27.9 | 28.0 / 28.1 | 19.0 / 19.0 | 19.1 / 19.2 | +0% / +2% |
| Integers | 8.4 / 8.4 | 8.4 / 8.5 | 19.6 / 19.7 | 19.7 / 19.9 | 28.1 / 28.2 | 28.2 / 28.5 | 37.0 / 36.8 | 37.5 / 37.5 | +1% / +2% |

## Long malformed documents

Before any time was measured, every program got 4 valid documents of one and two megabytes, which it had to answer correctly, and 100 malformed ones. Vela has to refuse all of those with its own message, or we publish nothing. The [first stream page](../v0.9-mac-json-streams/README.md#long-malformed-documents) describes them. A program is not finished if it needs more than 20 seconds. The table includes programs that we did not time here.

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

The rivals of the record filter have the settings that their page names.

## Limits

- fseventsd, a macOS service, used 101% of one core while they ran. No run was stopped or repeated. [conditions.txt](conditions.txt) holds the readings before and after every run. The runs took place between 2027-01-02 15:21 and 2027-01-02 15:24 UTC on an Apple M4 Pro (10 performance and 4 efficiency cores) with macOS 27.2.1, with blood 0.0.24 (store vintage #e480e909), rustc 1.98.1 and simdjson v5.4.1. The one-minute load average ranged from 2.3 to 3.9.
- The published runs took place at another time, so a difference between two sets can also come from the Mac. The verdicts only compare programs that ran in the same turns.
- The two runs of a group followed each other directly, so they show repeatability only.
- The programs ran one after the other without a pause. We recomputed the clock speed from the cycles and the CPU time of every sample. Its median was 4.02 to 4.04 GHz for every program, and the slowest single sample ran at 3.66 GHz.
- Before its first counted turn, every program ran at least once on each file without being counted.
- We did not measure branch misses. macOS gives these counters only to privileged tools.

## Files

`small`, `values`, `filter` and `numbers` each have a file for run one and run two, such as [small-one.json](small-one.json). The public files are in `one.json` and `two.json`. They contain every sample with its order, load and start and the hashes of inputs, sources and programs. [broken.json](broken.json) holds what every program did with the malformed documents.

Check this page against the samples with `python3 -B bench/homepage/streams/fourth.py bench/results/v0.9-mac-json-fourth --check`. [rerun.py](../../homepage/streams/rerun.py) builds the programs and runs all groups.
