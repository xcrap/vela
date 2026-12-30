# N-body, allocation and JSON in the full native suite

We compared the [previous version](https://github.com/xcrap/vela/commit/5a01744df39fed646ffb1f30764c19a8d45a9825) with [the new version](https://github.com/xcrap/vela/commit/88fc43cc1ee0cc464bfe1e5e4c8a53099a055d4d) on one Linux x86-64 machine. We kept the workload sources identical and changed the compiler, linker and library. [See the medians](../README.md#matched-vela-builds) or [download the samples](paired.json).

We used the [unmodified 41-workload harness](../../../upstream/full/README.md) to build each Vela worker. The five selected workloads cover mixed vector replacements, arena allocation, nested map and vector updates, JSON parsing and two million N-body steps. The results include all the work in each workload. They cannot isolate the cost of the allocator.

Before timing, each worker had to produce the pinned checksum for all five workloads. We ran one worker at a time and alternated which worker started first across twelve pairs. Each worker returns the median elapsed nanoseconds of five passes inside the process. Startup and input preparation are excluded. The summary compares the two medians of 12 observations and counts the pairs in which the new version took less time. These samples are separate from the [three-language run](../full.json).

## Repeat on one logical CPU

The first mixed allocation trial split evenly on the number of quicker pairs. We repeated all five workloads on logical CPU 0 with the same two executables, checksums, order and clock. Here are the [second set of observations](pinned.json). Times are median milliseconds.

| Workload | Before | After | Change | Lower after |
| --- | ---: | ---: | ---: | ---: |
| alloc_churn_mixed | 180.5636 | 169.2034 | -6.3% | 5/12 |
| arena_alloc_20k | 1.3276 | 1.3653 | +2.8% | 4/12 |
| nested_map_vec_mut | 55.3448 | 49.7346 | -10.1% | 7/12 |
| json_parse | 32.3677 | 25.7590 | -20.4% | 9/12 |
| nbody | 696.4785 | 562.5655 | -19.2% | 12/12 |

N-body took less time in all 24 pairs across the two runs. For mixed allocation, the first median rose 6.7% and the second fell 6.3%. Only 11 of the 24 pairs favored the new build. The arena workload took longer in both runs. The dashboard keeps the first set of measurements.

To replay the second run, use `python3 -B bench/results/v0.9-linux-mixed/runtime/compare.py --replay bench/results/v0.9-linux-mixed/runtime/pinned.json`. To collect new samples after building the workers below, run `taskset -c 0 python3 -B "$script" --run .build/before .build/after .build/pinned.json` on a Linux host with CPU 0 available.

## Verify and reproduce

Run `python3 -B bench/results/v0.9-linux-mixed/runtime/compare.py` from the repository root to verify the archived order, times, build metadata and checksums and print the table.

To repeat the experiment, use a checkout with the measured compiler and the new reports, the [native Linux prerequisites](../../../upstream/full/README.md#reproduce) and fresh output paths. The script checks the generated assembly and compiler fingerprints against the two published 41-workload runs. A different toolchain can fail this check. Use the same host and compiler settings for both builds.

```sh
export VELA_DRIVER=self-hosted
script="$PWD/bench/results/v0.9-linux-mixed/runtime/compare.py"
mkdir -p .build
mkdir .build/prior
git archive 5a01744 | tar -xf - -C .build/prior
for pkg in packages/vela-http packages/vela-sqlite packages/vela-ui packages/vela-web
do
    git -C "$pkg" archive "$(git rev-parse "5a01744:$pkg")" | tar -xf - -C ".build/prior/$pkg"
done
(cd .build/prior && ./vela --version && python3 -B "$script" --build ../before)
./vela --version
python3 -B "$script" --build .build/after
python3 -B "$script" --run .build/before .build/after .build/matched.json
python3 -B "$script" --replay .build/matched.json
```
