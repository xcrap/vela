# Complete JSON on Linux x86-64

We measured unmodified main [a1dc84c3](https://github.com/xcrap/vela/commit/a1dc84c323fdba03b154da101e8fec56a117f8f1), the first candidate [1b537669](https://github.com/xcrap/vela/commit/1b53766927b94e78528f6f7697c906d8ae110132) and the final candidate [7eaa2aed](https://github.com/xcrap/vela/commit/7eaa2aed09a0210426c4af5a9582274f7e69ce47) on a shared AMD EPYC 9V74. All three builds used the same Blood 0.0.24, Rust 1.101.0 and simdjson 5.4.1 binaries. Every program had to match all 13 totals from the independent Python reader, including decoded key and string hashes and the sum of binary64 bit patterns. The [validation guide](../../../packages/vela-json/VALIDATION.md) lists the differences in the documents each reader accepts.

## UTF-8 checked on every pass

Each cell gives the first and second median, in that order. Each run has 24 turns in balanced order. A **win** requires Vela to take at least 3% less time than the named rival in both runs. The reverse is a **loss**. Each run must also pass a two-sided paired sign test at 5% and the median gap relative to the rival must exceed the median absolute deviation of paired time ratios. **Noise** means at least one run failed these checks or had a nonpositive difference. **Close** means the 3% margin was missing. **Split** means the two remaining verdicts differed. These are per-comparison checks on one machine.

| File | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| gsoc-2018.json | ms | 5.8473 / 5.2725 | 5.8932 / 5.6595 | 7.8552 / 7.3173 | 6.9517 / 6.6428 | noise | win | win |
| canada.json | ms | 1.9994 / 1.9025 | 2.8155 / 2.7338 | 7.8651 / 7.5627 | 4.3808 / 4.2022 | win | win | win |
| citm_catalog.json | ms | 1.0818 / 1.0161 | 1.2347 / 1.2149 | 2.4878 / 2.5564 | 1.5069 / 1.4942 | win | win | win |
| small-empty.json | ns | 30.9 / 33.3 | 18.8 / 19.2 | 9.8 / 9.9 | 29.6 / -34.0 | loss | loss | noise |
| small-decimal.json | ns | 43.3 / 44.2 | 35.6 / 32.4 | 27.6 / 28.8 | 53.3 / 1.4 | noise | loss | noise |
| small-exponent.json | ns | 56.9 / 61.2 | 39.1 / 47.2 | 42.7 / 42.1 | 64.1 / 66.1 | noise | loss | noise |
| small-point.json | ns | 77.7 / 73.5 | 74.9 / 81.6 | 99.4 / 94.3 | 112.2 / 100.8 | noise | win | noise |
| small-eight.json | ns | 154.7 / 140.5 | 164.8 / 156.5 | 199.6 / 188.6 | 197.7 / 210.5 | noise | win | win |
| small-message.json | ns | 207.2 / 188.5 | 281.5 / 277.4 | 572.3 / 665.0 | 347.6 / 373.5 | win | win | win |
| small-order.json | ns | 820.9 / 835.6 | 952.2 / 1209.2 | 1884.2 / 2222.8 | 1213.8 / 1146.3 | win | win | noise |
| small-800.json | ns | 1359.9 / 1293.8 | 1779.1 / 1624.1 | 2403.9 / 2164.3 | 1996.1 / 1700.2 | noise | win | win |
| small-3200.json | ns | 5430.9 / 5235.0 | 7516.5 / 7318.5 | 8758.2 / 10038.8 | 7345.8 / 7204.2 | win | win | win |

For the three full files we use elapsed milliseconds from process launch through exit divided by 20 passes for GSoC and Canada and 30 for CITM. Vela checks UTF-8 at file load, makes a byte copy once, then checks the encoding on every pass. Its rivals validate during each parse. Startup, reading and output count. The other rows are short documents measured in child CPU nanoseconds per pass. We subtract one process doing a single pass from one doing many passes, then divide by the number of additional passes. Calibration targets 20 ms of work per worker. Every pair of process times, including noisy pairs, is in the reports.

Vela met the margin against all three readers on Canada and CITM. GSoC showed a repeatable advantage against Rust and simdjson. Its first-run lead over Blood was under 1%, too small for a verdict. The 12-pass CITM profile below also gave no verdict against Blood. Rust won on the empty array and both small single-number arrays. The negative simdjson time for the empty array comes from subtracting a more expensive one-pass process. We kept both samples and gave no verdict.

## Where the time goes

| File | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| citm_catalog.json | ms | 1.1956 / 1.1943 | 1.3396 / 1.2286 | 2.3838 / 2.5204 | 1.9450 / 1.7196 | noise | win | win |
| compact.json | ms | 0.6682 / 0.6495 | 0.8923 / 0.9298 | 1.4489 / 1.4072 | 1.3779 / 1.3714 | win | win | win |
| sides.json | ms | 0.1391 / 0.1055 | 0.3535 / 0.3394 | 0.5956 / 0.5126 | 0.6765 / 0.6794 | win | win | win |
| ties.json | ms | 0.1318 / 0.1178 | 0.4389 / 0.2893 | 0.6188 / 0.4918 | 0.8205 / 0.6942 | win | win | win |

These are separate whole-process profiles using the same checked driver. The first two rows use 12 passes. Removing whitespace outside strings leaves CITM’s keys, values and ordering intact. The other rows each cover 1,024 binary64 midpoints over eight passes. In *sides*, the last decimal digit places a number just above or below a midpoint. In *ties*, an integer coefficient with an explicit negative exponent lands exactly halfway. The main baseline took 4.9532 ms per pass for ties, compared with 0.3782 ms for Blood. The integer spelling used to fall back to the full portable conversion.

The new [Vela conversion](../../../packages/vela-json/src/portable.vel) keeps a 64-bit fractional remainder when two inward-rounded bounds are adjacent and the midpoint fits. It compares further digits in groups, rounds a tie to even and delegates the rest to the exact reader. The [native converter](../../../packages/vela/native/x86parsefloat.vel) now shares the long tail check between integer and fractional spellings. Fast paths accept only a checked prefix. The caller still checks separators and the end of the document.

The [subtree reader](../../../packages/vela/native/x86members.vel) keeps private totals, scans indentation in bounded blocks and commits after the whole value validates. The [UTF-8 scanner](../../../packages/vela/native/x86scan.vel) stores CPU feature checks in the register bank and checks ASCII in bounded spans. The two smallest arrays still pay for validation, entry into the reader and accumulation of 13 totals. The [differential tests](../../../packages/vela/native/x86flat_test.py) check every cut of mixed documents and exercise deliberate errors in private builds.

## Public driver

| File | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| gsoc-2018.json | ms | 5.4841 / 5.2615 | 5.7374 / 5.3953 | 7.3868 / 7.8119 | 6.9505 / 7.3070 | noise | win | win |
| canada.json | ms | 1.7352 / 2.1328 | 2.7814 / 3.0016 | 7.4281 / 8.2934 | 4.1532 / 4.8600 | win | win | win |
| citm_catalog.json | ms | 1.0104 / 0.9056 | 1.3346 / 1.2928 | 2.8798 / 2.4008 | 1.7961 / 1.6351 | win | win | win |

The standard Vela driver validates UTF-8 once at file load and uses an immutable string. Its rivals check the encoding on every pass. This table uses the same passes and includes process startup. The table with UTF-8 checked on every pass above is the primary comparison.

## Baseline and raw samples

The baseline on main used the same checked protocol. One run establishes a starting point, with no verdict.

| File | Unit | Vela | Blood | Rust | simdjson |
| --- | --- | ---: | ---: | ---: | ---: |
| gsoc-2018.json | ms | 6.0892 | 5.6874 | 7.8801 | 6.6922 |
| canada.json | ms | 2.5825 | 2.6368 | 7.9436 | 3.9999 |
| citm_catalog.json | ms | 1.3270 | 1.2697 | 2.3689 | 1.5229 |
| small-empty.json | ns | 623.9 | 17.1 | 8.4 | 32.0 |
| small-decimal.json | ns | 1233.0 | 24.0 | 24.4 | 50.1 |
| small-exponent.json | ns | 399.4 | 37.9 | 41.2 | 52.5 |
| small-point.json | ns | 573.5 | 84.2 | 95.9 | 98.2 |
| small-eight.json | ns | 709.6 | 155.9 | 173.5 | 196.9 |
| small-message.json | ns | 19416.0 | 271.6 | 591.3 | 381.0 |
| small-order.json | ns | 20882.3 | 982.9 | 1890.2 | 1226.3 |
| small-800.json | ns | 20857.3 | 1578.0 | 2060.7 | 1676.9 |
| small-3200.json | ns | 29332.6 | 7725.3 | 10717.7 | 6416.6 |

| Protocol | Main | First candidate A | First candidate B | Final A | Final B |
| --- | --- | --- | --- | --- | --- |
| checked | [main](main-checked.json) | [trial-first](trial-first-checked.json) | [trial-second](trial-second-checked.json) | [first](first-checked.json) | [second](second-checked.json) |
| profile | [main](main-profile.json) | [trial-first](trial-first-profile.json) | [trial-second](trial-second-profile.json) | [first](first-profile.json) | [second](second-profile.json) |
| public | [main](main-public.json) | [trial-first](trial-first-public.json) | [trial-second](trial-second-public.json) | [first](first-public.json) | [second](second-public.json) |

The first candidate preceded the shared short-number path and the early ASCII check on larger buffers. Its [full tables](trial.md) retain every outcome. The main public baseline used 12 turns. All other runs used 24. Instruction counting was unavailable on this host. See the [Linux instructions](../../homepage/streams/README.md#checked-linux-comparisons) to reproduce the measurements. The [earlier complete native and public suite](../v0.9-linux-documents/README.md) measured a separate build.

## Compiler verification

The [final compiler check](verify.json) reproduced three generations of the standalone tools and matched all 819 kernel edge cases and every timed answer. Of 832 tests, 828 passed and four ARM64 execution tests were skipped on this x86-64 host. On the separate strict kernel gate, Vela beat both rivals on 7 of 13. The remaining six had at least one inconclusive comparison, so the gate failed. Replay the verdicts from the workspace root with `python3 -B bench/replay_native.py bench/results/v0.9-linux-json-checked/verify.json`.
