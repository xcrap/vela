# Vela 0.6.0-dev · Operator trees and reference transfers

The [21-module compiler](../../../docs/bootstrap.md) builds operator nodes and plans reference transfers in Vela. Rust still converts the operator nodes to its shared syntax tree and applies the reference plan. The new stage produced byte-identical assembly for the full program compared with the [20-module build](../v0.6-bootstrap/README.md).

## Repeat measurements

These are Apple M4 Pro results on macOS 27.2.1, with Blood 0.0.24 and Rust 1.98.1. The source snapshot combines the previous compiler work with main at 42c5358 and this parser and ownership migration. It excludes the concurrent HTTP transport replacement. Runs used the ordinary optimized builds, in sequence on a shared machine.

| Measurement | First | Repeat |
| --- | --- | --- |
| 13 kernels against two rivals, strict CPU | [26 wins](kernels.json) | [26 wins](kernels-repeat.json) |
| 41 Blood workloads, lowest median elapsed time | [38 leads](full.json) | [40 leads](full-repeat.json) |
| Workloads without a lead over both | arena_alloc_20k, nbody, service_dispatch | service_dispatch |

There were no losses or inconclusive kernel comparisons. A strict win requires a median CPU reduction of at least 3% and a significant paired sign test after correction. The 41 elapsed results are descriptive. All checksums matched. Small timing differences can change the ranking without changes to the assembly. The application and Web results on the dashboard still refer to the 20-module build.

### Compiler CPU

Both [first](compiler.json) and [repeat](compiler-repeat.json) used 40 balanced pairs per phase, comparing prebuilt drivers on identical input. Each invocation had to reproduce the same output. Positive values mean more CPU time for the new build. The comparison excludes initial compiler construction, the launcher, assembly and linking.

| Program | Check | Check repeat | Emit assembly | Emit repeat |
| --- | ---: | ---: | ---: | ---: |
| Islands | +1.84% | +4.70% | −3.16% | −1.30% |
| Notebook | −0.33% | +4.33% | +0.87% | +5.44% |
| Full suite | +1.81% | +1.46% | +0.21% | +1.91% |

The full program cost slightly more CPU in both phases in both runs. The next step is to measure the cost of translating operator batches back into Rust nodes and eliminate that conversion as the type checker moves into Vela.

## Checks

Both compilers agreed on checks, maps and assembly for 204 programs and rejected the same 20 fragments. The isolated verification passed 819 reference inputs. Native Linux ARM64 reproduced all 21 modules, exercised managed-value transfers and seven operator chains, and passed the ten freestanding tests. There are no Linux timing claims.

Run `python3 -B bench/results/v0.6-trees/replay.py` from the repository root to verify the sampled comparisons. The [full suite](../../upstream/full/README.md) documents the pinned workloads and shared native providers. Preserve this directory when collecting further measurements.
