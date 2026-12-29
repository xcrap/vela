# Three native rows from Blood BVR

For the complete set of 41 workloads in Vela, Blood and Rust, use the [full runner](full/README.md). The three-row suite below adds stricter CPU statistics and two supplemental languages.

On Linux x86-64, use the [native toolchain](../README.md#native-linux-x86-64). For a machine without PHP, run all four compiled implementations together.

```sh
VELA_STAGE=2 python3 -B bench/upstream/run.py --native-only --check
VELA_STAGE=2 python3 -B bench/upstream/run.py --native-only --strict --json .build/native-bvr.json
```

This mode keeps the same 48 checks, four million words, all 24 native orders and six comparisons against Blood and Rust. C is a supplemental reference. The default still requires PHP with JIT.

Run from the Vela root on Apple Silicon with Xcode command line tools, Rust, Blood, its linker and 64-bit PHP CLI with OPcache tracing JIT. Each JSON path must be new.

```sh
python3 bench/upstream/run.py --check
python3 bench/upstream/run.py --json .build/upstream.json
python3 bench/upstream/run.py --strict --json .build/upstream-repeat.json
```

`--check` builds and verifies the five implementations without reading timing clocks. A normal run reports every result. Adding `--strict` returns 2 unless all six Vela comparisons win. Build and correctness failures return 1. Run measurements separately while the machine is idle.

## Source and adaptations

The installed Blood 0.0.24 distribution identifies [anomalyco/blood](https://github.com/anomalyco/blood/tree/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr) as its source. These are three of the 41 BVR rows at tag `v0.0.24`, commit `41b020de0f8213cccfbd1d538d937ca0eb4b9c1a`. [The Blood file](blood/main.blood) retains the original functions and [fold helper](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr/suite.blood#L72-L76), with a local namespace and C exports. [sums.tsv](sums.tsv) contains the three matching lines from [upstream](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr/sums.tsv). Both are covered by the [MIT license](LICENSE), copyright 2026 Anomaly.

| Original row | Work per call | Upstream checksum |
| --- | --- | ---: |
| [vec_sum_i64](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr/suite.blood#L385-L392) | Sum 4,000,000 unsigned words modulo 2⁶⁴ | 4345562413545316847 |
| [u64_to_str](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr/suite.blood#L419-L434) | Format 4,000,000 unsigned decimals, fold each length and sum of first and last bytes | 8048202122250759841 |
| [vec_index_write](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr/suite.blood#L879-L885) | Allocate 4,096 zeroed words, write `i` to `(7 * i) & 4095` for 4,000,000 iterations, XOR slots 0 and 4,095 | 585 |

The first two rows use the same 32,000,000 bytes of [generated words](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr/suite.blood#L314-L321). Python applies [Blood's mix](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr/suite.blood#L62-L70) to each index outside measurement. The [actual dispatch](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr/suite.blood#L1210-L1227) uses `N_VEC` for both rows, including formatting. The [write row](https://github.com/anomalyco/blood/blob/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/bvr/suite.blood#L1292-L1293) only observes two slots, so its checksum cannot detect changes confined to other slots.

[Vela](kernels.vel), [Rust](kernels.rs), [C](kernels.c) and [PHP](kernels.php) implement the same computations. C formats into a stack buffer with repeated division. PHP uses signed integers with the original bit patterns, unsigned decimal formatting and two 32-bit limbs for wrapping arithmetic. Python independently checks all 48 cases with integer summation, decimal strings, and a modular inverse to find the last write to each observed slot. Cases include empty inputs, decimal and signed boundaries, buffer wraps and the full upstream inputs. The full answers must also match the published checksums.

## Measurement

The [runner](run.py) replaces upstream's five-sample harness with the Vela protocol. It uses the [main suite's](../run.py) optimization flags and comparison function. The [driver](driver.c) links four native implementations without cross-language LTO. PHP runs in a persistent CLI process. Every call is checked, including Blood trap status. Reading inputs, startup and compilation are excluded.

After a full-size pilot per language and row, batches target 10 ms of CPU time. All 24 native orders occur once per row, giving four repetitions of each Vela/Blood/Rust order. PHP alternates first and last. Every round uses the exact upstream size and input. JSON includes toolchains, flags, source and assembly hashes, fixed call counts, raw batch times, order and per-call quartiles.

The six comparisons require at least 3% lower median thread CPU time and a two-sided paired sign test in the same direction at p ≤ 0.05/6. Losses use the reverse rule. All other outcomes are inconclusive. Exact ties drop out of the sign test. C thread CPU and PHP process CPU via `getrusage` are supplemental. This suite is separate from `./vela verify`.
