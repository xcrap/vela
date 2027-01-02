# JSON streams on Apple Silicon

{{newer}}Vela, Blood, Rust's serde_json and simdjson each read one document, validate it, visit every value and print 13 counters. Python computes the same answer independently, and every timed process had to print it. We made two separate runs of {{turns}} turns, a number fixed beforehand, on {{machine}}, with {{tools}}, at Vela revision `{{revision}}`.

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

On the three files of the public benchmark:

{{headline}}

On four files of numbers that we added:

{{numbers_headline}}

On nine small documents, from 2 to about 3,200 bytes. Vela checks UTF-8 on every pass here, and its public program once per process:

{{small_headline}}

## Public workload

The programs are the public drivers. simdjson reuses its On Demand parser, Rust uses `float_roundtrip` and Blood uses its Pull reader. Each rival uses the fastest build settings we found for it. Times are medians of user and system CPU time for a whole process, for run one and run two. A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs.

{{public}}

## Number files

We chose these files because Vela's fast path for numbers did not cover them. They stay on this page whatever the result. A fixed seed generates about 2 MB for each: doubles as Python and JavaScript print them, doubles with exponents from -300 to 300, scientific records in several formats, and integers of 1 to 19 digits. Each process reads its file {{number_passes}} times.

{{numbers}}

These are the same four programs, builds and rules as above, judged as a group of their own. Vela checks UTF-8 once per process here too.

## Small documents

Small messages are common, and a large file hides what it costs to start on a new document. Each process parses one document {{small_passes}} times, chosen for each program so that it runs for about 20 ms. We subtract a process with a single pass and divide by the passes, which removes startup, reading the file and printing.

The measured loop is the same for all. Each pass starts a new parser state, validates the document and its UTF-8, decodes every key, string and number, hashes the decoded bytes and adds to 13 totals. Blood, Rust and simdjson run their public drivers. simdjson reuses its parser, Blood its text buffer and Vela its columns. Rust starts a new `Deserializer`. Vela runs [small.vel](../../homepage/streams/small.vel) here.

{{small}}

The public Vela program checks UTF-8 once per process and keeps a second set of totals for each document. That hardly matters for a large file. These are the medians in cycles with that program beside the others:

{{small_cycles}}

The chat message and the order have names, escapes, integers and nested values. We wrote both before we measured them. The decimals come from a fixed seed. These rows are judged as a group of their own.

## Where the GSoC result comes from

Most of this document is long strings, and the workload hashes every decoded byte. The drivers hash one string after another, which limits all of them to about one byte every four cycles.

Vela uses `json.hashSpans` instead. The workload prints only the sum of all string hashes. `hashSpans` uses that to process many strings side by side with one 64-bit multiplication for a whole row of bytes. **It computes the same sum with less work.** That is a property of this workload and says nothing about parsing.

So we also gave the rivals faster hashes. In the 8-lane builds each rival hashes eight strings at a time in its own language. In the `hash.s` builds all their keys and strings go through the same native code that Vela uses. The parse-only builds skip the hash and still validate, convert and decode everything. The rows marked "every pass" repeat Vela's UTF-8 check, as explained below.

{{gsoc}}

{{claim}}

## UTF-8 checks

Vela checks a string once, when it is read, because every Vela string is valid UTF-8. The rivals check the document again on each of the 20 or 30 passes, so the public workload spreads Vela's check over all passes. This table shows what Vela costs when it reads the same bytes with `json.streamBytes`, which checks them on every pass.

{{utf8}}

## All programs

Median cycles in millions, for run one and run two. Lower is better. The controls have two runs of {{turns}} turns of their own, after all the others. The four public programs take part again, so that every row shares the same turns. Their results in the first table decide, and the other rows help to explain them.

{{controls}}

"One check" means that simdjson or Rust checks UTF-8 once per process, like Vela. Blood has no reader that skips the check.

## More documents

These twelve documents and two generated streams were not used to choose any build setting. Cells show median CPU milliseconds for run one and run two.

{{extended}}

## Long malformed documents

A reader with a loop that does not stop at the end of its text can crash, and short test files hide that. So every program also gets {{broken_count}} malformed documents of one and two megabytes, after {{broken_valid}} valid ones of the same sizes and layouts that it has to answer correctly. Each holds 40 correct records, then a record, value, string, number or array that stays open, and then one byte up to the end: 0x01, a space, a quote, a backslash or a digit. The table also has the programs of the [record filter](../v0.9-mac-json-filter/README.md) and the [transforms](../v0.9-mac-json-transforms/README.md).

{{broken}}

We added this check after Vela itself had failed it. At commit `10aef477`, six of these documents crashed its record filter and its filter transform: 0x01 after varied records and an open record, a missing value or an open array. A loop in the kernel for records read past the end of the text. Commit `e118d88e` fixed it.

Vela has to refuse all of them with its own message, or we publish nothing. "Aborted" means that the program stopped itself on an error, which is what Rust does after a panic in these builds. A program is not finished if it needs more than {{broken_seconds}} seconds.

## Compilers and rival build settings

{{compilers}}

Every rival has the fastest compiler and settings of our search, even where the lead was within the noise. The C adapter in the `hash.s` builds comes from Apple's Clang.

{{search}}

## Limits

- {{background}} [conditions.txt](conditions.txt) holds these readings. The runs took place between {{from}} and {{to}} UTC. The one-minute load average ranged from {{load}} in that time. The reports hold the start and the load of every turn. Turns keep the programs of one file next to each other, so they share most of the noise that is left.
- The two runs followed each other directly on the same Mac, so they show repeatability only.
- {{clock}}
- For the public files, the number files and the controls, {{warmup}}.
- The order in the table of all programs was not balanced: {{places}}
- {{doubts}}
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
{{variants_file}}
Check this page against the samples with `python3 -B bench/homepage/streams/report.py {{folder}} --check`. The [harness guide](../../homepage/streams/README.md) explains how to repeat the runs.
