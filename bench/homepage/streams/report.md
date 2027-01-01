# JSON streams on Apple Silicon

Vela, Blood, Rust's serde_json and simdjson each read one document, validate it, visit every value and print 13 counters. Python computes the same answer independently, and every timed process had to print it. We made two separate runs of {{turns}} turns, a number fixed beforehand, on {{machine}}, with {{tools}}, at Vela revision `{{revision}}`.

On the three files of the public benchmark:

{{headline}}

On four files of numbers that we added:

{{numbers_headline}}

## Public workload

The programs are the public drivers. simdjson reuses its On Demand parser, Rust uses `float_roundtrip` and Blood uses its Pull reader. Each rival uses the fastest build settings we found for it. Times are medians of user and system CPU time for a whole process, for run one and run two. A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs.

{{public}}

## Number files

We chose these files because Vela's fast path for numbers did not cover them. They stay on this page whatever the result. A fixed seed generates about 2 MB for each: doubles as Python and JavaScript print them, doubles with exponents from -300 to 300, scientific records in several formats, and integers of 1 to 19 digits. Each process reads its file {{number_passes}} times.

{{numbers}}

These are the same four programs, builds and rules as above, judged as a group of their own. Vela checks UTF-8 once per process here too.

## Where the GSoC result comes from

Most of this document is long strings, and the workload hashes every decoded byte. The drivers hash one string after another, which limits all of them to about one byte every four cycles.

Vela uses `json.hashSpans` instead. The workload prints only the sum of all string hashes. `hashSpans` uses that to process many strings side by side with one 64-bit multiplication for a whole row of bytes. **It computes the same sum with less work.** That is a property of this workload and says nothing about parsing.

So we also gave the rivals faster hashes. In the 8-lane builds each rival hashes eight strings at a time in its own language. In the `hash.s` builds all their keys and strings go through the same native code that Vela uses. The parse-only builds skip the hash and still validate, convert and decode everything. The rows marked "every pass" repeat Vela's UTF-8 check, as explained below.

{{gsoc}}

{{claim}}

## UTF-8 checks

Vela checks a string once, when it is read, because every Vela string is valid UTF-8. The rivals check the document again on each of the 20 or 30 passes, so the public workload spreads Vela's check over all passes. This table shows what Vela costs when it repeats the check every time.

{{utf8}}

## All programs

Median cycles in millions, for run one and run two. Lower is better. The public programs decide the result for Canada and CITM. The other rows help to explain it.

{{controls}}

"One check" means that simdjson or Rust checks UTF-8 once per process, like Vela. Blood has no reader that skips the check.

## More documents

These twelve documents and two generated streams were not used to choose any build setting. Cells show median CPU milliseconds for run one and run two.

{{extended}}

## Rival build settings

{{search}}

Profile-guided builds were not tried.

## Limits

- This Mac was in use by other projects. The runs took place between {{from}} and {{to}} UTC. The one-minute load average ranged from {{load}} in that time. The reports hold the start and the load of every turn. Turns keep the programs of one file next to each other, so they share most of that noise. Expect different absolute times on a quiet machine.
- A process includes startup, reading the file and printing.
- We did not measure branch misses. macOS gives these counters only to privileged tools.
- These results are for Apple Silicon. [Linux x86-64](../v0.9-linux-collections/public/README.md) runs a different Vela program and has its own results.

## Files

- [one.json](one.json) and [two.json](two.json) hold every sample of the three files and all controls, with the order of the programs, tool versions and hashes of inputs and binaries.
- [numbers-one.json](numbers-one.json) and [numbers-two.json](numbers-two.json) hold the number files.
- [extended-one.json](extended-one.json) and [extended-two.json](extended-two.json) hold the other documents.
{{variants_file}}
Check this page against the samples with `python3 -B bench/homepage/streams/report.py {{folder}} --check`. The [harness guide](../../homepage/streams/README.md) explains how to repeat the runs.
