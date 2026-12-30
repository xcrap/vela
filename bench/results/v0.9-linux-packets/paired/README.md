# Packets on Linux x86-64

We compared [127e551](https://github.com/xcrap/vela/commit/127e551ee379df005e512781a0ef2e4d6c0a01b8) with [9192449](https://github.com/xcrap/vela/commit/9192449fbfdbf8f23d2cd27b7de859012762c7ba) on the same host as the [nine suites](../README.md). Every build used the same kernel assembly. The changes affect the x86-64 linker. Each kernel call checked its result against the C reference in [driver.c](../../../driver.c). Times below are median CPU milliseconds per call or process. The raw samples store nanoseconds.

## Which change helped?

In the [four-build test](isolated.json) we kept each round on a single logical CPU and ran each build once. We used all 24 orders twice on each of five CPUs. We shuffled the order of the 24 permutations within each block. Each invocation started a fresh process, checked one warm-up call, then timed four checked calls with the thread CPU clock. Each round had a new seed and used the same input for all four builds.

| Build | Packets ms | Faster than 127e551 | Median reduction | Sign test p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| 127e551 | 3.3865 | — | — | — | baseline |
| Byte sum only | 3.3839 | 126/240 | 0.1% | 0.4778 | inconclusive |
| Stack transfers only | 3.3372 | 144/240 | 1.5% | 0.00235 | inconclusive |
| Both changes, 9192449 | 3.2324 | 154/240 | 4.5% | 0.0000135 | win |

A win requires at least a 3% reduction in median CPU time and a two-sided paired sign test with p ≤ 0.05/3. Only the combined build met both requirements. It ran faster in 28, 31, 32, 34 and 29 of the 48 rounds on CPUs 0 through 4 respectively. This experiment compares the builds with the baseline. It does not isolate a causal interaction between the two changes or establish a win against either rival.

## Earlier checks

The [initial run](fresh.json) alternated the previous and combined builds for 120 pairs after two warm-ups. It used the same fresh-process kernel driver without setting CPU affinity. Ledger used the standard 300,007-entry application fixture and included process startup. All three comparisons were inconclusive with the same 3% and p ≤ 0.05/3 criteria.

| Workload | 127e551 ms | 9192449 ms | Faster pairs | Sign test p |
| --- | ---: | ---: | ---: | ---: |
| Smooth | 3.7153 | 3.7316 | 62/120 | 0.7843 |
| Packets | 4.0935 | 3.9931 | 65/120 | 0.4114 |
| Ledger | 14.4917 | 14.0883 | 68/120 | 0.1706 |

The [long-lived workers](resident.json) alternated within four independent sessions. Each session kept one process per build and used the same 24 inputs after a warm-up. We timed three checked calls per round. Each process kept its arena across rounds, so the 96 pairs are dependent. We report these observations descriptively. The combined build was faster in 67 of 96 pairs but slower in the first session. Both builds recorded a median of 771 minor page faults per three-call batch in each session. That works out to 257 minor page faults per call, consistent with touching a fresh buffer just above 1 MiB on a host with 4 KiB pages. The [arena](../../../../packages/vela/bootstrap/core/arena.s) uses a separate mapping for byte buffers at or above 1 MiB. The counters cover the whole process and do not establish how much time those faults cost.

| Session | 127e551 ms | 9192449 ms |
| --- | ---: | ---: |
| 1 | 4.3800 | 5.8477 |
| 2 | 3.8882 | 3.8395 |
| 3 | 5.5870 | 3.1198 |
| 4 | 4.3832 | 3.5054 |

## Repeat the comparisons

Run from the root of a checkout containing this report. Set `OLD` and `NEW` to absolute paths of recursive checkouts at 127e551 and 9192449. The two intermediate builds start with the previous source tree and use only the indicated emitter from the new compiler. All tools build from the repository seeds. The [pair driver](pair.py) uses the same timing code as the previous report. It adjusts the sign test for the three comparisons here.

```sh
set -eu
export VELA_DRIVER=self-hosted
scripts="$PWD/bench/results/v0.9-linux-packets/paired"
pair="$scripts/pair.py"
work=$(mktemp -d)
(cd "$OLD" && python3 -B "$pair" build "$work/old")
(cd "$NEW" && python3 -B "$pair" build "$work/new")
(cd "$NEW" && PAIRS=120 python3 -B "$pair" compare "$work/old" "$work/new") > "$work/fresh.json"
(cd "$NEW" && python3 -B "$scripts/resident.py" compare "$work/old" "$work/new") > "$work/resident.json"
for emitter in x86bytes x86memory; do
    tree="$work/$emitter"
    mkdir "$tree"
    git -C "$OLD" archive HEAD packages/vela bench tools/linux vela | tar -xf - -C "$tree"
    cp "$NEW/packages/vela/native/$emitter.vel" "$tree/packages/vela/native/"
    (
        cd "$tree"
        python3 -B "$scripts/resident.py" build solo
        cp "$work/new/pair.c" solo/pair.c
        cc -O3 -march=native -std=c11 solo/pair.c solo/vela.o -Xlinker -T -Xlinker solo/vela.o.ld -Wl,--gc-sections -lm -ldl -pthread -o solo/pair
    )
done
python3 -B "$scripts/isolated.py" "$work/old" "$work/x86bytes/solo" "$work/x86memory/solo" "$work/new" > "$work/isolated.json"
```

[isolated.py](isolated.py) uses 48 rounds per available logical CPU. [resident.py](resident.py) records the warm-ups as round −1 and excludes them from its summaries. All scripts print their summaries to standard error.
