# Writing JSON on Apple Silicon

Vela, Rust's serde_json, Blood and simdjson write JSON from strings, from selected fields and from whole documents. Every output has to equal Python's answer byte for byte. We made two separate runs of {{turns}} turns, a number fixed beforehand, at Vela revision `{{revision}}`. The [stream results](../v0.9-mac-json-streams/README.md) name the Mac and the versions of all tools.

Vela's JSON kernels are hand-written ARM64 assembly, not code from the Vela compiler.

{{headline}}

Times are medians of user and system CPU time for one pass over the document, for run one and run two. Each sample is the difference between a process with many passes and one with a single pass, so startup and reading the file cancel out. A win needs at least 3% less median CPU time and a repeatable lead over paired turns, in both runs. If a rival has several ways to do the same work, Vela has to beat each of them.

## Quote strings

Write lines of text as one JSON array of strings.

{{quote}}

## Filter records

The task is to validate the whole document and to write `id`, `name` and `score` of every record with an `age` of 60 or more. The raw programs copy the spelling of a field. The typed ones decode the value and write it again. Vela copies.

{{filter}}

## Remove whitespace

The task is to validate a document and to write it without whitespace.

{{minify}}

## Programs that check less

simdjson On-Demand skips the contents of fields it does not read, and `simdjson::minify` accepts invalid documents. We fixed before the runs that they do not decide whether Vela wins a row. The list at the top names their results all the same, and these are the numbers.

{{partial}}

## Malformed documents

We gave the same programs ten short documents, one mistake in each, and a valid document of the same layout that every program reads correctly. This was a separate check without timing. Most mistakes are in a field that the filter does not need.

{{malformed}}

[malformed.json](malformed.json) holds every result. A program that refuses all ten can still miss other mistakes. The [stream results](../v0.9-mac-json-streams/README.md) show what the programs do with long malformed documents.

## Limits

- {{background}} [conditions.txt](conditions.txt) holds these readings. The runs took place between {{from}} and {{to}} UTC. The one-minute load average ranged from {{load}} in that time. The reports hold the start and the load of every sample.
- Filtering and removing whitespace: Vela and Rust check the UTF-8 of a file once, when they read it, so their check is not part of these times. simdjson and Blood check it in every pass, except Blood's document reader and `simdjson::minify`, which never do. We did not measure what a check in every pass would cost Vela here. The [stream results](../v0.9-mac-json-streams/README.md#utf-8-checks) show it for other work.
- The two runs followed each other directly on the same Mac, so they show repeatability only.
- {{clock}}
- {{places}}
- The rivals use the build settings that were fastest on the stream documents. We did not search for better ones on this work. {{doubts}}
- The [harness guide](../../homepage/json/README.md) describes the inputs, the work of each program and how to repeat the runs.

[transforms-one.json](transforms-one.json) and [transforms-two.json](transforms-two.json) hold every sample and the hashes of inputs and binaries. Check this page against them with `python3 -B bench/homepage/streams/pages.py transforms {{folder}} --check`.
