# GPU frames, headless apps and multilingual text

Run on Apple Silicon with Metal, the macOS Supplemental Arial font, Command Line Tools, the pinned Blood and Rust toolchains and the clean peer checkouts listed in [the UI comparison](../). Run only one timing suite at a time. Choose a new output directory for each run.

```sh
python3 -B bench/ui/test_frames.py
python3 -B bench/ui/frames.py .build/ui-peers .build/ui-frames --strict
```

The runner stages the pinned sources with Git archive. The adapters add entry points and local build dependencies. BloodUI links its locked ui package's Metal renderer through [a thin bridge](blood.m). [GPUI](gpui.rs) uses a real bench window, a Scene and its headless platform renderer. [Rune](rune.rs) uses LayoutStore, Renderer and Offscreen over Metal. [Vela](https://github.com/xcrap/vela-ui/blob/main/desktop/frames_bench.vel) uses the desktop layout and offscreen APIs. The two Rust drivers share [one input loop](common.rs). Vela and Blood implement the same sequence in their own languages.

## Timings and checks

Each executable runs once in forward order and again in reverse order. Every case includes three warm-ups and 21 measured samples per pass. The report retains warm-ups, every sample, both medians, device and toolchain details, source hashes and the machine load at launch. Frame clocks start after generating pointer coordinates and stop once the entire frame is in CPU-readable memory. Text clocks cover shaping all 32 prepared labels and retaining positioned output. The reference checks, JSON conversion and file I/O happen outside the timers. The calling-thread CPU clock excludes GPU execution and other threads. Uptime includes waits. Neither measures scanout.

A win requires a median at least 3% faster in both passes. A loss uses the reverse criterion. Two close results are a tie and inconsistent results are mixed. The strict command fails unless all pairs win on both clocks. A reference mismatch in either pass, including warm-up, leaves the entire affected pair unranked on both clocks. Missing or duplicate samples abort the report. An alternative shaping convention can produce a mismatch even when its visual result is acceptable.

## Three offscreen workloads

1. **GPU** builds and submits 769 opaque rectangles at scale one, with a black background and 32 × 24 checkerboard cells that invert every frame. All engines precompute fixed bounds before the timer.
2. **Seat picker** hit-tests the previous bounds, toggles one persistent seat and switches the grid between 640 and 512 points wide. The timer includes computing fresh layout and extracting bounds before drawing the entire scene.
3. **Pixel editor** inverts every cell in a drag rectangle between successive pointer hits, starting at the upper left. It uses the same layout and render contract.

Each uses a 640 × 384 target. The Python oracle checks all 17,694,720 pixels per engine per pass, including the empty strip after a resize. Black, white and green are invariant under red and blue channel exchange. Vela uses a linear shared Metal surface and a completion fence, so the finished frame is directly CPU-addressable. Backends that require a staging copy include its cost. Input begins at the application handler. These headless workloads exclude OS event delivery, startup, text and display presentation. They do not measure Vela Admin or general GPU throughput.

## Five text workloads

All engines use regular Arial at 20 points, a single unwrapped line and fresh input strings. The reference program verifies the registered font against the same font file. The four label cases include Latin, Greek and Cyrillic in one line, decomposed accents, Hebrew and Arabic. Each ends with a changing seven-digit number. Vela can reuse positioned runs when the varied digits are provably interchangeable. The routes workload changes the words themselves across 768 distinct combinations of Portuguese, Greek and Arabic place names. It has no numeric suffix.

The independent [Core Text reference](reference.m) generates full visual glyph sequences. Each engine must match every glyph ID, x position and baseline-relative y position within 0.1 point. A line-wide difference in baseline origin is allowed. Core Text is also the fallback in Vela and the oracle therefore specifies macOS shaping conventions. This comparison does not test rasterization, paragraph wrapping, IME handling or caret navigation.

## Measurements

The [initial run](../../results/ui-m4-pro-offscreen-1/) used command-buffer completion and the four changing-number label cases. The [expanded run](../../results/ui-m4-pro-offscreen-2/) adds the route labels and a shared Metal event. Both snapshots were taken during development. Their source digests capture the measured working trees. These results belong to the specified machine and workload, with visible contention in the elapsed-time samples.

## Clean checkout repeat

The [pinned repeat](../../results/ui-m4-pro-offscreen-3/) used workspace `983dd619` and Vela UI `3be56c05`. The working tree was clean. All source hashes were rechecked after measurement. Every engine returned the same full frame digest in both passes. The host had substantial background load, recorded at each launch.

| Clock | Repeatable wins | Mixed | Ties | Repeatable losses | Unranked |
|---|---:|---:|---:|---:|---:|
| Calling-thread CPU | 17 | 2 | 0 | 0 | 5 |
| Elapsed | 16 | 3 | 0 | 0 | 5 |

The routes case against GPUI and Rune was mixed on both clocks. The seat picker against BloodUI was mixed on elapsed time. The five unranked pairs were the Greek-containing label against GPUI and Rune and the combining marks, Arabic and route labels against BloodUI. These counts apply only to this eight-case suite. The strict gate failed.
