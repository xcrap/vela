# Allocation and JSON in the full native suite

We compared the [previous version](https://github.com/xcrap/vela/commit/c65a3706170fa4803eea57f8f12e3ef30cc72c3e) with [the new version](https://github.com/xcrap/vela/commit/0c3a7cf89b8ca84ef35ba3534d1d584842dfd364) on one Linux x86-64 machine. On this target, managed arrays and byte buffers can now use a shared path to reuse and clear storage. [See the medians](../README.md#matched-vela-builds) or [download the samples](paired.json).

We used the [unmodified 41-workload harness](../../../upstream/full/README.md) to build each Vela worker. The four selected workloads cover mixed vector replacements, arena allocation, nested map and vector updates, and JSON parsing. The results include all the work in each workload. They cannot isolate the cost of the allocator.

Before timing, each worker had to produce the pinned checksum for all four workloads. We ran one worker at a time and alternated which worker started first across twelve pairs. Each worker returns the median elapsed nanoseconds of five passes inside the process. Startup and input preparation are excluded. The summary compares the two medians of 12 observations and counts the pairs in which the new version took less time. These samples are separate from the [three-language run](../full.json).

## Verify and reproduce

Run `python3 -B bench/results/v0.9-linux-simd/allocation/compare.py` from the repository root to verify the archived order, times, build metadata and checksums and print the table.

To repeat the experiment, use a checkout with the measured compiler and the new reports, the [native Linux prerequisites](../../../upstream/full/README.md#reproduce) and fresh output paths. The script checks the generated assembly and compiler fingerprints against the two published 41-workload runs. A different toolchain can fail this check. Use the same host and compiler settings for both builds.

```sh
export VELA_DRIVER=self-hosted
script="$PWD/bench/results/v0.9-linux-simd/allocation/compare.py"
mkdir -p .build
mkdir .build/prior
git archive c65a370 | tar -xf - -C .build/prior
for pkg in packages/vela-http packages/vela-sqlite packages/vela-ui packages/vela-web
do
    git -C "$pkg" archive "$(git rev-parse "c65a370:$pkg")" | tar -xf - -C ".build/prior/$pkg"
done
(cd .build/prior && ./vela --version && python3 -B "$script" --build ../before)
./vela --version
python3 -B "$script" --build .build/after
python3 -B "$script" --run .build/before .build/after .build/matched.json
python3 -B "$script" --replay .build/matched.json
```
