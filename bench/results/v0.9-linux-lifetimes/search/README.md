# Search and command-line tools on Linux x86-64

We ran [self-hosted Vela `dadc86d`](https://github.com/xcrap/vela/commit/dadc86d2896a9be53ceafa82b24f49b98641b936) against Rust 1.101.0, Blood 0.0.24 and the tools named in each row. The [complete timings](wall.json) contain 20 trials of five commands on each task, with output checks on every command. Each value is the median elapsed time in milliseconds. The JSON filter and column sum appear twice each on the website because each has two specialist comparisons. Both displays use the same underlying samples.

| Input | Vela | Blood | Rust | Other commands |
| --- | ---: | ---: | ---: | --- |
| 100,000 JSON events | 70.684 | 43.579 | 36.672 | jq 695.888, jaq 587.660 |
| 500,000 TSV rows | 49.797 | 41.343 | 42.113 | mawk 120.196, gawk 145.604 |
| 2,315 source files | 132.407 | 56.088 | 196.488 | earlier Vela 113.508, rg 90.859 |
| 10,000 files | 114.879 | 74.450 | 84.018 | earlier Vela 123.091, rg 106.635 |
| 500,000 log entries | 163.869 | 49.750 | 202.340 | rg 94.737, grep 208.533 |

The filter reads the original JSON array and validates every field before printing the IDs in batches. It checks packed prefixes on repeated fields and returns to the regular parser when the layout changes. The [paired report](../paired.json) compares two builds of this same filter in a separate run. The two searches include the earlier build in the five-way run.

[Implementation and inputs](../../../homepage/README.md) records the query restrictions, log pattern, Blood version and source tree. The regular expression programs support a limited pattern grammar. The search uses one worker per command.

## Directory scans on one CPU

We repeated the two directory scans on one logical CPU. The [repeat](clocks.json) alternates which build runs first and excludes one warm-up per worker and task. All commands read the same files and produce the same results as in the main comparison. Each row gives the median milliseconds per process and the number of pairs where the new build took less time.

| Task | Clock | Before | After | Change | Lower after |
| --- | --- | ---: | ---: | ---: | ---: |
| Source | Process CPU | 106.712 | 96.320 | -9.7% | 11/20 |
| Source | Elapsed | 127.060 | 112.332 | -11.6% | 11/20 |
| Folder | Process CPU | 112.177 | 102.227 | -8.9% | 12/20 |
| Folder | Elapsed | 120.942 | 112.391 | -7.1% | 12/20 |

Process CPU includes user and system time. Both clocks cover startup, file access and capturing output. The answer check runs after the timers stop. These pairs compare the two Vela versions in isolation. The five-way comparison above includes Rust, Blood and ripgrep in the rotation.

Replay with `python3 -B bench/results/v0.9-linux-lifetimes/search/clocks.py`. To collect new samples after the commands below, pass `--run .build/search --baseline .build/baseline-cli --wall .build/search-wall.json --report .build/search-clocks.json`. The script checks the hashes of both binaries, the fixtures and Python’s reference answers before sampling. The repeat records the digest of the five-way report.

## Reproduce

From the repository root, follow the [Blood build instructions](../../../homepage/README.md#build-the-pinned-tools) to create `.build/homepage-blood`. Check out the pinned HTTP package for the regex row. Use a fresh baseline directory and report filename. The baseline uses its own compiler, runtime and CLI source. Use the same self-hosted driver for both builds.

```sh
export VELA_DRIVER=self-hosted
mkdir .build/search-original
git archive 1d1dc25 | tar -xf - -C .build/search-original
(cd .build/search-original && ./vela build bench/homepage/cli.vel -o ../baseline-cli)
python3 -B bench/homepage/test_run.py
python3 -B bench/homepage/test_filter.py
python3 -B bench/homepage/test_search.py
python3 -B bench/homepage/test_regex.py
python3 -B bench/homepage/run.py --out .build/search --scale full --source-dir .build/homepage-blood/compiler \
    --blood-bin .build/homepage-blood/bin --baseline .build/baseline-cli --rivals \
    --rounds 20 --wall .build/search-wall.json
python3 -B bench/results/v0.9-linux-lifetimes/search/replay.py .build/search-wall.json
```

Omit `--wall` to check answers without reading clocks. Omit `--rivals` to run without the local tools. Select `filter column source folder` to build without the HTTP package. `--baseline` is optional and applies only to source and folder.

## Local tools

The host provided jq 1.7, mawk 1.3.4 (20250131) and GNU grep 3.11. The remaining tools came from [Debian packages](https://deb.debian.org/debian/pool/main/) for amd64. The [package checksums](packages.sha256) include their two supporting libraries. Extract them locally with `dpkg-deb -x` into one directory and prepend its `usr/bin` to `PATH` and `usr/lib/x86_64-linux-gnu` to `LD_LIBRARY_PATH`.

## Reading the report

All five implementations run once per task before timing. Python supplies the answers independently. Every run must exit successfully and match the expected output. Source and folder results allow traversal order differences and a leading `./`. Folder results may omit zero counts. All other output must match byte for byte.

Each task uses two complete ten-order cycles, balancing command position and immediately preceding command within each round. The report stores seconds including startup, file access and capturing stdout. Each sample excludes building, generating data and checking the answer. These are elapsed times on a shared machine and remain separate from strict CPU results. The replay script checks the stored orders, answer statuses and medians. To verify the actual command output again, run the harness.
