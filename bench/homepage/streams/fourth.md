# JSON on Apple Silicon, fourth official runs

We measured a newer Vela against Blood, Rust and simdjson again. Since our [third runs](../v0.9-mac-json-third/README.md), this has changed in Vela:

- **Numbers in short documents:** The JSON kernel no longer waits for the calculated position of a number at the start of a document. This wait was the cause of the two speeds that Vela showed in the [third runs](../v0.9-mac-json-third/README.md#limits). The section [Two speeds](#two-speeds) shows whether they are gone. Rust showed two speeds as well, and we do not know why.{{hash_change}}{{filter_change}}

These runs use Vela at `{{revision}}`, and the third ones used `{{published_revision}}`. The builds of Blood, Rust and simdjson, the documents, the number of turns, their order, the 3% margin and the Mac are the same. The published results stay as they are, and this page shows both. **A faster Vela is not a win.** A win needs a rival that is slower in the same runs.

## Every comparison

{{summary}}

{{missing}}{{drift}}{{pointer}}

Verdicts that differ from the published runs, which are the third ones here:

{{changes}}

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

## Not in these runs

We left these out to keep the runs short, and chose that before the first one.

- **Transforms:** The [third runs](../v0.9-mac-json-third/README.md#transforms) have the latest results. {{transforms}}
- **Larger documents:** The [second runs](../v0.9-mac-json-short/README.md#more-documents) have the latest results, with an older Vela.
- **Controls of the stream programs:** The [second runs](../v0.9-mac-json-short/README.md#controls) have the latest ones. Some of them link Vela's hash code into the rivals. {{hash_control}}

## Rules

We wrote these rules, the text of this page and its generator on 2 January 2027, before the first of these runs.

- Each group has two separate runs, and both count. A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs. The same margin against Vela is a loss. Everything else is inconclusive.
- "Repeatable" means a paired sign test at 5%, divided by the number of comparisons in the group. In one run, a program has to be ahead in 24 of 30 turns, or in 20 of 24.
- The small documents, the single values and the record filter have 30 turns, and the public and number files 24. In every group, each program comes first equally often, and equally often right after each other one.
- The record filter only takes part if its new Vela program is ready before the first run of any group.
- A process counts as slow if it needs over 12% more cycles than the lower quartile of its program in the same run. We list every program with at least three slow processes in one run, on any small document or single value. This decides no verdict.
- Every row stays on this page, whatever the result. A run that stops early starts again from the beginning, and the page says so. A finished run is never repeated.
- If time runs out, the number files are left out first and then the public files. The results play no part in that.{{slower}}

## Small documents

Each sample is the difference between a process with many passes over one document and one with a single pass, divided by the passes. Vela checks UTF-8 in every pass, like its rivals.

{{small}}

The last column compares two versions of Vela and says nothing about the rivals.

## Single values

{{values}}

## Two speeds

In the third runs, some processes of the same program needed many more cycles than others for the same instructions. These are all programs with at least three slow processes in one run of 30, for run one and run two:

{{speeds}}{{hindsight}}

## Record filter

Each program reads an array of records and prints the `id` of every record with a `status` of at least 500. The [first page](../v0.9-mac-json-filter/README.md) describes the documents and the programs. This suite has no simdjson program.

{{filter_program}}

{{filter}}

## Public files

{{public}}

## Number files

{{numbers}}

## Long malformed documents

Before any time was measured, every program got {{broken_valid}} valid documents of one and two megabytes, which it had to answer correctly, and {{broken_count}} malformed ones. Vela has to refuse all of those with its own message, or we publish nothing. The [first stream page](../v0.9-mac-json-streams/README.md#long-malformed-documents) describes them. A program is not finished if it needs more than {{broken_seconds}} seconds. The table includes programs that we did not time here.

{{broken}}

## Compilers

{{compilers}}

The rivals of the record filter have the settings that their page names.

## Limits

- {{background}}[conditions.txt](conditions.txt) holds the readings before and after every run. The runs took place between {{from}} and {{to}} UTC on {{machine}}, with {{tools}}. The one-minute load average ranged from {{load}}.
- The published runs took place at another time, so a difference between two sets can also come from the Mac. The verdicts only compare programs that ran in the same turns.
- The two runs of a group followed each other directly, so they show repeatability only.
- {{clock}}
- Before its first counted turn, every program ran at least once on each file without being counted.
- We did not measure branch misses. macOS gives these counters only to privileged tools.

## Files

{{files}} each have a file for run one and run two, such as [small-one.json](small-one.json). The public files are in `one.json` and `two.json`. They contain every sample with its order, load and start and the hashes of inputs, sources and programs. [broken.json](broken.json) holds what every program did with the malformed documents.

Check this page against the samples with `python3 -B bench/homepage/streams/fourth.py {{folder}} --check`. [rerun.py](../../homepage/streams/rerun.py) builds the programs and runs all groups.
