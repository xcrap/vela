# Filtering JSON records on Apple Silicon

{{newer}}Each program reads an array of records and prints the `id` of every record with a `status` of at least 500. Python computes the same answer independently, and every timed process had to print it. We made two separate runs of {{turns}} turns, a number fixed beforehand, on {{machine}}, with {{rust}} and {{blood}}, at Vela revision `{{revision}}`.

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

{{headline}}

This suite has no simdjson program, so this page says nothing about simdjson. [Filter records](../v0.9-mac-json-transforms/README.md#filter-records) on the transforms page has two.

Rust counts here although it checks less than Vela, because every rival in this suite accepts malformed documents that Vela rejects and nobody would be left without them.

## Times

Medians of user and system CPU time for a whole process, for run one and run two. A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs. Vela has to win against both builds of a rival.

{{times}}

Median cycles in millions:

{{cycles}}

## What each program checks

{{checks}}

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

{{programs}}

All five programs were built from source before the first turn. The source hash of Blood covers every file of `bjq` and of the one package it uses.

## Limits

- {{background}} [conditions.txt](conditions.txt) holds these readings. The runs took place between {{from}} and {{to}} UTC. The one-minute load average ranged from {{load}} in that time. The reports hold the start and the load of every turn.
- The two runs followed each other directly on the same Mac, so they show repeatability only.
- {{clock}}
- {{places}}
- {{doubts}} The search used the stream documents, not this work.
- A process includes startup, reading the file and printing.
- **The Vela program of these runs cannot read a document above 79,691,756 bytes.** It ends with exit code 70 and prints no message, because it reserves room for as many records as a document of that size can hold, and that no longer fits. Rust and Blood read such a document. The largest one on this page has 21,098,059 bytes. We found this after the runs.

[filter-one.json](filter-one.json) and [filter-two.json](filter-two.json) hold every sample, with the order of the programs and the hashes of inputs and binaries. Check this page against them with `python3 -B bench/homepage/streams/pages.py filter {{folder}} --check`. The [harness guide](../../homepage/streams/README.md) explains how to repeat the runs.
