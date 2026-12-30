# Paired Vela-only CPU comparisons on Linux x86-64

These measurements compare standalone Vela builds with identical inputs. The [complete results](results.md) give the median paired ratio first, followed by each build’s median process CPU time and the number of faster and tied pairs. A ratio below 1 means the new build used less CPU time. The [raw reports](raw/) retain every sample, the CPU set, build and input hashes, expected answers and measurement order. Separate [slot experiments](slots/) isolate changes to checked vector reads.

## Selected build

The selected compiler is [54074e7](https://github.com/xcrap/vela/commit/54074e72083452c8e5481bd5ad043354baf8b9ec), labeled `ship`. It includes the floating-point optimizations from R5 and a follow-up check for aliased vector helper labels. Building after [the alias check](https://github.com/xcrap/vela/commit/a29b276c549a14e795ea5fe1420cfbbb18dea395) reproduced all five R5 binaries byte for byte. We dropped one experimental unsigned parsing change. Two R3 to R4 comparisons of `str_to_u64` split 16 faster and 16 slower pairs. Signed parsing and both sets of boundary tests remain.

The selected Textstat, Ledger and Manifest executables matched R5 byte for byte. The full worker and Tokens changed, so each was measured again against the baseline. The table uses only those selected executables.

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nbody` | 0.9262 | 983.697 | 846.016 | 7/10 | 0 |
| `wire_varint_codec` | 0.4943 | 380.900 | 185.583 | 10/10 | 0 |
| `alloc_churn_mixed` | 0.9010 | 249.037 | 218.330 | 6/10 | 0 |
| `str_to_u64` | 0.7051 | 79.269 | 55.590 | 8/10 | 0 |
| `particles` | 1.0916 | 150.722 | 165.617 | 2/10 | 0 |
| `arena_alloc_20k` | 0.9235 | 11.459 | 10.537 | 7/10 | 0 |
| `vec_push` | 0.9510 | 64.047 | 59.170 | 7/10 | 0 |
| `bytes_push` | 0.8234 | 11.261 | 9.968 | 8/10 | 0 |
| `nested_map_vec_mut` | 0.9746 | 51.535 | 48.909 | 6/10 | 0 |
| `vec_sum_i64` | 1.1422 | 86.978 | 99.438 | 3/10 | 0 |
| `json_parse` | 0.7899 | 112.902 | 103.409 | 6/10 | 0 |
| `tokens` | 1.2205 | 1.070 | 1.635 | 3/10 | 0 |
| `textstat` | 0.6854 | 86.534 | 54.535 | 11/12 | 0 |
| `ledger` | 0.7576 | 27.500 | 19.105 | 8/12 | 0 |
| `manifest` | 0.9754 | 35.391 | 30.791 | 6/12 | 0 |

## Follow-up measurements

The first results showed higher CPU time for Particles, vector sum and Tokens. We ran 20 additional pairs for those three workloads, N-body and mixed allocation after compiler verification. This table uses the same binaries. It keeps both sets of results separate.

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `particles` | 0.9015 | 224.696 | 209.028 | 12/20 | 0 |
| `vec_sum_i64` | 0.9515 | 90.191 | 78.073 | 13/20 | 0 |
| `alloc_churn_mixed` | 0.7957 | 264.027 | 212.727 | 16/20 | 0 |
| `nbody` | 0.8303 | 888.492 | 728.566 | 19/20 | 0 |
| `tokens` | 1.2096 | 1.200 | 1.365 | 8/20 | 0 |

## All 30 pairs for the repeated workloads

The two sessions used the same binaries, fixtures, expected outputs, process settings, CPU order and warm-up protocol. These ratios pool all 30 individual pairs, with equal weight per pair. Initial and follow-up samples remain available separately.

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `particles` | 1.0373 | 203.530 | 192.515 | 14/30 | 0 |
| `vec_sum_i64` | 0.9884 | 86.978 | 81.440 | 16/30 | 0 |
| `alloc_churn_mixed` | 0.8068 | 254.472 | 216.227 | 22/30 | 0 |
| `nbody` | 0.8462 | 902.654 | 780.934 | 26/30 | 0 |
| `tokens` | 1.2096 | 1.165 | 1.406 | 11/30 | 0 |

## What changed

- Baseline [cf8bce3](https://github.com/xcrap/vela/commit/cf8bce3501d9052118b6c9587d06ed103281623c) provided the unmodified compiler for round 1 inspection.
- R2 [7866e7a](https://github.com/xcrap/vela/commit/7866e7a62160f9971a25827a3e88be5168f821ad) changed string iteration, varint scanning, checked vector addresses and strided floating-point loops.
- R3 [fada08d](https://github.com/xcrap/vela/commit/fada08d9c69996a9bf21ab79e845e3979b49616b) changed word boundaries, vector reads and row displacements.
- R4 used [4d119d7](https://github.com/xcrap/vela/commit/4d119d7f482480d8e3cbf764fc6f6c0a1c072c5b) plus a floating-point lowering experiment. It hoisted decimal overflow limits in the signed and unsigned scans.
- R5 used [4042c36](https://github.com/xcrap/vela/commit/4042c3671ed7640f74793bb0cb82cff5b1a47f13) plus the revised floating-point lowering experiment. It also changed JSON whitespace handling and x86-64 vector and call lowering.

[Checkpoint metadata](checkpoints.json) identifies each executable by SHA-256. For R4 and R5 the suffix after `+` in the revision field is the SHA-256 of the exact source diff captured before the build. Both diffs apply to their own listed commits.

## How to read these measurements

Every pair used two fresh processes, one per build, on the same logical CPU. Build order alternated. The CPU rotated after two pairs. Each build ran once per workload before sampling to check its answer and warm caches. The OS file cache was left intact. CPU time is user plus system time reported by Linux `wait4`, including process startup. This measures the entire command, including input setup in workers that generate their own data.

Full-suite workers ran a single workload with `BVR_CHECK=1`. Every result had to match [the pinned checksums](../../upstream/full/sums.tsv). Applications used the [standard app fixtures and reference answers](../../../apps/bench.py). No samples were filtered. The primary statistic is the median of the individual after/before ratios. Dividing the two raw medians can give a different result.

R3 to R4 and R4 to R5 compare entire builds. For example, the Tokens executable calls the changed JSON whitespace helper in R5, but its build also includes changes to x86-64 lowering. These runs cannot establish the isolated cost of one helper.

The host was a shared five-vCPU KVM guest on an AMD EPYC 9V74, running Linux 6.18.64 and Python 3.12.14. Ledger, Manifest and Tokens were byte-identical across R2 and R3, yet the median paired ratios were 1.138, 0.854 and 0.750. These control measurements show substantial host noise. Treat close ratios, split pairs and the shortest app runs with caution. These are diagnostic comparisons independent of the Rust and Blood strict gates.

## Separate language comparison

[The verification report](verify.json) measures Vela against Blood and Rust in 13 kernels over 24 rounds. All 819 edge cases and the timed answers matched. Vela won 10 comparisons and lost four, with 12 inconclusive. Five kernels beat both peers under the strict gate, so verification exited with status 2. Recompute those verdicts from the repository root.

```sh
PYTHONPATH=bench python3 -B -c 'import audit,json; print(audit.replay_cpu(json.load(open("bench/results/v0.9-linux-compiler-scans/verify.json")),13,24,2))'
```

## Code comparison

We inspected the two workloads with slower initial worker results. After normalizing generated local label numbers, the complete listings matched for `compute_particles`, `words_vela_vec_sum_i64`, `common_lcg`, `common_mix` and `vectors_run`. The same instructions appeared at different offsets. This observation alone cannot explain the timing differences.

In the native x86-64 objects the 247-byte particle update loop was identical at offsets `0x13b8f` and `0x13b59` in `.vela_code`. The 446-byte word-reduction sequence, including CPU dispatch, AVX2, SSE2 and the four-word loop, was identical at `0x6e52` and `0x6e3e`. [The comparison script](listings.py) checks these ranges against saved hashes.

## Replay

From the repository root, recompute the tables with Python 3.

```sh
dir=bench/results/v0.9-linux-compiler-scans
python3 -B "$dir/replay.py"
```

To reconstruct a staged checkpoint, export its diff and apply it in a separate clean checkout at the corresponding commit. For example, use the R5 diff with 4042c36.

```sh
mkdir -p .build
python3 -B "$dir/replay.py" --patch r5 > .build/vela-r5.patch
```

Keep the report scripts in one checkout. Run these build commands at the root of each target checkout with `dir` set to the absolute path of this report folder and `dst` set to a different fresh directory per build. Use the same [upstream worker builder](../v0.9-linux-native-arithmetic/paired/worker.py) and [app builder](apps.py) for each.

```sh
export VELA_DRIVER=self-hosted
python3 -B bench/results/v0.9-linux-native-arithmetic/paired/worker.py build "$dst"
python3 -B "$dir/apps.py" build "$dst/apps"
git rev-parse HEAD > "$dst/revision"
cp "$dst/revision" "$dst/apps/revision"
```

For R4 or R5, label the build with the full revision and diff digest from `checkpoints.json` in both revision files. On an idle Linux host, set `before` and `after` to the baseline and selected build directories. Run these commands from the repository root. The listing check uses GNU `readelf` and the offsets of these two specific builds.

```sh
python3 -B "$dir/listings.py" "$before" "$after"
python3 -B "$dir/full.py" "$before" "$after" 20 nbody
python3 -B "$dir/apps.py" trial "$before/apps" "$after/apps" 12 textstat ledger manifest tokens
```
