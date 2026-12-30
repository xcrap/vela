# Search and command-line tools on Linux x86-64

We ran [self-hosted Vela `4ccd5a5`](https://github.com/xcrap/vela/commit/4ccd5a5b58129d083d9a5cf8ec57a8e4241534d7) against Rust 1.101.0, Blood 0.0.24 and the tools named in each row. The [complete timings](wall.json) contain 20 trials of five commands on each task, with output checks on every command. Each value is the median elapsed time in milliseconds. The JSON filter and column sum appear twice each on the website because each has two specialist comparisons. Both displays use the same underlying samples.

| Input | Vela | Blood | Rust | Other commands |
| --- | ---: | ---: | ---: | --- |
| 100,000 JSON events | 117.328 | 56.845 | 53.461 | jq 956.524, jaq 816.785 |
| 500,000 TSV rows | 52.209 | 53.037 | 54.013 | mawk 139.601, gawk 177.169 |
| 2,315 source files | 207.758 | 89.057 | 209.690 | earlier Vela 214.239, rg 110.985 |
| 10,000 files | 131.332 | 95.568 | 96.463 | earlier Vela 133.180, rg 127.707 |
| 500,000 log entries | 159.999 | 64.811 | 213.265 | rg 114.313, grep 230.612 |

The filter now reads the array in place and validates every field before printing the IDs in batches. A checked layout can compare short key prefixes directly. A changed layout goes back through the regular parser. Trailing object members such as `[],"rows":[]` are rejected. The [paired report](../paired.json) compares the new CLI with its previous build on the same array in a separate run. Source and folder have their previous build in the five-way run instead.

[Implementation and inputs](../../../homepage/README.md) records the query restrictions, log pattern, Blood version and source tree. The regular expression programs support a limited pattern grammar. The search uses one worker per command.

## Reproduce

From the repository root, follow the [Blood build instructions](../../../homepage/README.md#build-the-pinned-tools) to create `.build/homepage-blood`. Check out the pinned HTTP package for the regex row. Use a fresh baseline directory and report filename. The baseline uses its own compiler, runtime and CLI source. Use the same self-hosted driver for both builds.

```sh
export VELA_DRIVER=self-hosted
mkdir .build/search-original
git archive 0e6f7a1 | tar -xf - -C .build/search-original
(cd .build/search-original && ./vela build bench/homepage/cli.vel -o ../baseline-cli)
python3 -B bench/homepage/test_run.py
python3 -B bench/homepage/test_filter.py
python3 -B bench/homepage/test_search.py
python3 -B bench/homepage/test_regex.py
python3 -B bench/homepage/run.py --out .build/search --scale full --source-dir .build/homepage-blood/compiler \
    --blood-bin .build/homepage-blood/bin --baseline .build/baseline-cli --rivals \
    --rounds 20 --wall .build/search-wall.json
python3 -B bench/results/v0.9-linux-decimal/search/replay.py .build/search-wall.json
```

Omit `--wall` to check answers without reading clocks. Omit `--rivals` to run without the local tools. Select `filter column source folder` to build without the HTTP package. `--baseline` is optional and applies only to source and folder.

## Local tools

The host provided jq 1.7, mawk 1.3.4 (20250131) and GNU grep 3.11. The remaining tools came from [Debian packages](https://deb.debian.org/debian/pool/main/) for amd64. The [package checksums](packages.sha256) include their two supporting libraries. Extract them locally with `dpkg-deb -x` into one directory and prepend its `usr/bin` to `PATH` and `usr/lib/x86_64-linux-gnu` to `LD_LIBRARY_PATH`.

## Reading the report

All five implementations run once per task before timing. Python supplies the answers independently. Every run must exit successfully and match the expected output. Source and folder results allow traversal order differences and a leading `./`. Folder results may omit zero counts. All other output must match byte for byte.

Each task uses two complete ten-order cycles, balancing command position and immediately preceding command within each round. The report stores seconds including startup, file access and capturing stdout. Each sample excludes building, generating data and checking the answer. These are elapsed times on a shared machine and remain separate from strict CPU results. The replay script checks the stored orders, answer statuses and medians. To verify the actual command output again, run the harness.
