# Linux allocator and decimal scanner trials

[Results](results.md) include all paired process CPU samples, with separate tables for rounds 3, 7 and 10. Each pair ran the old and new binaries as fresh processes on one logical CPU. The order alternated and the CPU rotated after two pairs. A checked warm-up of each binary was excluded. Every measured invocation had to produce the expected output. Linux `wait4` reported user and system CPU time including process startup. A ratio below 1 means the new build used less CPU. The ratio is the median of individual paired ratios. The two millisecond columns are separate medians.

These isolated experiments use the Linux x86-64 standalone compiler. The [build record](builds.json) lists the ten commits in order and the hashes of all compared executables. Start from `446c963` and apply just the listed changes through each round, excluding other compiler work in progress. For `ship`, the worker and Tokens binaries were retained from `54074e7`. The compiler, runtime and workloads were unchanged through `446c963`, and the rebuilt Tokens executable matched byte for byte. `scan-ship` uses that rebuild.

## Reading the results

The final comparison used 20 pairs per workload. Mixed allocation and the arena workload were within 1% of the baseline. The scanner used 4.4% less CPU in the median pair, the nested map workload 7.9% less and the two Tokens sizes 7.7% and 2.7% less. These figures describe the isolated variants. The full suite uses all three contributors’ changes together.

Variation on this shared host was large. The mixed allocation ratio changed from 0.807 in R3 to 1.099 in R7 and 1.005 in R10. The arena result also got worse in R7, reaching 1.141. An earlier Tokens slowdown did not recur consistently. The JSON-only experiment used 12.0% more CPU on the larger export and the isolated R1 binary used 26.8% more in the same session. We left the JSON experiment out. The scanner probe and later app comparisons gave mixed results, so these trials establish no repeatable speedup.

## What was measured

- R1 simplified partial four-byte decimal groups. R2 loads the checked table slot before swapping a local vector. R3 clears both ends of a small payload before looping over the middle.
- R4 avoids negating positive numbers and returns directly. R5 covers small array payloads below 128 bytes. R6 checks the cached split threshold in one branch. R7 tried clearing dirty medium payloads in 64-byte chunks.
- R8 passes promoted second and third arguments directly after evaluating the first. Both repeated calls in the arena workload now need two moves in place of seven argument-staging instructions. R9 replaced the separate medium loop with the shared two-block clear. R10 advances two packed product pairs per branch with an odd-pair entry.
- Full workers run one complete upstream input with `BVR_CHECK=1` and [pinned answers](../../../upstream/full/sums.tsv). Tokens uses the same independent fixture at 1,009 and 30,000 rows. The [signed scanner probe](scanprobe.vel) reads a comma-delimited corpus derived from the large fixture eight times and checks 2,112,000 prefixes against a Python sum. This last probe measures input loading and scanning without JSON traversal.
- R3 includes the earlier `cf8bce3` versus `54074e7` comparison and three controls. `oldsigned` replaces only `scanInteger` with its earlier body, `oldjson` restores the earlier `json.vel`, and `bothold` restores both. `json` tests the unshipped short-counter experiment stored in `builds.json`. `both` combines that experiment with R1. The scanner-only and JSON-only builds share the same baseline.

## Replay

From the repository root, recompute every table with Python 3. No timing is needed.

```sh
dir=bench/results/v0.9-linux-ten-rounds/allocator
python3 -B "$dir/replay.py" | cmp - "$dir/results.md"
```

For new measurements set `dir` to the absolute report path. Use a fresh checkout per variant as described above and choose a new output directory `dst` for each one. The [worker builder](../../v0.9-linux-native-arithmetic/paired/worker.py) requires the full suite's native dependencies. Give each build its revision label from `builds.json`.

```sh
export VELA_DRIVER=self-hosted
./vela bootstrap
python3 -B "$dir/../../v0.9-linux-native-arithmetic/paired/worker.py" build "$dst"
./vela build apps/vela-tokens/main.vel -o "$dst/tokens"
./vela build "$dir/scanprobe.vel" -o "$dst/scan"
printf '%s\n' "$revision" > "$dst/revision"
```

Set `before` and `after` to the corresponding build folders. Run these serially on an idle Linux host.

```sh
python3 -B "$dir/../../v0.9-linux-compiler-scans/full.py" "$before" "$after" 20 alloc_churn_mixed arena_alloc_20k nested_map_vec_mut
python3 -B "$dir/tokens.py" trial "$before" "$after" 20
python3 -B "$dir/scan.py" --pairs 20 "$before" "$after"
```
