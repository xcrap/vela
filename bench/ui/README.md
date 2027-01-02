# UI workload measurements

## Matched layout and text

The [clean checkout](../results/ui-m4-pro-matched-clean/README.md) recorded **15 wins in 15 comparisons** against BloodUI, GPUI and Rune on an Apple M4 Pro. A 3,000-row resize took 0.247 and 0.259 ms. Previously unseen order labels took 153.0 and 212.9 ns per label. Repeated labels took 13.0 and 12.4 ns. These results cover retained geometry and initialized-font shaping only. Full application frames, GPU execution, font loading, general multilingual shaping and input latency are outside this comparison.

| Implementation | Wins | Mixed | Losses | What changed |
|---|---:|---:|---:|---|
| [First measurement](../results/ui-m4-pro-matched-1/README.md) | 10 | 1 | 4 | Vela exported JSON during the text timer. That extra work makes these text timings unsuitable for direct comparison. |
| [Retained lines](../results/ui-m4-pro-matched-final/README.md) | 13 | 1 | 1 | All four adapters retain in-process layouts and export results after timing. New labels lost to Rune and had a mixed result against BloodUI. |
| [Independent glyphs](../results/ui-m4-pro-matched-glyphs/README.md) | 13 | 2 | 0 | Font analysis reduced the cost of new labels. The 30-row resize against BloodUI and repeated labels against Rune were mixed. |
| [Equal cells and batch shaping](../results/ui-m4-pro-matched-batch/README.md) | 15 | 0 | 0 | Reuse the measured number of flexible cells and collect handles through a single checked batch call. Only Vela reserved the full output capacity. |
| [Same capacity for all engines](../results/ui-m4-pro-matched-reserved/README.md) | 14 | 1 | 0 | All adapters reserve an output slot per input inside the timer. Repeated labels tied Rune in the first pass, missing the strict threshold. |
| [Adjacent labels](../results/ui-m4-pro-matched-shared/README.md) | 15 | 0 | 0 | Vela reuses the handle for a consecutive equal label within a checked batch. The capacity and measurement protocol stay the same. |
| [Clean checkout](../results/ui-m4-pro-matched-clean/README.md) | 15 | 0 | 0 | Repeat after merging compiler changes, including a vector update optimization. The UI sources, adapters and font match the adjacent-label run. |

Vela computes positions from cached advances only when the font's layout tables and Core Text probe allow independent glyphs. Other lines fall back to Core Text. The first 64 new labels included initial font analysis and took **1.72 and 0.85 ms per batch**. This falls in the same three warm-ups discarded for every engine. The warm-ups are in the [raw samples](../results/ui-m4-pro-matched-clean/results.json). Cold here means new strings with an initialized font. It does not describe the first use of a font.

