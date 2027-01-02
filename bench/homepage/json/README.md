# Writing JSON

These programs write JSON in Vela, Rust, Blood and C++. Every output is
compared byte for byte with [Python's answer](corpora.py), after one round and
after three, before anything is measured.

| Work | Input | Output |
|---|---|---|
| `quote` | lines of text, read and split beforehand | one JSON array of strings |
| `filter` | compact records, 5 MB | `id`, `name` and `score` of every row with `age` of 60 or more |
| `minify` | records and irregular values with two-space indentation, `citm_catalog.json` | the same document without whitespace |

`quote` runs on plain ASCII, text in which one byte in four needs an escape,
multi-byte text, strings of 0 to 16 bytes, a mixture, and one string of 4 MB.

## Equal work

- Each program keeps one output buffer and clears it between rounds.
- `filter` and `minify` validate the whole document in Vela, Rust, Blood and
  the simdjson DOM parser, with one exception: Blood's document reader in
  `minify` accepts invalid UTF-8. simdjson On-Demand skips the contents of
  fields it does not read and `simdjson::minify` accepts invalid documents.
  These two are listed as checking less and never decide a verdict.
  [malformed.py](../streams/malformed.py) tests all of them on a Mac.
- The raw versions of `filter` copy the validated spelling of a field. The
  typed ones decode it and encode it again. Vela copies.
- The text holds no control bytes. Vela writes each as `\u00xx`, as
  [documented](../../../packages/vela-json/README.md), while the other
  libraries write `\n` for a newline, so their bytes differ.

`build.py DIR STREAMS --control` builds `vela-transform-utf8`, a control that
also checks the UTF-8 of the whole document in every round. Add it to a run with
`--also "vela utf8=DIR/vela-transform-utf8"`. The
[transforms page](../../results/v0.9-mac-json-transforms/README.md) shows two
such runs beside its published figures. To repeat them, write the date, the CPU
time of fseventsd and the load to `balanced-conditions.txt` before, between and
after the runs:

```sh
python3 bench/homepage/json/run.py .build/transform --case filter --case minify \
    --also "vela utf8=.build/control/vela-transform-utf8" --turns 24 --json balanced-one.json
```

Every case gets complete cycles of a balanced order. With 24 turns asked for, the
eight programs of `filter` get 24 and the seven of `minify` get 28.

## What is timed

The [runner](run.py) takes the counters of whole processes. The clock of a
process starts at its launch and stops at its exit. Each sample subtracts a
process with one round from a process with many and divides by the extra
rounds. On macOS, each program runs enough rounds to spend about 100 million
cycles. That leaves only complete rounds, from clearing the buffer to the last
byte of the output in it. These parts are in both processes and cancel out:

- starting the program and reading the file, which includes the UTF-8 check of
  Vela and Rust. The other programs that check it do so in every round
- for `quote`, splitting the text into strings. Rust and C++ borrow the lines,
  Vela and Blood copy them
- the first round, in which buffers and parsers grow to their final size
- validating the output as text in Vela and printing it

Every round of `filter` and `minify` parses the document again.

On Linux, use `--mib 128` to spread variation in startup and output over more work.
The default target is 16 MiB. All workers on the same input get the same
number of extra rounds, rounded down and limited to 4 through 400. Raw
differences can be negative from process noise and remain in the report.

## Run it

Build the [stream comparison](../streams/build.py) first. It downloads and
checks the pinned simdjson release and `citm_catalog.json`.

```sh
python3 bench/homepage/json/build.py .build/transform .build/streams
python3 bench/homepage/json/run.py .build/transform
python3 bench/homepage/json/run.py .build/transform --turns 20 --json .build/transform.json
```

The second command only checks the outputs. On macOS the third command reads
cycles from the process counters. A verdict uses the sign test and the 3%
margin of [the native suite](../../run.py). A published macOS run has 20 turns.
We fixed that number on 1 January 2027, before the first run that counts.

On Linux the same command reports median CPU nanoseconds per input byte.
The runner finishes each balanced rotation. With `--turns 20`, each worker
runs 20 turns for quoting, 24 for minifying and 28 for filtering. The report
stores the order for every turn. Use `--mib 128` for the published batches
and `--mib 1024` for the longer repeats.
The runner waits for each child and takes the difference in user and system
CPU time from `getrusage(RUSAGE_CHILDREN)`. It checks every output in each
pair and keeps all samples, including negative differences caused by noise.
These descriptive measurements stay out of the strict CPU score. Run
`python3 -B bench/homepage/json/test_run.py` to check the measurement code.
