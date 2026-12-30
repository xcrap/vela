# Source, log and command-line comparisons

The five tasks cover seven comparisons on [Blood’s homepage](https://github.com/anomalyco/blood/blob/c0fea6666a464cf9c1092e75efa5cd1d2ed9a2d3/site/app/ex_bench_gpu.blood). The JSON array filter runs against both jq and jaq. The TSV sum runs against both mawk and gawk. The three searches run against ripgrep. GNU grep with extended regular expressions also runs on the log. Each task includes Vela, Blood and Rust. The source and folder tasks include the earlier Vela executable from [5945b8a](https://github.com/xcrap/vela/commit/5945b8a64c48dc660f57b0902773c869e9e87144) for a same-host comparison.

## Measurements

The [raw report](wall.json) contains 20 serial rounds per task on Linux x86-64. All 25 preflight commands and all 500 timed commands matched their independent answers. The table gives median elapsed milliseconds per invocation.

| Task | Vela | Blood | Rust | Other commands |
| --- | ---: | ---: | ---: | --- |
| Source, 2,315 files | 219.846 | 76.696 | 201.835 | ripgrep 106.038, earlier Vela 729.160 |
| Folder, 10,000 files | 135.429 | 97.067 | 90.507 | ripgrep 127.837, earlier Vela 117.674 |
| Regex, 500,000 records | 217.345 | 55.797 | 204.393 | ripgrep 115.445, GNU grep 222.150 |
| JSON filter, 100,000 events | 202.329 | 47.734 | 45.374 | jq 793.201, jaq 937.497 |
| TSV sum, 500,000 rows | 82.606 | 81.296 | 99.161 | mawk 219.100, gawk 288.421 |

Against the earlier Vela executable, [the updated source search](https://github.com/xcrap/vela/commit/934ac88) took 69.8% less time by median and finished sooner in 19 of 20 rounds. Its median still exceeded Blood, Rust and ripgrep. Folder counting took 15.1% more time by median and finished sooner in 8 of 20 rounds. The folder task uses a separate counting path whose algorithm did not change. These measurements do not identify the cause of the slowdown. Both percentages compare the two medians.

Vela finished ahead of jq, jaq, mawk and gawk by median. It trailed Blood on all five tasks. Its only lower median than Rust was on the TSV sum, where Blood and Vela were close. The Vela regex command also trailed ripgrep and was close to GNU grep.

## Work and limits

- Source search prints matching lines with their path and line number. The new Vela code counts line breaks in skipped bytes in windows of at most 64 KiB. A partial trailing line carries across windows. The output buffer joins up to 128 lines and sends individual long lines directly. Folder counting skips the rest of each line after a hit. It reads arbitrary bytes. Vela requires NUL-free UTF-8 only for text it emits.
- The [upstream log generator](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/apps/bdev/bench/cli/corpus.blood) produces 500,000 records totaling 50,347,177 bytes. The [fixture generator](../../../homepage/full.py) checks its SHA-256. The pattern `svc-(0[0-9]|1[0-5]).*ms=[89][0-9]{2}` selects 28,166 entire lines in input order. The expected output is 2,835,982 bytes. Each search uses a single worker and writes to a pipe.
- The [Vela](../../../homepage/pattern.vel) and [Rust](../../../homepage/pattern.rs) matchers compile the supplied expression at startup. They handle two nonempty fixed-width ASCII expressions joined by one `.*` within a line. Each side supports literals, positive character classes and ranges, single-digit positive repetitions, and one optional trailing group of equal-width alternatives. Each side is bounded to 64 bytes and 64 alternatives. These small matchers cover the pinned task and have a much narrower grammar than general grep tools. The [Vela command](../../../homepage/regex.vel) uses the HTTP package’s local file API because the log exceeds the 16 MiB hosted `readBlob` limit. It reads a regular file up to 64 MiB in 1 MiB chunks and holds the whole input in memory. It makes no network requests.
- The compiler tree is from Blood 0.0.24. Historical charts can use other source revisions, tool versions and worker counts. Both JSON rivals receive the same array filter here. Blood’s CLI suite also uses jaq for a separate NDJSON projection.

## Reproduce

From the repository root, follow the [Blood build instructions](../../../homepage/README.md#build-the-pinned-tools) to create `.build/homepage-blood`. Check out the pinned HTTP package for the regex row. Use a fresh baseline directory and report filename. The baseline uses its own compiler, runtime and CLI source. Use the same self-hosted driver for both builds.

```sh
export VELA_DRIVER=self-hosted
mkdir .build/search-original
git archive 5945b8a64c48dc660f57b0902773c869e9e87144 | tar -xf - -C .build/search-original
(cd .build/search-original && ./vela build bench/homepage/cli.vel -o ../baseline-cli)
python3 -B bench/homepage/test_run.py
python3 -B bench/homepage/test_search.py
python3 -B bench/homepage/test_regex.py
python3 -B bench/homepage/run.py --scale full --source-dir .build/homepage-blood/compiler \
    --blood-bin .build/homepage-blood/bin --baseline .build/baseline-cli --rivals \
    --rounds 20 --wall .build/search-wall.json
python3 -B bench/results/v0.9-linux-homepage/search/replay.py .build/search-wall.json
```

Omit `--wall` to check answers without reading clocks. Omit `--rivals` to run without the local tools. Select `filter column source folder` to build without the HTTP package. `--baseline` is optional and applies only to source and folder.

## Local tools

The host provided jq 1.7, mawk 1.3.4 (20250131) and GNU grep 3.11. The remaining tools came from [Debian packages](https://deb.debian.org/debian/pool/main/) for amd64. The [package checksums](packages.sha256) include their two supporting libraries. Extract them locally with `dpkg-deb -x` into one directory and prepend its `usr/bin` to `PATH` and `usr/lib/x86_64-linux-gnu` to `LD_LIBRARY_PATH`.

## Reading the report

All five implementations run once per task before timing. Python supplies the answers independently. Every run must exit successfully and match the expected output. Source and folder results allow traversal order differences and a leading `./`. Folder results may omit zero counts. All other output must match byte for byte.

Each task uses two complete ten-order cycles, balancing command position and immediately preceding command within each round. The report stores seconds including startup, file access and capturing stdout. Each sample excludes building, generating data and checking the answer. These are elapsed times on a shared machine and remain separate from strict CPU results. The replay script checks the stored orders, answer statuses and medians. To verify the actual command output again, run the harness.
