# JSON streams on Apple Silicon, second official runs

{{newer}}We ran the comparisons of our [first official runs](../v0.9-mac-json-streams/README.md) again with a newer Vela. Its JSON kernel now reads short documents, and the last 512 bytes of longer ones, from a copy with free space behind it. Everything else is the same: the builds of Blood, Rust's serde_json and simdjson, the documents, the rules and the Mac. The first runs used Vela at `{{first_revision}}` and these use `{{revision}}`.

The first results stay as they are, and this page shows both. **A faster Vela is not a win.** A win needs a rival that is slower in the same runs.

## Every comparison

{{summary}}

{{missing}}{{drift}}

Verdicts that changed since the first runs:

{{changes}}

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

## Rules

We wrote these rules, the text of this page and its generator on 2 January 2027, before the first of these runs.

- Each group has two separate runs, and both count. The numbers of turns were fixed beforehand: 30 for the small documents and the single values, 24 for the other files and 42 for the controls. Every program comes first equally often, and equally often right after each other one.
- A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs. The same margin against Vela is a loss. Everything else is inconclusive.
- Each group is judged as a group of its own, as in the first runs.
- Every row stays on this page, whatever the result. A run that stops early starts again from the beginning, and the page says so. A finished run is never repeated.
- If time runs out, the controls are left out first, then the documents under "More documents" and then the single values. The results play no part in that.{{slower}}

## Small documents

Each process parses one document {{small_passes}} times. We subtract a process with a single pass and divide by the passes. Vela runs [small.vel](../../homepage/streams/small.vel) here and checks UTF-8 in every pass, like its rivals.

{{small}}

The last column compares two versions of Vela and says nothing about the rivals.

The public Vela program checks UTF-8 once per process and keeps a second set of totals for each document. These are the median cycles with that program beside the others, in these runs:

{{small_cycles}}

## Single values

A JSON document can also be a single number, string or word. Our own measurements before these runs showed the new Vela up to 11% slower there than the old one, and none of our official documents covered that. So we added four of them before the runs. The small program of the first runs took part in the same turns.

{{values}}

## Public files

These are the three files of the public benchmark. Vela checks UTF-8 once per process and its rivals in every pass. The section about the controls shows what that saves, and how much of the lead on GSoC comes from the hash.

{{public}}

## Number files

{{numbers}}

## More documents

{{extended}}

## Controls

The [first page](../v0.9-mac-json-streams/README.md#where-the-gsoc-result-comes-from) explains these builds.

{{controls}}

## Long malformed documents

Before any time was measured, every program got {{broken_valid}} valid documents of one and two megabytes, which it had to answer correctly, and {{broken_count}} malformed ones. Vela has to refuse all of those with its own message, or we publish nothing. The [first page](../v0.9-mac-json-streams/README.md#long-malformed-documents) describes them. A program is not finished if it needs more than {{broken_seconds}} seconds.

{{broken}}

The record filter and the transforms in this table are also built from the newer Vela. We did not measure their times again, so the pages of the [record filter](../v0.9-mac-json-filter/README.md) and the [transforms](../v0.9-mac-json-transforms/README.md) show the older Vela.

## Compilers

{{compilers}}

## Limits

- {{background}}[conditions.txt](conditions.txt) holds the readings before and after every run. The runs took place between {{from}} and {{to}} UTC on {{machine}}, with {{tools}}. The one-minute load average ranged from {{load}}.
- The two sets ran at different times of the day, so a difference between them can also come from the Mac. The verdicts only compare programs that ran in the same turns.
- The two runs of a group followed each other directly, so they show repeatability only.
- {{clock}}
- Before the first turn of a run, every program ran at least once on each file without being counted.
- We did not measure branch misses. macOS gives these counters only to privileged tools.

## Files

`small`, `values`, `numbers`, `extended` and `controls` each have a file for run one and run two, such as [small-one.json](small-one.json). [one.json](one.json) and [two.json](two.json) hold the public files. They contain every sample with its order, load and start, the tool versions and the hashes of inputs and programs. [broken.json](broken.json) holds what every program did with the malformed documents.

Check this page against the samples with `python3 -B bench/homepage/streams/short.py {{folder}} --check`. [rerun.py](../../homepage/streams/rerun.py) builds the programs and runs all groups.
