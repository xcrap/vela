# Vela benchmark dashboard

The [dashboard](main.vel) builds an offline HTML report with the [Vela UI kit](../../packages/vela-ui/README.md). The application results appear first. The app summary counts wins against the same rival in both runs. The Blood summary counts workloads where Vela recorded a lower median than both rivals twice. Ties are excluded. Each set of CPU comparisons has its own totals and filter. Expand **Blood BVR · all 41 workloads · wall time** for the separate elapsed-time measurements. No JavaScript or network access is required.

## Build the report

Run from the repository root with a matching set of reports. The preparation step reads the raw JSON and writes a compact input. It never runs a benchmark or modifies the snapshots.

```sh
mkdir -p .build
results=bench/results/v0.6-parallel
python3 apps/vela-dashboard/prepare.py "$results/kernels.json" \
  --kernel-repeat "$results/repeat.json" --web "$results/web.json" "$results/pool.json" \
  --web-repeat "$results/web-repeat.json" "$results/pool-repeat.json" \
  --apps "$results/apps.json" "$results/http.json" "$results/tcp.json" \
    "$results/fanout.json" "$results/structured.json" \
  --apps-repeat "$results/apps-repeat.json" "$results/http-repeat.json" "$results/tcp-repeat.json" \
    "$results/fanout-repeat.json" "$results/structured-repeat.json" \
  --full "$results/full.json" --full-repeat "$results/full-repeat.json" \
  --full-checks "$results/full-3.json" "$results/full-4.json" \
  --upstream "$results/upstream.json" --upstream-repeat "$results/upstream-repeat.json" \
  --replay "$results/extra.json" > .build/report.json
./vela build apps/vela-dashboard/main.vel -o .build/dashboard
.build/dashboard .build/report.json .build/report.html
```

Open `.build/report.html` directly. To serve the same page at [localhost on port 8080](http://127.0.0.1:8080/), run `.build/dashboard .build/report.json` without an output path. Stop with Ctrl-C and rerun after changing the report.

All supplements are optional. Omit `--full-checks` for two runs. With a third and fourth run, the dashboard also counts the workloads on which Vela led in all four. This requires four distinct collection times, identical builds and six measurement orders each. If a network workload is absent, omit its paths from both application runs. For a kernel-only report, run

```sh
python3 apps/vela-dashboard/prepare.py .build/candidate.json > .build/report.json
.build/dashboard .build/report.json .build/report.html
```

## Read the results

- **Applications** show median process CPU time, including startup. Tokens reads a JSON export. The network workloads cover HTTP GET, HTTP PATCH, a single binary TCP stream and four concurrent streams. All use loopback. Including the six CLI applications gives ten workloads and twenty comparisons with Blood and Rust. Expand **Application repeat** for the second run, checked against the first run’s environment, inputs and outputs. App and kernel totals each count two comparisons per workload, against Blood and Rust.
- **SQLite notebook server** shows CPU milliseconds per request on one worker and a pool of four. Each process serves one connection at a time. Both runs use the same database and expected response. The repeat also checks the setup, worker counts, warm-up and response hashes against the first run.
- **All 41 Blood workloads** show median wall time in milliseconds. Each process runs five calls after setup. The runner records the median for each process, then takes the median across run orders. Expand the second table to compare a fresh run of the same build. Shorter bars indicate less time within a row. These descriptive measurements are excluded from CPU verdicts.
- **Vela kernels** use thread CPU time. Expand **Kernel repeat** to see a second run with the same compiler, assembly, workload sources and thresholds. The separate three-workload Blood BVR comparison and its repeat retain their own verdicts. The C and PHP replay uses the kernel inputs. Expand **Method and toolchains** for version details.

[prepare.py](prepare.py) checks matching hardware and compiler versions for the CPU suites and verifies the native report fingerprint for the replay. [full_bvr.py](full_bvr.py) checks all 41 workload names and checksums, the Blood revision, machine and toolchain versions, run orders and wall-time medians. Run `python3 apps/vela-dashboard/test_dashboard.py` and `python3 packages/vela-ui/tests/ui.py` to validate the preparation step and native HTML renderer. Both test suites generate synthetic reports in temporary directories, so they also work before the first measurement.

## Explain the remaining CPU gaps

Run `python3 apps/vela-dashboard/gaps.py bench/results/v0.6-parallel` to print the comparisons without two strict wins. Each cell shows the change in median Vela CPU time relative to its rival, followed by the number of faster pairs over all non-tied pairs. A negative percentage favors Vela.

- **margin** means the median missed the required reduction (3% in this suite).
- **pairs** means Vela failed to establish a consistent lead with the corrected paired sign test.
- **win** marks the successful run when only one run passed.

This reads a complete snapshot made with `--repeat-apps --repeat-web`. It keeps each suite's own threshold and excludes the separate 41-workload wall-time table.
