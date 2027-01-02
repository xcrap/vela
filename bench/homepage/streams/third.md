# JSON on Apple Silicon, third official runs

We measured short documents, single values, the record filter and the transforms again with a newer Vela. Since our [second runs](../v0.9-mac-json-short/README.md), its UTF-8 check got a shorter way for texts of up to 18 bytes, and its JSON kernel now reads single values and checks the UTF-8 of short documents itself. The pages of the [record filter](../v0.9-mac-json-filter/README.md) and the [transforms](../v0.9-mac-json-transforms/README.md) still show the Vela of the first runs, so their new results are here. The builds of Blood, Rust and simdjson, the documents, the 3% margin and the Mac are the same as before.

These runs use Vela at `{{revision}}`. The record filter and the transforms were published at `{{first_revision}}`, and everything else at `{{second_revision}}`. The published results stay as they are, and this page shows both. **A faster Vela is not a win.** A win needs a rival that is slower in the same runs.

## Every comparison

{{summary}}

{{missing}}{{drift}}

Verdicts that differ from the published runs:

{{changes}}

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
- If time runs out, the number files are left out first and then the public files. The results play no part in that.{{slower}}

## Small documents

Each sample is the difference between a process with many passes over one document and one with a single pass, divided by the passes. Vela checks UTF-8 in every pass, like its rivals.

{{small}}

The last column compares two versions of Vela and says nothing about the rivals.

## Single values

{{values}}

## Record filter

Each program reads an array of records and prints the `id` of every record with a `status` of at least 500. The [first page](../v0.9-mac-json-filter/README.md) describes the documents and the programs. This suite has no simdjson program.

{{filter}}

{{checks}}

Losses to a program that checks less still count as losses.

## Transforms

The programs quote lines of text, filter records and remove whitespace. The [first page](../v0.9-mac-json-transforms/README.md) describes the work and names what each program leaves out. Vela and Rust check UTF-8 once, when they read a file, and these times leave that out. The last column shows Vela with that check in every pass.

{{transforms}}

{{malformed}}

## Public files

{{public}}

## Number files

{{numbers}}

## Long malformed documents

Before any time was measured, every program got {{broken_valid}} valid documents of one and two megabytes, which it had to answer correctly, and {{broken_count}} malformed ones. Vela has to refuse all of those with its own message, or we publish nothing. The [first stream page](../v0.9-mac-json-streams/README.md#long-malformed-documents) describes them. A program is not finished if it needs more than {{broken_seconds}} seconds.

{{broken}}

## Compilers

{{compilers}}

The rivals of the record filter and the transforms have the settings that their pages name.

## Limits

- {{background}}[conditions.txt](conditions.txt) holds the readings before and after every run. The runs took place between {{from}} and {{to}} UTC on {{machine}}, with {{tools}}. The one-minute load average ranged from {{load}}.
- The published runs took place at other times, so a difference between two sets can also come from the Mac. The verdicts only compare programs that ran in the same turns.
- The two runs of a group followed each other directly, so they show repeatability only.
- {{clock}}
- Before its first counted turn, every program ran at least once on each file without being counted.
- We added this point after the runs: on `48213`, `0.1` and `[0.1]`, Vela ran at two speeds. In 5 to 11 of the 30 turns of a run, its process needed 20 to 31% more cycles for the same instructions. The medians show the faster state. Rust did the same on `[6.02214076e23]` and the two coordinates, with 11 to 20% more cycles in 3 to 7 turns. We do not know the cause.
- We did not repeat the larger documents or the controls of the stream programs. The [second runs](../v0.9-mac-json-short/README.md#more-documents) have the latest ones.
- We did not measure branch misses. macOS gives these counters only to privileged tools.

## Files

`small`, `values`, `filter`, `transforms` and `numbers` each have a file for run one and run two, such as [small-one.json](small-one.json). The public files are in `one.json` and `two.json`. They contain every sample with its order, load and start and the hashes of inputs and programs. [broken.json](broken.json) and [malformed.json](malformed.json) hold what every program did with the malformed documents.

Check this page against the samples with `python3 -B bench/homepage/streams/third.py {{folder}} --check`. [rerun.py](../../homepage/streams/rerun.py) builds the programs and runs all groups.
