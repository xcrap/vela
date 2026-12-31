# Strings, allocation, JSON and N-body in the full native suite

We compared the [previous version](https://github.com/xcrap/vela/commit/c085ebdbc41ba162f48476f96b03cb3af5cec8e3) with [the new version](https://github.com/xcrap/vela/commit/f77b4de54eace6578871fc3ae66c4b794c2b3d54) on one Linux x86-64 machine. We kept the workload sources identical and changed the x86-64 code generator and linked runtime. [See the medians](../README.md#matched-vela-builds) or [download the samples](paired.json).

We used the [unmodified 41-workload harness](../../../upstream/full/README.md) to build each Vela worker. The eight selected workloads cover mixed vector replacements, arena allocation, nested map and vector updates, JSON parsing, two million N-body steps, appending text, joining strings and splitting lines. The results include all the work in each workload. They cannot isolate the cost of the allocator.

Before timing, each worker had to produce the pinned checksum for all eight workloads. We ran one worker at a time and alternated which worker started first across twelve pairs. Each worker returns the median elapsed nanoseconds of five passes inside the process. Startup and input preparation are excluded. The summary compares the two medians of 12 observations and counts the pairs in which the new version took less time. These samples are separate from the [three-language run](../full.json).

## Repeat on one logical CPU

We repeated all eight workloads on logical CPU 0 with the same two executables, checksums, order and clock. The [repeat results](pinned.json) give the raw samples. Times below are median milliseconds.

| Workload | Before | After | Change | Lower after |
| --- | ---: | ---: | ---: | ---: |
| alloc_churn_mixed | 167.5721 | 159.9826 | -4.5% | 6/12 |
| arena_alloc_20k | 1.5186 | 1.5602 | +2.7% | 6/12 |
| nested_map_vec_mut | 50.2883 | 47.8218 | -4.9% | 8/12 |
| json_parse | 13.2621 | 13.9452 | +5.2% | 6/12 |
| nbody | 242.6647 | 249.7803 | +2.9% | 6/12 |
| str_push | 11.4106 | 7.3777 | -35.3% | 12/12 |
| str_join | 115.9214 | 82.2298 | -29.1% | 12/12 |
| str_split_lines | 1.5956 | 1.4574 | -8.7% | 8/12 |

To replay the second run, use `python3 -B bench/results/v0.9-linux-strings/runtime/compare.py --replay bench/results/v0.9-linux-strings/runtime/pinned.json`. To collect new samples after building the workers below, run `taskset -c 0 python3 -B "$script" --run .build/before .build/after .build/pinned.json` on a Linux host with CPU 0 available.

## Verify and reproduce

Run `python3 -B bench/results/v0.9-linux-strings/runtime/compare.py` from the repository root to verify the archived order, times, build metadata and checksums and print the table.

To repeat the experiment, use a checkout with the measured compiler and the new reports, the [native Linux prerequisites](../../../upstream/full/README.md#reproduce) and fresh output paths. The script checks the generated assembly and compiler fingerprints against the two published 41-workload runs. A different toolchain can fail this check. Use the same host and compiler settings for both builds.

```sh
export VELA_DRIVER=self-hosted
script="$PWD/bench/results/v0.9-linux-strings/runtime/compare.py"
mkdir -p .build
mkdir .build/prior
git archive c085ebd | tar -xf - -C .build/prior
for pkg in packages/vela-http packages/vela-sqlite packages/vela-ui packages/vela-web
do
    git -C "$pkg" archive "$(git rev-parse "c085ebd:$pkg")" | tar -xf - -C ".build/prior/$pkg"
done
(cd .build/prior && ./vela --version && python3 -B "$script" --build ../before)
./vela --version
python3 -B "$script" --build .build/after
python3 -B "$script" --run .build/before .build/after .build/matched.json
python3 -B "$script" --replay .build/matched.json
```

## Textstat process CPU time

We compiled the same Textstat program with both self-hosted compilers. Both executables matched their SHA-256 hashes from the two three-language application reports. The [paired run](textstat.json) uses the [application harness](../../../../apps/bench.py), including its 11 correctness inputs and the 4,500,140-byte fixture. Each process must print exactly 200,006 lines, 700,022 words and 4,500,140 bytes as its three counts. The clock includes startup, reading, processing and printing. These samples are separate from the elapsed-time rows above and the [comparison with Rust and Blood](../apps.json).

The new executable used less process CPU time in all 40 pairs. The median fell from 64.149 ms to 15.396 ms, a 76.0% reduction. The order alternated between the two executables. Each invocation ran separately and checked its output.

To replay the matched comparison, run `python3 -B bench/results/v0.9-linux-strings/runtime/textstat.py`. To collect new samples, use the prior tree prepared above and build the same application at its pinned revision. These commands require a checkout at this report’s revision or one producing the same two binary hashes.

```sh
export VELA_DRIVER=self-hosted
app=apps/vela-textstat
mkdir -p ".build/prior/$app"
git -C "$app" archive "$(git rev-parse "c085ebd:$app")" | tar -xf - -C ".build/prior/$app"
(cd .build/prior && ./vela build "$app/main.vel" -o ../text-before)
./vela build "$app/main.vel" -o .build/text-after
python3 -B bench/results/v0.9-linux-strings/runtime/textstat.py --run .build/text-before .build/text-after .build/textstat.json
```
