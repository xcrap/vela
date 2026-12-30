# Paired Vela measurements

These comparisons use the [previous compiler](https://github.com/xcrap/vela/commit/ae107933157929006c12e0e031d45d3beef7a318) and [the final compiler](https://github.com/xcrap/vela/commit/127e551ee379df005e512781a0ef2e4d6c0a01b8) on the same Linux x86-64 host as the [nine suites](../README.md). Every sample is a pair of CPU times in nanoseconds, previous build first and candidate second. Execution order alternated each round after two warm-ups. Results below show median CPU milliseconds per call or process. Times for the different clocks should be read separately.

## Final comparison

The final build keeps a scalar in an SSE register in eligible loops, handles small word allocations directly when the arena has room, and combines a comparison with an in-place conditional increment. The compiler inputs include a managed runtime marker that enables the new allocator path. The kernel source, application source and fixtures stayed fixed.

| Run | Workload | Previous | Candidate | Faster pairs | Sign test p | Verdict |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| [120 pairs](final-pairs.json) | Smooth | 5.941 | 3.726 | 117/120 | 4.335e-31 | win |
| [120 pairs](final-pairs.json) | Packets | 4.488 | 3.867 | 93/120 | 1.113e-09 | win |
| [120 pairs](final-pairs.json) | Ledger | 15.591 | 15.165 | 67/120 | 0.2352 | inconclusive |
| [120 pairs](increments.json) | Counter loop | 4.312 | 3.033 | 84/120 | 1.39e-05 | win |

A win needs at least 3% lower median CPU time and a two-sided paired sign test with p ≤ 0.05/4. The counter loop is a separate diagnostic chosen after testing Ledger. It checks signed increments in isolation. Ledger includes file I/O, parsing and error checks. The counter result does not establish a Ledger speedup.

- [Smooth and Packets](pair.py) use the ordinary native-object exports and the C references from `bench/driver.c`. The kernel assembly input and harness hashes match between builds. One checked warm-up call precedes four timed calls per sample. Each call checks its output. The thread clock excludes process startup and reference calculation.
- [Ledger](pair.py) uses the 300,007-entry application fixture and process clock from `apps/bench.py`. It includes startup and validates the complete output.
- The [counter loop](increments.py) runs the same instruction stream through each linker. It tests every integer from −524,288 through 524,288 and checks both totals before returning. It includes process startup.

## Earlier experiment

The first candidate combined the float and allocation changes with a modification to the signed decimal scanner. The first 30 pairs were exploratory. A separate 120-pair check used the same binaries. These tables use the same 3% requirement and p ≤ 0.05/3 for each group. The scanner change was discarded after the second Ledger measurement remained inconclusive. The files retain the candidate tool and binary hashes. That intermediate build has no published Git revision.

| Run | Workload | Previous | Candidate | Faster pairs | Sign test p | Verdict |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| [30 pairs](paired.json) | Smooth | 5.947 | 3.649 | 30/30 | 1.863e-09 | win |
| [30 pairs](paired.json) | Packets | 5.001 | 4.174 | 21/30 | 0.04277 | inconclusive |
| [30 pairs](paired.json) | Ledger | 15.260 | 14.720 | 18/30 | 0.3616 | inconclusive |
| [120 pairs](confirm.json) | Smooth | 6.077 | 3.745 | 117/120 | 4.335e-31 | win |
| [120 pairs](confirm.json) | Packets | 4.673 | 4.120 | 92/120 | 3.767e-09 | win |
| [120 pairs](confirm.json) | Ledger | 14.791 | 14.829 | 62/120 | 0.7843 | inconclusive |

## Repeat the final comparison

Use two clean recursive checkouts on native Linux x86-64 with the [benchmark prerequisites](../../../README.md#native-linux-x86-64). Set `OLD` to the absolute path of the checkout at `ae10793` and `NEW` to the one at `127e551`. Run from a checkout containing this report. Use a fresh directory for each run.

```sh
set -eu
export VELA_DRIVER=self-hosted
scripts="$PWD/bench/results/v0.9-linux-native-loops/paired"
work=$(mktemp -d)
(cd "$OLD" && python3 -B "$scripts/pair.py" build "$work/old")
(cd "$NEW" && python3 -B "$scripts/pair.py" build "$work/new")
(cd "$NEW" && PAIRS=120 python3 -B "$scripts/pair.py" compare "$work/old" "$work/new") > "$work/pairs.json"
(cd "$NEW" && python3 -B "$scripts/increments.py" "$OLD/.build/x86_64/vela-core-link" "$NEW/.build/x86_64/vela-core-link") > "$work/increments.json"
```

The scripts print sign tests to standard error. Each JSON file contains the measured pairs and tool hashes.
