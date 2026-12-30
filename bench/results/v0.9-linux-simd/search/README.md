# Search and command-line tools on Linux x86-64

We ran [self-hosted Vela `0c3a7cf`](https://github.com/xcrap/vela/commit/0c3a7cf89b8ca84ef35ba3534d1d584842dfd364) against Rust 1.101.0, Blood 0.0.24 and the tools named in each row. The [complete timings](wall.json) contain 20 trials of five commands on each task, with output checks on every command. Each value is the median elapsed time in milliseconds. The JSON filter and column sum appear twice each on the website because each has two specialist comparisons. Both displays use the same underlying samples.

| Input | Vela | Blood | Rust | Other commands |
| --- | ---: | ---: | ---: | --- |
| 100,000 JSON events | 81.348 | 61.645 | 54.371 | jq 1018.024, jaq 1098.349 |
| 500,000 TSV rows | 64.401 | 48.938 | 50.233 | mawk 141.320, gawk 170.324 |
| 2,315 source files | 213.790 | 77.112 | 235.914 | earlier Vela 212.492, rg 140.259 |
| 10,000 files | 133.661 | 85.946 | 95.654 | earlier Vela 144.299, rg 137.728 |
| 500,000 log entries | 197.662 | 69.970 | 330.126 | rg 147.516, grep 241.397 |

The filter reads the array in place and validates every field before printing the IDs in batches. It packs short row prefixes and uses an unsigned digit scan on repeated fields. A changed layout goes back through the regular parser. Trailing object members such as `[],"rows":[]` are rejected. The [paired report](../paired.json) compares the new CLI with its previous build on the same array in a separate run. Source and folder include the previous build in the five-way run.

[Implementation and inputs](../../../homepage/README.md) records the query restrictions, log pattern, Blood version and source tree. The regular expression programs support a limited pattern grammar. The search uses one worker per command.

## Reproduce

From the repository root, follow the [Blood build instructions](../../../homepage/README.md#build-the-pinned-tools) to create `.build/homepage-blood`. Check out the pinned HTTP package for the regex row. Use a fresh baseline directory and report filename. The baseline uses its own compiler, runtime and CLI source. Use the same self-hosted driver for both builds.

```sh
export VELA_DRIVER=self-hosted
mkdir .build/search-original
git archive c65a370 | tar -xf - -C .build/search-original
(cd .build/search-original && ./vela build bench/homepage/cli.vel -o ../baseline-cli)
python3 -B bench/homepage/test_run.py
python3 -B bench/homepage/test_filter.py
python3 -B bench/homepage/test_search.py
python3 -B bench/homepage/test_regex.py
python3 -B bench/homepage/run.py --out .build/search --scale full --source-dir .build/homepage-blood/compiler \
    --blood-bin .build/homepage-blood/bin --baseline .build/baseline-cli --rivals \
    --rounds 20 --wall .build/search-wall.json
python3 -B bench/results/v0.9-linux-simd/search/replay.py .build/search-wall.json
```

Omit `--wall` to check answers without reading clocks. Omit `--rivals` to run without the local tools. Select `filter column source folder` to build without the HTTP package. `--baseline` is optional and applies only to source and folder.

## Local tools

The host provided jq 1.7, mawk 1.3.4 (20250131) and GNU grep 3.11. The remaining tools came from [Debian packages](https://deb.debian.org/debian/pool/main/) for amd64. The [package checksums](packages.sha256) include their two supporting libraries. Extract them locally with `dpkg-deb -x` into one directory and prepend its `usr/bin` to `PATH` and `usr/lib/x86_64-linux-gnu` to `LD_LIBRARY_PATH`.

## Reading the report

All five implementations run once per task before timing. Python supplies the answers independently. Every run must exit successfully and match the expected output. Source and folder results allow traversal order differences and a leading `./`. Folder results may omit zero counts. All other output must match byte for byte.

Each task uses two complete ten-order cycles, balancing command position and immediately preceding command within each round. The report stores seconds including startup, file access and capturing stdout. Each sample excludes building, generating data and checking the answer. These are elapsed times on a shared machine and remain separate from strict CPU results. The replay script checks the stored orders, answer statuses and medians. To verify the actual command output again, run the harness.
