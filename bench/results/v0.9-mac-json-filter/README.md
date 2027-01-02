# Filtering JSON records on Apple Silicon

**[Later runs](../v0.9-mac-json-third/README.md) measured a newer Vela against the same rivals.** The [fourth runs](../v0.9-mac-json-fourth/README.md) did that again. This page keeps the results of the first official runs.

Each program reads an array of records and prints the `id` of every record with a `status` of at least 500. Python computes the same answer independently, and every timed process had to print it. We made two separate runs of 24 turns, a number fixed beforehand, on an Apple M4 Pro (10 performance and 4 efficiency cores) with macOS 27.2.1, with rustc 1.98.1 and blood 0.0.24 (store vintage #e480e909), at Vela revision `be71a81`.

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

- **`array`:** Vela wins against all four. It uses 38% less CPU time than Rust with LTO, the fastest rival.
- **`spaced`:** Vela wins against all four. It uses 39 to 40% less CPU time than Rust, the fastest rival.
- **`pretty`:** Vela wins against all four. It uses 40% less CPU time than Rust with LTO, the fastest rival.
- **`nested`:** Vela wins against all four. It uses 20 to 21% less CPU time than Rust with LTO, the fastest rival.
- **`optional`:** Vela wins against all four. It uses 17 to 18% less CPU time than Rust with LTO, the fastest rival.
- **`shuffled`:** Vela wins against all four. It uses 44% less CPU time than Rust with LTO, the fastest rival.
- **`mixed`:** Vela has no clear lead over Rust (1.02× / 1.01× the CPU time). Rust with LTO was about 3% ahead in both runs, a loss in run one and inconclusive in run two.

This suite has no simdjson program, so this page says nothing about simdjson. [Filter records](../v0.9-mac-json-transforms/README.md#filter-records) on the transforms page has two.

Rust counts here although it checks less than Vela, because every rival in this suite accepts malformed documents that Vela rejects and nobody would be left without them.

## Times

Medians of user and system CPU time for a whole process, for run one and run two. A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs. Vela has to win against both builds of a rival.

| Document, CPU ms | Vela | Rust | Rust with LTO | Blood | Blood with LTO | vs Rust | vs Rust with LTO | vs Blood | vs Blood with LTO |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `array` | 6.6 / 6.7 | 10.8 / 10.8 | 10.8 / 10.7 | 15.2 / 15.2 | 15.4 / 15.3 | win, 38% less | win, 38% less | win, 56% less | win, 57% less |
| `spaced` | 7.0 / 7.0 | 11.5 / 11.5 | 11.6 / 11.5 | 15.6 / 15.7 | 15.8 / 15.8 | win, 39 to 40% less | win, 39 to 40% less | win, 55% less | win, 56% less |
| `pretty` | 7.8 / 7.9 | 13.1 / 13.1 | 13.0 / 13.1 | 22.5 / 22.5 | 22.7 / 22.7 | win, 40% less | win, 40% less | win, 65% less | win, 65% less |
| `nested` | 11.6 / 11.5 | 14.7 / 14.8 | 14.6 / 14.6 | 22.2 / 22.2 | 22.3 / 22.3 | win, 21 to 22% less | win, 20 to 21% less | win, 48% less | win, 48% less |
| `optional` | 8.4 / 8.4 | 10.2 / 10.3 | 10.2 / 10.2 | 14.6 / 14.6 | 14.9 / 14.8 | win, 18% less | win, 17 to 18% less | win, 43% less | win, 43% less |
| `shuffled` | 9.1 / 9.1 | 16.4 / 16.6 | 16.2 / 16.2 | 21.1 / 21.1 | 21.2 / 21.2 | win, 44 to 45% less | win, 44% less | win, 57% less | win, 57% less |
| `mixed` | 7.6 / 7.6 | 7.4 / 7.5 | 7.3 / 7.4 | 12.5 / 12.5 | 12.7 / 12.7 | inconclusive, 1.02× / 1.01× | inconclusive, 1.03× / 1.03×, loss in run one | win, 39% less | win, 40% less |

Median cycles in millions:

| Document | Vela | Rust | Rust with LTO | Blood | Blood with LTO |
| --- | ---: | ---: | ---: | ---: | ---: |
| `array` | 26.9 / 26.7 | 43.5 / 43.5 | 43.6 / 43.2 | 61.6 / 61.4 | 62.1 / 61.9 |
| `spaced` | 28.4 / 28.1 | 46.7 / 46.5 | 46.7 / 46.5 | 63.2 / 63.2 | 63.8 / 63.5 |
| `pretty` | 31.8 / 31.7 | 53.1 / 52.7 | 52.7 / 52.6 | 91.3 / 91.0 | 91.7 / 91.7 |
| `nested` | 46.9 / 46.5 | 59.6 / 59.7 | 58.9 / 58.7 | 89.9 / 89.5 | 90.4 / 90.0 |
| `optional` | 34.1 / 33.8 | 41.2 / 41.4 | 41.0 / 41.2 | 59.3 / 59.1 | 60.0 / 59.7 |
| `shuffled` | 36.8 / 36.8 | 66.1 / 66.9 | 65.3 / 65.5 | 85.5 / 85.1 | 85.7 / 85.7 |
| `mixed` | 30.6 / 30.5 | 30.1 / 30.2 | 29.6 / 29.7 | 50.4 / 50.3 | 51.3 / 51.1 |

## What each program checks

- **Vela** validates the whole document and checks its UTF-8. It rejects all 10 of our malformed documents.
- **The Rust port only finds where values end.** It never checks UTF-8. It accepts 6 of our 10 malformed documents: the number `1-2e+`, the number `01`, the number `1.`, the escape `\q`, the escape `\u12x4` and invalid UTF-8.
- **Blood** reads every record with its own parser. It accepts 3 of our 10 malformed documents: the number `01`, the number `1.` and invalid UTF-8.

Losses to a program that checks less still count as losses.

These documents are short. The stream page shows what the same programs do with [malformed documents of one and two megabytes](../v0.9-mac-json-streams/README.md#long-malformed-documents).

## Documents

`array` is the pinned input of the public comparison. Its 100,000 records have the same fields in the same order. The others show what happens when records differ.

- `spaced` and `pretty` hold the same records with spaces or with indentation.
- `nested` adds an object with a list to every record.
- `optional` leaves out one field in ten.
- `shuffled` changes the order of the fields in every record.
- `mixed` is the fixture of the public correctness check with 60,000 records. Half of them are in reverse order, and spaces, escapes and nested values vary.

## Programs

- Vela runs the [homepage program](../../homepage/cli.vel).
- Rust runs the [port with the standard library](../../homepage/cli.rs), with the flags of the public comparison and again with fat LTO and one codegen unit.
- Blood runs its own `bjq` from the [pinned archive](../../homepage/build_blood.sh), with the flags of the public comparison and again with full LTO. Both builds name the chip for `BLOOD_CPU`. That setting came first in the [build search](../v0.9-mac-json-streams/README.md) on the stream files. The public comparison uses `native`, which gives byte-identical programs on this Mac.

| Program | Compiler | Settings | Source SHA-256 | Program SHA-256 |
| --- | ---: | ---: | ---: | ---: |
| Vela | vela 0.9.0-dev | none | `c6bb95301d78` | `78722cb4e281` |
| Rust | rustc 1.98.1 | `--edition=2021 -C panic=abort -C opt-level=3 -C target-cpu=native` | `12a6b99a5854` | `b1ab64a4668c` |
| Rust with LTO | rustc 1.98.1 | `--edition=2021 -C panic=abort -C opt-level=3 -C target-cpu=native -C lto=fat -C codegen-units=1` | `12a6b99a5854` | `1f4f4f8c5fd7` |
| Blood | blood 0.0.24 | `BLOOD_CPU=apple-m4 --release --opt 3` | `8aa4e5648497` | `07760a885bb9` |
| Blood with LTO | blood 0.0.24 | `BLOOD_CPU=apple-m4 --release --opt 3 --lto full` | `8aa4e5648497` | `0b70bdd7f35a` |

All five programs were built from source before the first turn. The source hash of Blood covers every file of `bjq` and of the one package it uses.

## Limits

- fseventsd, a macOS service, kept one of the 14 cores busy the whole time. It used 4:00.6 minutes of processor time in run one and 4:00.5 in run two. The runs took 4:00 and 3:59 minutes. That was the same for all programs, but we do not know what it costs them. Our other projects on this Mac paused for both runs. [conditions.txt](conditions.txt) holds these readings. The runs took place between 2027-01-02 05:10 and 2027-01-02 05:14 UTC. The one-minute load average ranged from 2.7 to 3.2 in that time. The reports hold the start and the load of every turn.
- The two runs followed each other directly on the same Mac, so they show repeatability only.
- The programs ran one after the other without a pause. We recomputed the clock speed from the cycles and the CPU time of every sample. Its median was 4.03 to 4.05 GHz for every program, and the slowest single sample ran at 3.67 GHz.
- Each program came first in 4 or 5 of the 24 turns, just after the harness had saved its report. In the median, that cost Vela 1.0%, Rust 0.4%, Rust with LTO 0.9%, Blood 0.1% and Blood with LTO 0.5%.
- The search for the rival builds ran at loads of 42 to 253, and the order it found was not stable for any rival. Profile-guided builds were not tried. The search used the stream documents, not this work.
- A process includes startup, reading the file and printing.
- **The Vela program of these runs cannot read a document above 79,691,756 bytes.** It ends with exit code 70 and prints no message, because it reserves room for as many records as a document of that size can hold, and that no longer fits. Rust and Blood read such a document. The largest one on this page has 21,098,059 bytes. We found this after the runs.

[filter-one.json](filter-one.json) and [filter-two.json](filter-two.json) hold every sample, with the order of the programs and the hashes of inputs and binaries. Check this page against them with `python3 -B bench/homepage/streams/pages.py filter bench/results/v0.9-mac-json-filter --check`. The [harness guide](../../homepage/streams/README.md) explains how to repeat the runs.