The clean run used [Vela 86b68a4](https://github.com/xcrap/vela/tree/86b68a461617ca520c76073984a06ca166f2e6fe) with the [updated UI package](https://github.com/xcrap/vela-ui/commit/805492710337c6ad02fd1607114be21cc35839a5). Earlier runs used local changes. Their revision fields record the base commits at the start of each run. The source digests identify the actual benchmark adapters, desktop modules and native code. Recompute the medians and verdicts from the checked-in samples with the following commands. The second command also verifies that those local sources match the measured version.

```sh
python3 -B bench/ui/audit_matched.py bench/results/ui-m4-pro-matched-*/results.json
python3 -B bench/ui/audit_matched.py --sources bench/results/ui-m4-pro-matched-clean/results.json
```

Run the following after checking out the [pinned peers](#run-the-suite). The script stages source from Git outside each checkout, adds benchmark entry points, builds optimized binaries and reuses Cargo's target caches. It writes all medians, raw samples, source digests, toolchains and machine load to a new directory. Without `--strict` an ordinary timing loss produces a report and exits successfully. Invalid results always fail.

```sh
python3 -B bench/ui/test_matched.py
python3 -B bench/ui/matched.py .build/ui-peers .build/ui-matched --strict
```

[matched.py](matched.py) runs Vela, BloodUI, GPUI and Rune in sequence, then reverses the order in fresh processes. Every adapter reads Darwin's `CLOCK_THREAD_CPUTIME_ID` (16) immediately around the operation. For each pass, discard three warm-ups and compare medians of the next 21 samples. A win requires Vela time at most 97% of its peer in both passes. A loss uses the reciprocal rule. Two results within the margin are a tie. A disagreement between verdicts is mixed. This machine was under sustained load. Raw results show substantial variation even in CPU time.

* **Retained resize** uses [Vela](https://github.com/xcrap/vela-ui/blob/805492710337c6ad02fd1607114be21cc35839a5/desktop/resize_bench.vel), [BloodUI](matched/resize.blood), [GPUI](matched/gpui.rs) and [Rune](matched/rune.rs) layout APIs. Build a column with a 40-point header, rows of height 44 and five equal-width cells per row. Change the available width on every step, preserving the full height. Widths range from 1,100 through 1,475 in multiples of 25. Check the root, header and every row and cell after each resize. Child offsets in Vela and Rune are relative. The other APIs expose absolute bounds. No input, tree construction, fonts, clipping or display work is timed.
* **Order text** uses [Vela](https://github.com/xcrap/vela-ui/blob/805492710337c6ad02fd1607114be21cc35839a5/desktop/text_bench.vel), [BloodUI](matched/order_text.blood), [GPUI](matched/gpui_text.rs) and [Rune](matched/rune_text.rs). Load the same IBM Plex Sans Regular file from the pinned GPUI checkout at 16 points, scale 1. Each batch builds 64 single-line layouts from ten-digit order numbers. Cold means previously unseen strings with an initialized font. Warm repeats the same value. Input formatting happens before timing. Each adapter allocates its result vector with capacity for 64 entries and fills it inside the timer. The adapters check all ten glyph IDs against the font's digit map and each horizontal position against the 600-unit advance, with less than 0.1 point of rounding error. These numbers say nothing about multi-script fallback, paragraph wrapping, vertical layout or rasterization.

## Offscreen frames and complex text

The [frame and text suite](frames/) measures a GPU scene, a seat picker, a pixel editor, four multilingual label cases and a route list with changing words. The [clean repeat](../results/ui-m4-pro-offscreen-3/) and [expanded results](../results/ui-m4-pro-offscreen-2/) include all raw samples, mismatches and both clock verdicts. The [first run](../results/ui-m4-pro-offscreen-1/) predates the route workload and shared-event fence.

## Independent elapsed-time suites

The [first run](../results/ui-m4-pro-first/README.md) and [repeat](../results/ui-m4-pro-repeat/README.md) contain every observed row. All four harnesses ran serially on one Apple M4 Pro running macOS 27.2.1. The machine was busy throughout both runs. The first run recorded one-minute system load averages between 256 and 449 during the peer runs. The repeat records per-harness load averages in [machine.json](../results/ui-m4-pro-repeat/machine.json).

**The independent suites have no strict verdict.** These are wall-clock measurements from independent harnesses with different workloads, frame boundaries and output representations. The shared scenarios identify bottlenecks. A strict win requires matching results, equal work, thread CPU measurements and a repeatable advantage of at least 3% in every comparison.

On the repeat, the 3,000-row dashboard refresh took 23.87 ms in Vela and 3.59 ms in BloodUI. Median Vela layout time alone was 18.46 ms. That version built every row each frame. The current refresh case still builds the full tree. Hover, click and scroll retain validated geometry and rebuild clipped commands. The harness compares the updated view to a fresh build before collecting samples. The million-row virtual list generated a clipped display list in 0.017 ms, including construction and layout. Its frame time excludes the host. The Vela cold paragraph test took 1.073 ms, including the cost of transferring every glyph and position as JSON. Rune recorded 0.014 ms with in-process layout objects. Neither workload measures input-to-screen latency.

The [retained run](../results/ui-m4-pro-retained/README.md) includes all 40 Vela, 34 BloodUI, 21 GPUI and 16 Rune measurements. The 3,000-row full refresh regressed to 26.70 ms. Layout alone took 17.99 ms. Hover dropped from 24.13 to 0.27 ms. The subsequent [Vela-only runs](../results/ui-m4-pro-layout/README.md) measured 20.39 and 17.80 ms for the full refresh, including 15.16 and 10.82 ms for layout. The latest cold paragraph measurement was 0.153 ms versus 0.099 ms in the retained run. The much smaller new-label CPU benchmark does not include wrapping and serialization. All wall-clock figures are descriptive, with substantial variability under load.

## Scope of the results

| Group | Vela code and checks | Differences that still matter |
|---|---|---|
| Dashboard | Builds 30, 300 or 3,000 rows, 44 points high with a 40-point header. Tests refresh, hover, scroll and selection. Checks total height, viewport and command count. | Upstream dispatches simulated input and uses prebuilt order data. Vela generates more strings on each iteration, uses fewer nodes per row and stops at clipped geometry. The compile-only case traverses retained geometry while BloodUI compiles paint batches into quads. |
| Interactive rows | Builds every 20-point row and canvas, validates the command count and picks the third row. | The viewport is expanded to fit the rows. GPUI runs prepaint callbacks and draws colored quads. |
| Workspace | Builds a four-pane layout with two 2,000-line text buffers, project list, agent pane, tabs, selection and completion changes. | Synthetic text, editor model and interaction costs differ. Vela does not shape or paint the editor text in the frame workloads. |
| Lists and grids | Includes fixed and windowed lists, churn, eager and virtual grids, resizing, scrolling and split-panel springs. Checks content height for lists and grids. | Vela's rows have simpler content. The grid windows rows and retains all 50 columns. Each framework handles invalidation and clipping differently. |
| Editor and text | Alternates a checked UTF-8 splice with its inverse. Uses Core Text for cold shaping, a single-entry Vela cache for warm reads, and measured UTF-16 grapheme stops for vertical moves. | Vela edits a document in place in the model without mounting a platform editor. The current rewrap test reuses the Core Text typesetter and exports fresh runs on each width change. Rune retains shaped text and isolates line breaking. Paragraphs, widths, font selection and serialization differ. |
| Hit testing | Runs 256 deterministic points per batch, with active-only and passive picks on 240 rows. | Vela searches a y-axis index over clipped rectangular commands. Index construction is outside the repeated query timer. Other engines have different hit indices and event dispatch. |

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
