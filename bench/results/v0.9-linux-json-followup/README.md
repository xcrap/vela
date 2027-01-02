# Linux x86-64 JSON strings, small documents and register loops

On a shared AMD EPYC 9V74, [Vela 4bddf3c1](https://github.com/xcrap/vela/commit/4bddf3c1827f5fe39eecf02e0e6df7b9c5740ff6) took **20.3% and 19.9% less time than Blood on GSoC**. Vela also beat Rust and simdjson on GSoC and all three readers on Canada. On CITM, Vela beat Rust and simdjson. The second median gap to Blood was 10.3% and the median absolute deviation of paired ratios was 15.2%. The comparison with Blood is inconclusive.

## Complete parsing

The two numbers in each cell are independent medians, in run order. We used the same Blood 0.0.24, Rust 1.101.0 and simdjson 5.4.1 binaries throughout. Every invocation had to reproduce all 13 totals from Python. They include hashes of decoded strings and keys, their lengths and a wrapping sum of binary64 bit patterns. Each reader validates UTF-8 on **every pass**. Vela also validates and copies the input once at load time. See [validation differences](../../../packages/vela-json/VALIDATION.md) for cases such as escaped NUL and unmatched surrogates.

| Document | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018.json | ms | 5.0277 / 5.1383 | 6.3118 / 6.4188 | 8.8482 / 8.6818 | 7.9465 / 7.8022 | win | win | win |
| canada.json | ms | 2.8727 / 2.3177 | 3.6538 / 3.2104 | 8.4574 / 8.5380 | 4.7129 / 4.7377 | win | win | win |
| citm_catalog.json | ms | 1.1842 / 1.1590 | 1.4521 / 1.2928 | 3.0492 / 2.8328 | 1.8397 / 1.7300 | noise | win | win |
| small-empty.json | ns | 21.2 / 17.3 | 22.7 / 19.8 | 12.7 / 11.5 | 4.0 / 33.6 | noise | noise | noise |
| small-decimal.json | ns | 37.0 / 35.8 | 36.6 / 39.7 | 33.4 / 33.5 | 60.5 / 32.8 | noise | noise | noise |
| small-exponent.json | ns | 42.4 / 45.1 | 44.4 / 53.7 | 48.2 / 43.2 | 80.6 / 61.6 | noise | noise | win |
| small-point.json | ns | 95.1 / 76.6 | 86.3 / 89.6 | 64.8 / 137.8 | 33.5 / 104.8 | noise | noise | noise |
| small-eight.json | ns | 186.6 / 173.7 | 210.4 / 118.2 | 216.9 / 206.5 | 264.7 / 210.1 | noise | noise | noise |
| small-message.json | ns | 255.9 / 214.1 | 366.9 / 304.3 | 722.6 / 624.0 | 464.9 / 379.4 | win | win | win |
| small-order.json | ns | 793.1 / 876.8 | 1246.2 / 1097.1 | 2958.9 / 2160.3 | 1591.3 / 1371.0 | win | win | win |
| small-800.json | ns | 1781.0 / 1318.4 | 2264.3 / 1765.7 | 3148.9 / 2517.7 | 2156.1 / 1914.6 | win | win | win |
| small-3200.json | ns | 6595.5 / 5758.6 | 8087.0 / 7272.5 | 11193.7 / 10643.7 | 8290.8 / 7701.3 | win | win | noise |
| CITM (12 passes) | ms | 1.0998 / 1.2013 | 1.2233 / 1.4250 | 2.5769 / 2.7022 | 1.6925 / 2.0620 | noise | win | win |
| compact.json | ms | 0.6897 / 0.6597 | 0.9406 / 0.9687 | 1.5413 / 1.4995 | 1.4665 / 1.3582 | win | win | win |
| sides.json | ms | 0.1307 / 0.1224 | 0.3681 / 0.3689 | 0.5566 / 0.7198 | 0.6515 / 0.8010 | win | win | win |
| ties.json | ms | 0.1309 / 0.2111 | 0.4096 / 0.6257 | 0.6688 / 0.8125 | 0.9746 / 1.2473 | win | win | win |

We rotated all four programs over 24 turns per run, with only one measured process at a time under the [machine-wide lock](../../lock.py). A win requires a median at least 3% lower in each run, a two-sided paired sign test below 5% and a gap exceeding the median absolute deviation of paired ratios. The reverse counts as a loss. Noise includes failed spread or sign checks and nonpositive samples. Close means the 3% margin was missing. Split means the two remaining verdicts differed.

- The three full files count wall time from process launch through exit, including input and output. GSoC and Canada use 20 passes per process, CITM 30.
- The nine small documents use child CPU time per pass. The [standard harness](../../homepage/streams/linux_streams.py) targets 20 ms per worker. It subtracts the CPU time of a single-pass process from the batch and divides by the extra passes. All samples, including negative differences, are retained.
- The last four rows are [separate profiles](../../homepage/streams/linux_profile.py). CITM and its whitespace-stripped equivalent use 12 passes. The two arrays of 1,024 binary64 midpoints use eight. One array lands just to either side of the rounding boundary and the other hits it exactly.

## Checking small batches

Calibration on this host sometimes mistook startup variation for parsing cost. In the first run, simdjson did 2,623 additional passes on the empty array and 11 of the 24 differences were nonpositive. This makes its apparent 4.0 ns median unreliable.

For a separate control we set the same batch size for all four readers from document size alone, using `32_000_000 // (16 + 2 * bytes)` extra passes. The empty array therefore gets 1,600,000 extra passes. We repeated all nine documents in the same balanced order, using the same binaries, validation, subtraction and verdict tests. The primary table above retains its original results.

| Document | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| small-empty.json | ns | 19.4 / 19.5 | 21.1 / 19.7 | 10.4 / 11.9 | 32.3 / 33.8 | noise | loss | win |
| small-decimal.json | ns | 27.9 / 35.0 | 33.5 / 36.6 | 29.9 / 27.5 | 59.1 / 59.4 | noise | noise | win |
| small-exponent.json | ns | 36.6 / 37.3 | 43.5 / 45.6 | 40.7 / 46.7 | 59.4 / 63.7 | noise | noise | win |
| small-point.json | ns | 70.6 / 74.9 | 90.7 / 90.1 | 104.6 / 118.8 | 107.3 / 119.6 | noise | win | win |
| small-eight.json | ns | 154.7 / 150.9 | 165.1 / 190.7 | 204.7 / 201.4 | 223.8 / 225.5 | noise | win | win |
| small-message.json | ns | 186.9 / 203.5 | 278.6 / 286.6 | 587.9 / 632.5 | 396.3 / 356.1 | win | win | win |
| small-order.json | ns | 809.6 / 713.0 | 1089.4 / 1009.5 | 2326.8 / 2175.8 | 1392.4 / 1361.6 | win | win | win |
| small-800.json | ns | 1469.6 / 1329.0 | 1929.7 / 1857.1 | 2556.4 / 2610.4 | 1994.0 / 1926.4 | win | win | win |
| small-3200.json | ns | 5843.8 / 5922.9 | 8158.6 / 7382.2 | 10106.0 / 9628.0 | 7306.7 / 7967.4 | win | win | win |

The control had no nonpositive samples. Rust won on the empty array. Even with the traversal frame removed, the Vela driver still calls the UTF-8 validator, the traversal and two whitespace checks per pass. The single decimal and single exponent were inconclusive against Rust and Blood. The message, order and both larger decimal arrays beat all three rivals in the control. Only the message, order and 800-byte case cleared all three in the primary runs.

## Changes and boundaries

- [Short ASCII](https://github.com/xcrap/vela/commit/77c9d199) uses scratch registers for checked ranges shorter than 64 bytes. Any high bit sends the entire range to the ordinary decoder. Guard-page tests put each length against both ends of a readable page. The [JSON whitespace call](https://github.com/xcrap/vela/commit/9783feea) can return a cursor at or beyond the end without touching an input byte.
- [Empty containers and compact numeric roots](https://github.com/xcrap/vela/commit/5af3a25a) can finish before the general traversal frame is allocated. The [128-byte bound](https://github.com/xcrap/vela/commit/78d3c8af) limits work repeated after a failed array speculation. Tests inject incorrect commits at the two sides of the cutoff. The caller still checks trailing data.
- The [string reader](https://github.com/xcrap/vela/commit/6354fe6e) keeps 128 slots for long values within one traversal. A prefix selects a candidate. Reuse requires equality of **every raw byte including both quotes** with a previously validated string. Collisions and truncated spans return to the ordinary reader. This increases the general traversal frame from 240 to 3,344 bytes regardless of depth. Tests compare all cuts of repeated escaped values and single-byte changes with Python and plain Vela, including forced SSE2 and a deliberately wrong decoded length.

## Strict kernel comparisons

[Two-arm loops](https://github.com/xcrap/vela/commit/9ca990ba) can duplicate a bounded common tail to avoid jumping to the next comparison from both arms. [Wrapping signed magnitude](https://github.com/xcrap/vela/commit/4bddf3c1) uses a negation and conditional move when the operands and control flow permit it. Tests include signed minimum, zero, maximum, independent entries and the displacement limits. Hardware instruction counting was unavailable on this host.

Vela cleared both rivals on **8 of 13** kernels in both runs. The strict gate failed twice. All 819 edge cases and every timed answer matched in each run. Numbers are median thread CPU milliseconds per call. A single verdict applies to both runs. Separate verdicts are in run order. The kernel harness uses its own family-wise significance threshold and 3% margin.

Hailstone still depends on the previous step for every update. Rust had lower medians on both Hailstone and Window in both runs, with too much variation for a verdict. Signed and Remainder had lower medians in Vela but failed at least one significance check. Smooth changed order against Rust. The short loop transformations do not change the data dependencies in the sliding sum or floating-point chain.

| Kernel | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| fib | 0.828 / 0.798 | 3.047 / 3.109 | 2.875 / 3.122 | win | win |
| lcg | 0.258 / 0.321 | 0.748 / 0.851 | 0.743 / 0.824 | win | win |
| remainder | 5.358 / 5.988 | 5.955 / 7.056 | 6.568 / 8.014 | inconclusive | win / inconclusive |
| hailstone | 2.613 / 2.664 | 2.364 / 2.791 | 2.149 / 2.301 | inconclusive | inconclusive |
| strings | 0.827 / 0.876 | 2.629 / 2.848 | 3.676 / 4.036 | win | win |
| structs | 4.218 / 4.777 | 5.431 / 6.201 | 5.529 / 6.828 | win | win |
| heap | 1.283 / 1.402 | 3.016 / 3.779 | 3.001 / 3.073 | win | win |
| modules | 0.063 / 0.087 | 0.637 / 0.784 | 0.591 / 0.734 | win | win |
| signed | 2.189 / 2.457 | 2.370 / 2.641 | 2.373 / 2.813 | inconclusive | inconclusive |
| smooth | 3.407 / 3.470 | 3.476 / 3.529 | 3.303 / 3.546 | inconclusive | inconclusive |
| window | 3.075 / 3.389 | 3.017 / 3.205 | 3.033 / 3.036 | inconclusive | inconclusive |
| counts | 2.511 / 2.515 | 4.340 / 4.645 | 3.785 / 3.794 | win | win |
| packets | 1.041 / 0.896 | 1.869 / 1.731 | 1.662 / 1.818 | win | win |

## Reproduction and raw data

Build the [pinned stream harness](../../homepage/streams/README.md#checked-linux-comparisons) in a fresh directory using the measured code. This report and its [control script](short_control.py) were added in a later results-only commit. Set `d` to that directory, `b=bench/homepage/streams`, and `r=bench/results/v0.9-linux-json-followup`. The two full runs and the extra controls used this order.

```sh
for turn in first second
do
    python3 -B "$b/linux_streams.py" "$d" --json "$d/$turn-checked.json"
    python3 -B "$b/linux_profile.py" "$d" --json "$d/$turn-profile.json"
    command=bench
    if [ "$turn" = second ]; then command=verify; fi
    python3 -B bench/lock.py ./vela "$command" --json "$d/$turn-cpu.json"
done
for turn in first second
do
    python3 -B "$r/short_control.py" "$d" --json "$d/$turn-fixed.json"
done
```

The verify command returns 2 if the strict performance gate fails. To audit these saved samples, run the following from the workspace root.

```sh
b=bench/homepage/streams
r=bench/results/v0.9-linux-json-followup
for group in checked profile fixed
do
    python3 -B "$b/linux_verdict.py" "$r/first-$group.json" "$r/second-$group.json"
done
python3 -B bench/replay_native.py "$r/first-cpu.json" "$r/second-cpu.json"
```

| Measurement | First | Second |
| --- | --- | --- |
| Checked JSON | [raw](first-checked.json) | [raw](second-checked.json) |
| Profiles | [raw](first-profile.json) | [raw](second-profile.json) |
| Small controls | [raw](first-fixed.json) | [raw](second-fixed.json) |
| Strict CPU | [raw](first-cpu.json) | [raw](second-cpu.json) |

The earlier JSON rounds used 12 turns each for exploration. The [unchanged branch](base.json) was at `09edd897`. The [first trial](trial.json) used a word-at-a-time string comparison and a 4 KiB numeric-array cutoff. The [kernel pilot](pilot-cpu.json) preceded the signed magnitude change. The [second trial](trial2.json) used the SSE2 string comparison and inline end check, with production sources matching `6354fe6e`. Trial revision fields name the checked-out parents before the working changes were committed. The final paired measurements come from a clean checkout. The [previous baseline and results](../v0.9-linux-json-checked/README.md) remain separate.

## Correctness checks

The standalone verification reproduced three identical generations of the tools. Its test phase passed 832 tests and skipped four ARM64 execution tests. Two optional HTTP/3 suites needed unavailable Python packages. All 37 reference tests passed. A separate JSON and adjacent test sweep passed 301 and skipped 55, with overlap between the sweeps. The Linux host could not run the Apple Silicon JSON differential script. The [standalone CI run](https://github.com/xcrap/vela/actions/runs/53301667837) covers other Apple Silicon checks.
