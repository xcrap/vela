# UI workload measurements

The [first run](../results/ui-m4-pro-first/README.md) and [repeat](../results/ui-m4-pro-repeat/README.md) contain every observed row. All four harnesses ran serially on one Apple M4 Pro running macOS 27.2.1. The machine was busy throughout both runs. The first run recorded one-minute system load averages between 256 and 449 during the peer runs. The repeat records per-harness load averages in [machine.json](../results/ui-m4-pro-repeat/machine.json).

**No strict verdict is available.** These are wall-clock measurements from independent harnesses with different workloads, frame boundaries and output representations. The shared scenarios identify bottlenecks. A strict win requires matching results, equal work, thread CPU measurements and a repeatable advantage of at least 3% in every comparison.

On the repeat, the 3,000-row dashboard refresh took 23.87 ms in Vela and 3.59 ms in BloodUI. Median Vela layout time alone was 18.46 ms. The benchmark builds every row each frame. The million-row virtual list generated a clipped display list in 0.017 ms, including construction and layout. Its frame time excludes the host. The Vela cold paragraph test took 1.073 ms, including the cost of transferring every glyph and position as JSON. Rune recorded 0.014 ms with in-process layout objects. Neither workload measures input-to-screen latency.

## Scope of the results

| Group | Vela code and checks | Differences that still matter |
|---|---|---|
| Dashboard | Builds 30, 300 or 3,000 rows, 44 points high with a 40-point header. Tests refresh, hover, scroll and selection. Checks total height, viewport and command count. | Upstream dispatches simulated input and uses prebuilt order data. Vela generates more strings on each iteration, uses fewer nodes per row and stops at clipped geometry. The compile-only case traverses retained geometry while BloodUI compiles paint batches into quads. |
| Interactive rows | Builds every 20-point row and canvas, validates the command count and picks the third row. | The viewport is expanded to fit the rows. GPUI runs prepaint callbacks and draws colored quads. |
| Workspace | Builds a four-pane layout with two 2,000-line text buffers, project list, agent pane, tabs, selection and completion changes. | Synthetic text, editor model and interaction costs differ. Vela does not shape or paint the editor text in the frame workloads. |
| Lists and grids | Includes fixed and windowed lists, churn, eager and virtual grids, resizing, scrolling and split-panel springs. Checks content height for lists and grids. | Vela's rows have simpler content. The grid windows rows and retains all 50 columns. Each framework handles invalidation and clipping differently. |
| Editor and text | Alternates a checked UTF-8 splice with its inverse. Uses Core Text for cold shaping, a single-entry Vela cache for warm reads, and measured UTF-16 grapheme stops for vertical moves. | Vela edits a document in place in the model without mounting a platform editor. Its rewrap test requests fresh runs on each width change. Rune retains shaped text and isolates line breaking. Paragraphs, widths, font selection and serialization differ. |
| Hit testing | Runs 256 deterministic points per batch, with active-only and passive picks on 240 rows. | Vela searches clipped rectangular commands. Other engines have different hit indices and event dispatch. |

## Run the suite

Use a full Vela checkout on Apple Silicon. Install the Xcode command line tools, Blood 0.0.25, and the Rust 1.101.0 toolchain. The comparison uses [Mail-0/BloodUI](https://github.com/Mail-0/BloodUI/tree/abb49de135d6be92ccf26517632d251e147f651f), [GPUI](https://github.com/zed-industries/gpui/tree/e7aeb804605e8b220d0213e47617e23a5c258b3b) and [Rune](https://github.com/anomalyco/rune/tree/43e2e37e6f8414d668d487ba6b7d4f499924f653). Build all peers ahead of timing. Choose an unused directory for every run.

```sh
mkdir -p .build/ui-peers
cd .build/ui-peers
git clone https://github.com/Mail-0/BloodUI.git
git clone https://github.com/zed-industries/gpui.git
git clone https://github.com/anomalyco/rune.git
git -C BloodUI checkout --detach abb49de135d6be92ccf26517632d251e147f651f
git -C gpui checkout --detach e7aeb804605e8b220d0213e47617e23a5c258b3b
git -C rune checkout --detach 43e2e37e6f8414d668d487ba6b7d4f499924f653
(cd BloodUI && blood pkg fetch)
(cd rune && cargo +1.101.0 build --locked --profile perf -p perf-bench)
(cd gpui && cargo +1.101.0 bench --locked -p gpui_platform --features bench-support --bench dashboard_table --bench realistic_ui --no-run)
cd ../..
./vela run packages/vela-ui/desktop/engine_test.vel
python3 -B bench/ui/run.py .build/ui-peers .build/ui-run-1
python3 -B bench/ui/run.py .build/ui-peers .build/ui-run-2
```

[run.py](run.py) checks source revisions, runs BloodUI's nine GPUI conformance cases, then runs each benchmark executable serially. [report.py](report.py) rejects missing, duplicate and invalid rows. It converts Criterion median point estimates, Blood medians and Rune's per-operation medians to nanoseconds. The Markdown tables use milliseconds. Each results directory keeps the Vela stages and microbenchmark checksums in `vela.json`, the peer summaries in `blood.json` and `rune.json`, and the Criterion samples and confidence intervals in `results.json`. The first run used the same pinned binaries through individual commands. The repeat used the orchestration script. Both measured the local compiler and UI changes before commit. The repeat also includes a cache invalidation fix for switching between a row and a grid.

To isolate a Vela workload, run `./vela ui bench --case dashboard_table_3000_refresh --samples 11 --json .build/ui-dashboard.json`. Each command builds once before starting measurements. Vela discards three warm-up iterations. Blood uses its optimized build with 10 samples, Rune uses its perf profile with 11 runs, and GPUI uses each benchmark's Criterion settings. Compare native AppKit mount time separately with `./vela ui profile`.
