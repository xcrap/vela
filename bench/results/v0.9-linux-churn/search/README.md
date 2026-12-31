# Search and command-line tools on Linux x86-64

We ran [self-hosted Vela `2459f8c`](https://github.com/xcrap/vela/commit/2459f8c94c316d4ee1252eaa1f5e55ce139f8947) against Rust 1.101.0, Blood 0.0.24 and the tools named in each row. The [complete timings](wall.json) contain 20 trials of five commands on each task, with output checks on every command. Each value is the median elapsed time in milliseconds. The JSON filter and column sum appear twice each on the website because each has two specialist comparisons. Both displays use the same underlying samples.

| Input | Vela | Blood | Rust | Other commands |
| --- | ---: | ---: | ---: | --- |
| 100,000 JSON events | 82.093 | 50.946 | 42.802 | jq 799.247, jaq 721.157 |
| 500,000 TSV rows | 61.134 | 47.797 | 46.002 | mawk 136.378, gawk 155.596 |
| 2,315 source files | 142.401 | 69.632 | 202.631 | earlier Vela 137.277, rg 113.157 |
| 10,000 files | 120.884 | 70.651 | 92.332 | earlier Vela 124.437, rg 117.848 |
| 500,000 log entries | 172.803 | 59.581 | 241.103 | rg 107.781, grep 184.396 |

The filter reads the original JSON array and validates every field before printing the IDs in batches. It checks packed prefixes on repeated fields and returns to the regular parser when the layout changes. The [paired report](../paired.json) compares two builds of this same filter in a separate run. The two searches include the earlier build in the five-way run.

[Implementation and inputs](../../../homepage/README.md) records the query restrictions, log pattern, Blood version and source tree. The regular expression programs support a limited pattern grammar. The search uses one worker per command.

## Directory scans on one CPU

We repeated the two directory scans on one logical CPU. The [repeat](clocks.json) alternates which build runs first and excludes one warm-up per worker and task. All commands read the same files and produce the same results as in the main comparison. Each row gives the median milliseconds per process and the number of pairs where the new build took less time.

| Task | Clock | Before | After | Change | Lower after |
| --- | --- | ---: | ---: | ---: | ---: |
| Source | Process CPU | 112.317 | 125.904 | +12.1% | 7/20 |
| Source | Elapsed | 128.546 | 147.468 | +14.7% | 7/20 |
| Folder | Process CPU | 93.890 | 103.820 | +10.6% | 7/20 |
| Folder | Elapsed | 99.905 | 110.457 | +10.6% | 6/20 |

Process CPU includes user and system time. Both clocks cover startup, file access and capturing output. The answer check runs after the timers stop. These pairs compare the two Vela versions in isolation. The five-way comparison above includes Rust, Blood and ripgrep in the rotation.

Replay with `python3 -B bench/results/v0.9-linux-churn/search/clocks.py`. To collect new samples after the commands below, pass `--run .build/search --baseline .build/baseline-cli --wall .build/search-wall.json --report .build/search-clocks.json`. The script checks the hashes of both binaries, the fixtures and Python’s reference answers before sampling. The repeat records the digest of the five-way report.

## Reproduce

From the repository root, follow the [Blood build instructions](../../../homepage/README.md#build-the-pinned-tools) to create `.build/homepage-blood`. Check out the pinned HTTP package for the regex row. Use a fresh baseline directory and report filename. The baseline uses its own compiler, runtime and CLI source. Use the same self-hosted driver for both builds.

```sh
export VELA_DRIVER=self-hosted
mkdir .build/search-original
git archive dadc86d | tar -xf - -C .build/search-original
(cd .build/search-original && ./vela build bench/homepage/cli.vel -o ../baseline-cli)
python3 -B bench/homepage/test_run.py
python3 -B bench/homepage/test_filter.py
python3 -B bench/homepage/test_search.py
python3 -B bench/homepage/test_regex.py
python3 -B bench/homepage/run.py --out .build/search --scale full --source-dir .build/homepage-blood/compiler \
    --blood-bin .build/homepage-blood/bin --baseline .build/baseline-cli --rivals \
    --rounds 20 --wall .build/search-wall.json
python3 -B bench/results/v0.9-linux-churn/search/replay.py .build/search-wall.json
```

Omit `--wall` to check answers without reading clocks. Omit `--rivals` to run without the local tools. Select `filter column source folder` to build without the HTTP package. `--baseline` is optional and applies only to source and folder.

## Local tools

The host provided jq 1.7, mawk 1.3.4 (20250131) and GNU grep 3.11. The remaining tools came from [Debian packages](https://deb.debian.org/debian/pool/main/) for amd64. The [package checksums](packages.sha256) include their two supporting libraries. Extract them locally with `dpkg-deb -x` into one directory and prepend its `usr/bin` to `PATH` and `usr/lib/x86_64-linux-gnu` to `LD_LIBRARY_PATH`.

## Reading the report

All five implementations run once per task before timing. Python supplies the answers independently. Every run must exit successfully and match the expected output. Source and folder results allow traversal order differences and a leading `./`. Folder results may omit zero counts. All other output must match byte for byte.

Each task uses two complete ten-order cycles, balancing command position and immediately preceding command within each round. The report stores seconds including startup, file access and capturing stdout. Each sample excludes building, generating data and checking the answer. These are elapsed times on a shared machine and remain separate from strict CPU results. The replay script checks the stored orders, answer statuses and medians. To verify the actual command output again, run the harness.
