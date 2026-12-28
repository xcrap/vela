# Vela 0.6 compression, dictionaries and applications

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**Vela led both rivals on 37 of 41 workloads in all four passes**, compared with 36 in the previous build. All three languages matched every published checksum. These [four-pass results](#four-complete-passes) compare elapsed time, including small differences.

**The strict kernel gate passed.** Vela won 26 of 26 kernel comparisons, 19 of 20 application comparisons and 4 of 4 notebook server comparisons in both CPU runs.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 20 | 0 | 0 |
| Apps including HTTP and TCP | 2 | 19 | 0 | 1 |
| Notebook server | 1 | 4 | 0 | 0 |
| Notebook server | 2 | 4 | 0 | 0 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 26 | 0 | 0 |
| Vela kernels | 2 | 26 | 0 | 0 |

- Four streams, fanout · 12.615 ms elapsed. Blood 13.755 ms, Rust 13.743 ms.
- Four streams, fanout-repeat · 12.515 ms elapsed. Blood 13.744 ms, Rust 13.803 ms.
- Four workers, pool · 85.91 µs CPU per request. Blood 96.67 µs (win), Rust 101.04 µs (win).
- Four workers, pool-repeat · 86.45 µs CPU per request. Blood 98.87 µs (win), Rust 99.85 µs (win).

The [paired server comparison](#paired-vela-notebook-servers) isolates the change between Vela builds. The application verdicts measure process CPU. Wall times can move differently, especially for concurrent downloads.

### What the paired tests show

- **Expenses imports** changed from 9.012 to 7.133 ms of CPU time (-20.86%). The new build was faster in 40 of 40 pairs.
- **Ledger** changed from 2.638 to 2.540 ms of CPU time (-3.70%). The new build was faster in 34 of 40 pairs.
- **String dictionary insertion** changed from 2.207 to 1.995 ms elapsed (-9.61%). The new build was faster in 29 of 30 pairs.
- **Zstandard decompression** changed from 2.966 to 2.695 ms elapsed (-9.15%). The new build was faster in 30 of 30 pairs.
- **BLAKE3** changed from 7.125 to 7.131 ms elapsed (+0.08%). The new build was faster in 9 of 30 pairs.
- **N-body** changed from 39.726 to 39.702 ms elapsed (-0.06%). The new build was faster in 17 of 30 pairs.
- **Service dispatch** changed from 5.898 to 5.911 ms elapsed (+0.23%). The new build was faster in 12 of 30 pairs.

The Zstandard change is in a native dependency of the benchmark. The Expenses query changed equally for all five languages. The [paired application verdicts](#paired-vela-builds) distinguish reliable gains from timing variations. The paired elapsed times above have no strict verdict.

### Limits of the application results

- The standard Tokens comparison with Blood had a lower Vela CPU median in the repeat by 11.5%. Vela finished faster in 23 of 30 pairs. The two-sided sign test gave p = 0.00522 against the corrected threshold of 0.00208. The [30,000-row export](#30000-row-token-exports) won against both rivals twice.
- On the [larger shuffled imports](#controlled-layouts-and-new-stream-sizes) with matching database page sizes, Expenses retained both wins against Rust. The differences with Blood were inconclusive for both page sizes. The shorter additional TCP stream also had inconclusive results in the repeat.
- Changes across sessions include differences in launch costs and machine conditions. For example, the Tokens CPU medians fell substantially between snapshots, while the paired test against the previous Vela executable split evenly. Use the paired tests to assess code changes.


Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md). Run `python3 bench/audit.py bench/results/v0.6-throughput` from the repository root to replay the paired comparisons and full workload medians.

## Reusable process workers

The [Vela-only jobs comparison](../../jobs/README.md) runs 128 short text transformations with a limit of four workers. Across 25 randomized pairs, fresh processes took **67.272 ms** and the reusable pool took **6.379 ms** in median elapsed time. The pool was faster in 24 pairs. This measures small jobs in fresh launches. It does not compare the pool with Blood or Rust. [All pairs](jobs.json).

## Changes in this 0.6.0-dev build

The baseline is the [previous 0.6 build](../v0.6-parallel/README.md) with the [integrated HTTP and Web packages](../v0.6-parallel/integrated/README.md) at `37cbd0e`. Both versions identify as 0.6.0-dev. The comparisons with [Blood](blood.md) and [Rust](rust.md) distinguish CPU time from elapsed time. The 41 workloads use the same inputs, rival programs and published checksums.

- **Dictionary insertion.** For a loop assigning source key positions to a second dictionary, the compiler can use a single runtime call. A distinct empty destination with enough reserved capacity allows each key to be retained and inserted with its original hash. Each insertion probes the destination independently. Uniqueness follows from iterating a single range of dictionary entries. Other cases preserve the checked path.
- **Ledger and byte counts.** The integer scanner checks the leading digit while testing the next seven bytes as a group when enough input remains. It preserves the signed range checks. For eligible high-bit masks, ARM64 vector counts use one comparison, with the original scalar tail for short inputs.
- **Expenses.** A statement-local SQLite table materializes the receipt data once and preserves numeric input order. This can use extra temporary space. All five programs use the updated SQL, including validation, duplicate handling and the same upsert. The paired Vela test compares the old and new queries.
- **Zstandard.** The [ARM64 native build](../../upstream/full/zstd.md) uses the pinned Zstandard C sources and changes extra-bit reads, prefetching and copies in the sequence decoder. It builds privately and keeps a system-library fallback. Its compilation cost is separate from decompression. Each call still allocates, decodes the complete frame, verifies it and folds every output byte.
- **BLAKE3.** A [control run on the baseline](../../blake3-control/README.md) compared Vela with a C caller linked to exactly the same four provider objects. Vela took 7.400 ms, C took 7.377–7.521 ms across five input alignments and Blood took 5.028 ms. Neither alignment nor Vela call overhead explained the gap. The provider remains unchanged.
- **Experiments left out.** Alternative BLAKE3 build flags, N-body scheduling and a dispatch loop rewrite failed to demonstrate reproducible gains. These workloads retain their original implementations.

### Native adapter costs

The [instrumented runs](codec-costs.json) separate buffer preparation, the native call and output processing. Each value is a median in milliseconds. Instrumentation timing and the earlier BLAKE3 control are independent of the four complete passes.

| Workload | Invocation | Setup | Native call | Finish |
| --- | --- | ---: | ---: | ---: |
| `zstd_decompress` | first | 0.001625 | 2.448875 | 0.530937 |
| `zstd_decompress` | later | 0.022146 | 2.144750 | 0.525459 |
| `blake3_16mb` | first | 0.000333 | 7.157770 | 0.000250 |
| `blake3_16mb` | later | 0.000250 | 7.165417 | 0.000209 |

### Wire codec follow-up

The same 250,000 records were allocated, encoded and decoded in each invocation. The [wire test](../../upstream/full/test_wire.py) checks payload bytes independently of the official checksum.

| Run | Vela ms | Blood ms | Rust ms | Vela vs faster rival |
| --- | ---: | ---: | ---: | ---: |
| Baseline run 1 | 9.876 | 10.336 | 12.658 | -4.4% |
| Baseline run 2 | 6.918 | 8.187 | 9.287 | -15.5% |
| Current run 1 | 6.869 | 8.188 | 9.268 | -16.1% |
| Current run 2 | 6.902 | 8.196 | 9.340 | -15.8% |

The decimal formatter was **fmt 12.2.1**. Both runs used the same compiler and adapter sources.

- Lower than Blood in both elapsed-time runs on 38 of 41 workloads.
- Lower than Rust in both elapsed-time runs on 38 of 41 workloads.
- Still missing a repeated lead over both rivals on `blake3_16mb`, `nbody`, `service_dispatch`, `zstd_decompress`.

### Close elapsed-time results

These rows were within 3% of the faster rival in at least one run. A negative percentage favors Vela. The official workload table uses elapsed time, so small leads contribute to the count of lowest medians but do not establish strict CPU wins.

| Workload | First run | Repeat |
| --- | ---: | ---: |
| `bytes_eq` | -4.235% | -2.744% |
| `arena_alloc_20k` | -2.397% | -6.465% |
| `nbody` | +1.838% | +2.023% |
| `service_dispatch` | +0.313% | -1.104% |

## What changed since the previous 0.6 build

The [previous results](../v0.6-parallel/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 36 workloads previously and 37 here. Using the integrated baseline, repeated application wins changed from 15 to 19 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — `map_str_insert`.
- Previous leads that did not repeat — none.
- Gained repeated application wins — `balance` vs Blood, `expenses` vs Blood, `expenses` vs Rust, `http` vs Rust, `ledger` vs Rust.
- Lost repeated application wins — `tokens` vs Blood.

### Previously unfinished workloads in the first two passes

A lead requires lower elapsed-time medians than both rivals in both sessions of the current comparison. Each difference below is relative to that run’s faster rival. Negative values favor Vela. This table includes every workload where the previous comparison lacked a repeated lead.

| Workload | First run | Repeat | Led both times |
| --- | ---: | ---: | --- |
| `blake3_16mb` | +48.27% | +46.84% | no |
| `map_str_insert` | -16.69% | -18.41% | yes |
| `nbody` | +1.84% | +2.02% | no |
| `service_dispatch` | +0.31% | -1.10% | no |
| `zstd_decompress` | +10.39% | +9.54% | no |

Vela gained a repeated lead on 1 of the 5 previously unfinished rows. 0 of the previous 36 repeated leads did not carry over.

### Four complete passes

All four passes used the same sources and build options with all six language orders. Each cell compares Vela’s median elapsed time with the faster rival. Negative values favor Vela. The number of leads counts even very small gaps, so a change of rank alone is weak evidence.

Vela led on **37 of 41** workloads in all four passes, compared with 36 previously. The four individual counts were 37, 38, 37, 38. The additional passes leave the original pair and the strict CPU verdicts unchanged.

- New four-pass leads — `map_str_insert`.
- Previous four-pass leads that did not repeat — none.
- No lead in any pass — `blake3_16mb`, `nbody`, `zstd_decompress`.

| Workload | Leads | [First](full.json) | [Repeat](full-repeat.json) | [Third](full-3.json) | [Fourth](full-4.json) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `blake3_16mb` | 0/4 | +48.270% | +46.839% | +47.215% | +47.395% |
| `zstd_decompress` | 0/4 | +10.391% | +9.545% | +10.209% | +10.340% |
| `nbody` | 0/4 | +1.838% | +2.023% | +2.470% | +1.893% |
| `service_dispatch` | 2/4 | +0.313% | -1.104% | +0.084% | -0.056% |
| `bytes_eq` | 4/4 | -4.235% | -2.744% | -2.284% | -2.370% |
| `str_join` | 4/4 | -3.374% | -4.564% | -4.371% | -4.349% |
| `arena_alloc_20k` | 4/4 | -2.397% | -6.465% | -4.299% | -5.420% |
| `hashmap` | 4/4 | -5.867% | -7.816% | -10.111% | -7.813% |
| `f64_parse_and_fmt` | 4/4 | -9.799% | -8.774% | -8.937% | -8.092% |
| `heapsort` | 4/4 | -9.653% | -8.875% | -9.579% | -8.751% |
| `bytes_find_any` | 4/4 | -9.674% | -10.104% | -10.385% | -9.853% |
| `nested_map_vec_mut` | 4/4 | -12.931% | -12.615% | -13.733% | -13.162% |
| `vec_sort_u64` | 4/4 | -14.514% | -14.870% | -13.700% | -13.912% |
| `sha256_16mb` | 4/4 | -14.693% | -14.551% | -14.529% | -14.537% |
| `wire_varint_codec` | 4/4 | -16.103% | -15.790% | -13.143% | -15.783% |
| `interner_100k` | 4/4 | -15.576% | -16.982% | -16.488% | -16.839% |
| `ast_enum_fold` | 4/4 | -16.928% | -17.246% | -16.816% | -15.798% |
| `map_str_insert` | 4/4 | -16.689% | -18.414% | -15.753% | -17.279% |
| `alloc_churn_mixed` | 4/4 | -18.446% | -17.660% | -19.367% | -19.333% |
| `vec_sum_i64` | 4/4 | -20.215% | -23.856% | -18.919% | -18.152% |
| `map_count_words` | 4/4 | -20.950% | -20.853% | -19.708% | -20.747% |
| `utf8_validate_16mb` | 4/4 | -21.788% | -22.230% | -21.858% | -22.160% |
| `hex_decode` | 4/4 | -24.447% | -27.704% | -24.555% | -25.156% |
| `hex_encode` | 4/4 | -25.775% | -26.144% | -30.615% | -27.938% |
| `fails_propagate` | 4/4 | -28.016% | -29.328% | -29.009% | -30.089% |
| `closure_hof_chain` | 4/4 | -33.266% | -33.268% | -33.241% | -33.517% |
| `map_insert_u64` | 4/4 | -35.564% | -35.605% | -36.017% | -35.643% |
| `str_to_u64` | 4/4 | -37.031% | -38.266% | -37.019% | -36.815% |
| `json_parse` | 4/4 | -37.598% | -35.041% | -37.155% | -37.262% |
| `u64_to_str` | 4/4 | -40.777% | -40.874% | -40.904% | -40.929% |
| `diff_10k` | 4/4 | -47.149% | -46.970% | -47.597% | -46.678% |
| `bitset_and` | 4/4 | -53.178% | -52.474% | -53.422% | -52.117% |
| `vec_sort_str` | 4/4 | -55.791% | -55.495% | -56.131% | -56.189% |
| `particles` | 4/4 | -57.980% | -57.165% | -57.612% | -57.649% |
| `str_split_lines` | 4/4 | -63.389% | -63.201% | -62.287% | -62.665% |
| `vec_push_pop` | 4/4 | -75.838% | -76.082% | -75.879% | -76.242% |
| `map_u64_lookup` | 4/4 | -81.393% | -81.253% | -81.476% | -81.173% |
| `str_push` | 4/4 | -81.486% | -81.208% | -81.431% | -81.404% |
| `vec_push` | 4/4 | -82.573% | -82.463% | -81.875% | -82.263% |
| `bytes_push` | 4/4 | -87.994% | -90.583% | -90.313% | -90.605% |
| `vec_index_write` | 4/4 | -99.853% | -99.846% | -99.849% | -99.853% |

### Four-pass times for the five original gaps

The table includes each workload that missed a lead in the previous four passes, plus any new misses. Times are the median of the four session medians in milliseconds. The lead count above still requires Vela to finish ahead of both rivals in every session.

| Workload | Vela | Blood | Rust | Vela vs Blood | Vela vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| `blake3_16mb` | 7.161 | 4.846 | 7.159 | +47.79% | +0.04% |
| `map_str_insert` | 1.990 | 2.414 | 4.046 | -17.56% | -50.82% |
| `nbody` | 39.720 | 68.363 | 38.957 | -41.90% | +1.96% |
| `service_dispatch` | 5.969 | 5.963 | 5.958 | +0.11% | +0.19% |
| `zstd_decompress` | 2.702 | 2.452 | 2.942 | +10.17% | -8.16% |

### Paired Vela builds

Both versions ran against the same input in [40 randomized pairs per app](versions.json) after one warm-up each. Each version went first in 20 pairs. The [runner](../../versions.py) verified every answer and checked the SQLite rows after every import. These verdicts compare the candidate with the baseline using the 3% margin and a two-sided sign test at 0.05 divided by ten. This is separate from the repeated comparison with Blood and Rust.

| App | Baseline CPU ms | Current CPU ms | Change | Current faster | Same binary | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 2.015 | 2.049 | +1.69% | 23/40 | yes | inconclusive |
| ledger | 2.638 | 2.540 | -3.70% | 34/40 | no | win |
| manifest | 1.627 | 1.623 | -0.25% | 19/40 | yes | inconclusive |
| balance | 7.918 | 8.002 | +1.06% | 12/40 | yes | inconclusive |
| tokens | 1.319 | 1.292 | -2.01% | 20/40 | no | inconclusive |
| expenses | 9.012 | 7.133 | -20.86% | 40/40 | no | win |
| http | 5.059 | 5.035 | -0.46% | 24/40 | no | inconclusive |
| http-patch | 5.338 | 5.392 | +1.00% | 11/40 | yes | inconclusive |
| tcp | 1.599 | 1.643 | +2.72% | 16/40 | no | inconclusive |
| fanout | 2.630 | 2.592 | -1.44% | 23/40 | no | inconclusive |

**Expense report rendering.** The extra comparison used the same 2,503 imported receipts for both builds. Every report matched the baseline HTML byte for byte and the database still matched the input at the end. Median process CPU changed from 2.714 to 2.725 ms (+0.41%). The new build was faster in 21 of 40 pairs. This supplemental measurement has no effect on the verdict for importing receipts.

### Paired Vela workloads

Each full-suite executable in the [paired comparison](../../port_versions.py) was built from its corresponding Vela sources and driver. Both assembly hashes matched the respective full-suite reports. Both builds use the same BLAKE3 provider. The current build replaces the system Zstandard library with the private decoder described above. Object hashes are recorded for each build. For each workload, 30 pairs ran in shuffled order with each build first 15 times. Each process checked the published answer and reported the elapsed-time median of five calls. These [diagnostic samples](paired-ports.json) have no strict CPU verdict.

| Workload | Baseline ms | Current ms | Change | Current faster |
| --- | ---: | ---: | ---: | ---: |
| `map_str_insert` | 2.207 | 1.995 | -9.61% | 29/30 |
| `service_dispatch` | 5.898 | 5.911 | +0.23% | 12/30 |
| `nbody` | 39.726 | 39.702 | -0.06% | 17/30 |
| `blake3_16mb` | 7.125 | 7.131 | +0.08% | 9/30 |
| `zstd_decompress` | 2.966 | 2.695 | -9.15% | 30/30 |
| `wire_varint_codec` | 6.886 | 6.901 | +0.22% | 13/30 |

### Longer application comparisons

The [Expenses and TCP observations](bulk-pairs.json) and [Manifest and fanout recheck](stability.json) use the same executables as the 40-pair comparison, with 160 new launches of each build for each app. Every result was checked. The CPU and elapsed differences compare medians of the new samples alone. These diagnostics leave the standard app verdicts unchanged.

| Application | Previous CPU ms | Current CPU ms | CPU change | Current faster on CPU | Wall change |
| --- | ---: | ---: | ---: | ---: | ---: |
| expenses | 8.940 | 6.985 | -21.87% | 160/160 | -18.33% |
| tcp | 1.650 | 1.643 | -0.45% | 80/160 | -0.25% |
| manifest | 1.609 | 1.609 | +0.00% | 85/160 | -0.23% |
| fanout | 2.579 | 2.567 | -0.47% | 80/160 | -0.53% |

## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

| Workload | Rival | First run | Repeat |
| --- | --- | --- | --- |
| `tokens` | Blood | -16.13% · 25/30 · win | -11.54% · 23/30 · pairs |

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 2.667 | 2.205 | -17.3% | 83.065 | 57.669 | 35,304 | 35,304 |
| ledger | 3.717 | 2.776 | -25.3% | 64.108 | 58.951 | 35,384 | 35,384 |
| manifest | 2.364 | 1.920 | -18.8% | 94.886 | 58.075 | 52,680 | 52,680 |
| balance | 9.016 | 8.348 | -7.4% | 82.452 | 56.925 | 36,536 | 36,536 |
| tokens | 2.087 | 1.472 | -29.5% | 91.716 | 61.798 | 53,176 | 53,176 |
| expenses | 10.896 | 7.404 | -32.1% | 112.147 | 99.487 | 89,880 | 89,880 |
| http | 6.288 | 5.065 | -19.5% | 71.272 | 61.800 | 35,768 | 35,768 |
| http-patch | 6.779 | 5.473 | -19.3% | 81.061 | 65.888 | 90,616 | 90,616 |
| tcp | 2.695 | 1.859 | -31.0% | 76.313 | 59.005 | 53,064 | 53,064 |
| fanout | 4.678 | 4.555 | -2.6% | 89.213 | 59.238 | 70,840 | 70,840 |

The standard Tokens benchmark validates the same 1,009-row models export in all five languages. The separate offline discovery test below uses an isolated synthetic home. The HTTP transport is shared by several clients.

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `heapsort` | 60.899 | 50.933 | -16.4% | yes |
| `nbody` | 42.054 | 39.699 | -5.6% | no |
| `wire_varint_codec` | 8.397 | 6.885 | -18.0% | yes |
| `zstd_decompress` | 3.901 | 2.694 | -30.9% | no |
| `map_insert_u64` | 10.996 | 10.203 | -7.2% | yes |
| `sha256_16mb` | 6.057 | 5.407 | -10.7% | yes |
| `u64_to_str` | 12.331 | 11.687 | -5.2% | yes |
| `particles` | 22.669 | 22.116 | -2.4% | yes |
| `map_str_insert` | 2.410 | 1.990 | -17.4% | yes |
| `alloc_churn_mixed` | 15.083 | 14.679 | -2.7% | yes |
| `map_count_words` | 5.999 | 5.610 | -6.5% | yes |
| `hashmap` | 3.304 | 2.930 | -11.3% | yes |
| `f64_parse_and_fmt` | 3.144 | 2.801 | -10.9% | yes |
| `ast_enum_fold` | 2.704 | 2.394 | -11.5% | yes |
| `str_join` | 12.562 | 12.263 | -2.4% | yes |
| `bytes_find_any` | 8.834 | 8.610 | -2.5% | yes |
| `nested_map_vec_mut` | 4.341 | 4.137 | -4.7% | yes |
| `service_dispatch` | 6.152 | 6.008 | -2.3% | no |
| `vec_push_pop` | 0.769 | 0.634 | -17.6% | yes |
| `utf8_validate_16mb` | 0.733 | 0.673 | -8.2% | yes |
| `diff_10k` | 1.078 | 1.032 | -4.3% | yes |
| `vec_sort_str` | 0.916 | 0.894 | -2.4% | yes |
| `vec_sort_u64` | 0.628 | 0.609 | -3.0% | yes |
| `str_to_u64` | 0.631 | 0.615 | -2.5% | yes |
| `fails_propagate` | 1.393 | 1.378 | -1.1% | yes |
| `bytes_eq` | 0.159 | 0.145 | -9.0% | yes |
| `closure_hof_chain` | 0.508 | 0.496 | -2.4% | yes |
| `json_parse` | 1.229 | 1.219 | -0.8% | yes |
| `interner_100k` | 0.694 | 0.684 | -1.3% | yes |
| `blake3_16mb` | 7.290 | 7.283 | -0.1% | no |
| `bytes_push` | 0.132 | 0.125 | -5.0% | yes |
| `vec_sum_i64` | 0.293 | 0.289 | -1.6% | yes |
| `hex_decode` | 0.217 | 0.215 | -0.9% | yes |
| `vec_push` | 0.266 | 0.264 | -0.7% | yes |
| `str_push` | 0.074 | 0.073 | -2.2% | yes |
| `arena_alloc_20k` | 0.321 | 0.320 | -0.4% | yes |
| `map_u64_lookup` | 0.067 | 0.066 | -1.8% | yes |
| `bitset_and` | 0.022 | 0.022 | -0.3% | yes |
| `vec_index_write` | 0.00154 | 0.00152 | -1.4% | yes |
| `hex_encode` | 0.097 | 0.102 | +4.9% | yes |
| `str_split_lines` | 0.285 | 0.313 | +10.0% | yes |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects five checked counters and one price offset per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.230 | 3.538 | 5.837 | 3.728 | 50.681 | win | win | win | win |
| ledger | 2.786 | 3.347 | 3.369 | 3.236 | 72.387 | win | win | win | win |
| manifest | 2.003 | 2.431 | 2.622 | 9.498 | 46.502 | win | win | win | win |
| balance | 8.332 | 8.751 | 8.805 | 8.485 | 48.595 | win | win | inconclusive | win |
| tokens | 1.423 | 1.696 | 1.699 | 3.093 | 42.981 | win | win | win | win |
| expenses | 7.371 | 7.755 | 7.894 | 9.575 | 49.141 | win | win | win | win |
| http | 5.066 | 5.587 | 5.554 | 5.612 | 44.803 | win | win | win | win |
| http-patch | 5.514 | 5.952 | 5.923 | 5.900 | 44.741 | win | win | win | win |
| tcp | 1.810 | 2.324 | 2.215 | 2.084 | 43.572 | win | win | inconclusive | win |
| fanout | 4.546 | 6.686 | 5.609 | 4.055 | 49.063 | win | win | loss | win |

Vela vs Blood and Rust · 20 won · 0 lost · 0 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.179 | 3.591 | 5.878 | 3.663 | 50.247 | win | win | win | win |
| ledger | 2.767 | 3.333 | 3.309 | 3.209 | 72.096 | win | win | win | win |
| manifest | 1.836 | 2.341 | 2.546 | 9.275 | 46.300 | win | win | win | win |
| balance | 8.364 | 8.773 | 8.731 | 8.457 | 48.292 | win | win | inconclusive | win |
| tokens | 1.522 | 1.720 | 1.789 | 3.194 | 44.306 | inconclusive | win | win | win |
| expenses | 7.436 | 7.769 | 7.929 | 9.528 | 48.941 | win | win | win | win |
| http | 5.063 | 5.539 | 5.462 | 5.471 | 44.382 | win | win | win | win |
| http-patch | 5.433 | 5.870 | 5.905 | 5.877 | 44.402 | win | win | win | win |
| tcp | 1.909 | 2.420 | 2.326 | 2.109 | 44.815 | win | win | win | win |
| fanout | 4.564 | 6.712 | 5.660 | 4.097 | 50.053 | win | win | inconclusive | win |

Vela vs Blood and Rust · 19 won · 0 lost · 1 inconclusive

Vela won 19 of 20 comparisons twice. The remaining 1 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `manifest`, `balance`, `expenses`, `http`, `http-patch`, `tcp`, `fanout`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `balance`, `tokens`, `expenses`, `http`, `http-patch`, `tcp`, `fanout`.

Vela had lower median CPU time than both rivals on 10 of 10 apps in both runs. The strict comparison also requires a sufficient margin and consistent paired results.

### Concurrent downloads · CPU and elapsed milliseconds

| Run | Vela CPU | Vela elapsed | Blood CPU | Blood elapsed | Rust CPU | Rust elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline run 1 | 4.724 | 9.947 | 6.792 | 10.876 | 6.264 | 11.441 |
| Baseline run 2 | 4.631 | 11.000 | 6.800 | 12.139 | 6.037 | 12.228 |
| Current run 1 | 4.546 | 12.615 | 6.686 | 13.755 | 5.609 | 13.743 |
| Current run 2 | 4.564 | 12.515 | 6.712 | 13.744 | 5.660 | 13.803 |

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 67.486 | 79.549 | 79.412 | win | win | 126.919 | 138.965 | 140.938 |
| [pool · 4 / 4](pool.json) | 85.910 | 96.674 | 101.036 | win | win | 87.468 | 88.788 | 92.403 |
| [web-repeat · 1 / 1](web-repeat.json) | 69.739 | 81.250 | 81.219 | win | win | 129.057 | 143.100 | 141.588 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 86.446 | 98.873 | 99.853 | win | win | 87.927 | 91.416 | 88.871 |

Vela won all 4 comparisons in both runs.

### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 1.810 | 3.067 | 328.817 | 165288 |
| web · 1 | Blood | 1.901 | 3.161 | 598.803 | 473112 |
| web · 1 | Rust | 2.236 | 3.482 | 391.325 | 1517768 |
| pool · 4 | Vela | 6.198 | 10.329 | 333.712 | 165288 |
| pool · 4 | Blood | 6.507 | 10.772 | 593.308 | 473112 |
| pool · 4 | Rust | 8.010 | 12.047 | 379.026 | 1517768 |
| web-repeat · 1 | Vela | 1.810 | 2.929 | 337.124 | 165288 |
| web-repeat · 1 | Blood | 1.904 | 3.111 | 589.053 | 473112 |
| web-repeat · 1 | Rust | 2.307 | 3.509 | 394.418 | 1517768 |
| pool-repeat · 4 | Vela | 6.260 | 10.302 | 338.194 | 165288 |
| pool-repeat · 4 | Blood | 6.644 | 10.681 | 590.202 | 473112 |
| pool-repeat · 4 | Rust | 8.140 | 12.389 | 377.810 | 1517768 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

### Paired Vela notebook servers

The [server runner](../../web_versions.py) alternated the baseline and current worker builds in 40 balanced pairs per configuration. Each worker warmed up on four requests. Each measured batch served 64 new connections. The [raw observations](web-versions.json) include per-process CPU readings and assembly digests. The [longer recheck](web-recheck.json) used 160 new pairs and an independent seed because CPU per request increased in the initial four-worker comparison. Both assembly digests matched the first comparison. These are diagnostic comparisons. The repeated three-language results and all losses stay in the table above.

| Workers | Pairs | Baseline CPU µs/request | Current CPU µs/request | CPU change | Current faster on CPU | Baseline wall µs/request | Current wall µs/request | Wall change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 40 | 66.073 | 66.351 | +0.42% | 18 | 124.950 | 124.940 | -0.01% |
| 4 | 40 | 83.770 | 86.417 | +3.16% | 15 | 87.054 | 87.185 | +0.15% |
| 1 | 160 | 67.343 | 67.408 | +0.10% | 76 | 133.473 | 132.303 | -0.88% |
| 4 | 160 | 92.445 | 93.527 | +1.17% | 77 | 104.763 | 107.406 | +2.52% |

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **37 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 38, equal on 0 and higher on 3.
- Against Rust the Vela median was lower on 38, equal on 0 and higher on 3.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **38 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `service_dispatch`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 39, equal on 0 and higher on 2.
- Against Rust the Vela median was lower on 39, equal on 0 and higher on 2.

Vela had the lowest median in both runs on `vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

The table ranks up to five workloads by extra time per call relative to the faster rival in the repeat. Input sizes differ, so the list prioritizes time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `blake3_16mb` | 7.377 | Blood | 5.024 | 2.353 |
| `nbody` | 39.750 | Rust | 38.962 | 0.788 |
| `zstd_decompress` | 2.688 | Blood | 2.454 | 0.234 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.287 | 0.414 | 0.360 | 0.290 | 0.392 | 0.381 |
| `bytes_eq` | 0.142 | 0.152 | 0.148 | 0.148 | 0.157 | 0.152 |
| `str_split_lines` | 0.307 | 0.846 | 0.838 | 0.319 | 0.867 | 0.872 |
| `u64_to_str` | 11.568 | 19.533 | 26.569 | 11.807 | 19.969 | 26.870 |
| `str_to_u64` | 0.607 | 0.964 | 2.289 | 0.623 | 1.009 | 2.308 |
| `hex_encode` | 0.104 | 0.140 | 0.141 | 0.100 | 0.138 | 0.136 |
| `hex_decode` | 0.215 | 0.285 | 0.905 | 0.214 | 0.296 | 0.911 |
| `json_parse` | 1.197 | 1.918 | 6.890 | 1.240 | 1.909 | 7.066 |
| `blake3_16mb` | 7.189 | 4.848 | 7.177 | 7.377 | 5.024 | 7.370 |
| `arena_alloc_20k` | 0.321 | 0.329 | 0.348 | 0.318 | 0.340 | 0.358 |
| `interner_100k` | 0.679 | 0.804 | 2.682 | 0.690 | 0.831 | 2.754 |
| `bitset_and` | 0.022 | 0.054 | 0.047 | 0.022 | 0.054 | 0.047 |
| `map_u64_lookup` | 0.066 | 0.354 | 0.443 | 0.066 | 0.353 | 0.438 |
| `map_str_insert` | 1.988 | 2.386 | 4.015 | 1.992 | 2.442 | 4.078 |
| `diff_10k` | 1.018 | 2.238 | 1.927 | 1.045 | 2.239 | 1.971 |
| `str_push` | 0.072 | 0.631 | 0.387 | 0.073 | 0.642 | 0.390 |
| `map_count_words` | 5.602 | 7.086 | 8.026 | 5.618 | 7.098 | 8.171 |
| `vec_sort_str` | 0.895 | 2.144 | 2.024 | 0.893 | 2.110 | 2.006 |
| `str_join` | 12.314 | 12.744 | 15.870 | 12.213 | 12.797 | 15.865 |
| `vec_sort_u64` | 0.608 | 0.711 | 1.958 | 0.610 | 0.716 | 1.953 |
| `bytes_push` | 0.125 | 1.042 | 1.342 | 0.125 | 1.538 | 1.328 |
| `map_insert_u64` | 10.200 | 15.829 | 46.768 | 10.206 | 15.849 | 46.998 |
| `vec_index_write` | 0.0015 | 1.118 | 1.020 | 0.00154 | 1.138 | 1.003 |
| `vec_push_pop` | 0.624 | 2.585 | 4.676 | 0.643 | 2.690 | 4.362 |
| `vec_push` | 0.261 | 1.500 | 3.233 | 0.267 | 1.521 | 3.292 |
| `heapsort` | 50.815 | 56.500 | 56.245 | 51.050 | 57.362 | 56.022 |
| `nbody` | 39.648 | 68.280 | 38.932 | 39.750 | 68.444 | 38.962 |
| `particles` | 21.878 | 97.121 | 52.066 | 22.353 | 98.240 | 52.185 |
| `hashmap` | 2.957 | 3.141 | 3.243 | 2.904 | 3.150 | 3.206 |
| `ast_enum_fold` | 2.411 | 2.960 | 2.902 | 2.377 | 2.935 | 2.872 |
| `closure_hof_chain` | 0.496 | 0.743 | 0.744 | 0.496 | 0.743 | 0.743 |
| `fails_propagate` | 1.392 | 1.934 | 2.159 | 1.365 | 1.931 | 2.192 |
| `service_dispatch` | 5.979 | 5.963 | 5.960 | 6.037 | 6.104 | 6.108 |
| `alloc_churn_mixed` | 14.593 | 17.893 | 21.181 | 14.766 | 17.933 | 21.449 |
| `nested_map_vec_mut` | 4.129 | 4.749 | 4.742 | 4.145 | 4.743 | 4.778 |
| `bytes_find_any` | 8.606 | 32.826 | 9.528 | 8.614 | 32.871 | 9.583 |
| `utf8_validate_16mb` | 0.673 | 0.861 | 1.204 | 0.672 | 0.864 | 1.211 |
| `f64_parse_and_fmt` | 2.799 | 3.103 | 3.828 | 2.804 | 3.074 | 3.815 |
| `wire_varint_codec` | 6.869 | 8.188 | 9.268 | 6.902 | 8.196 | 9.340 |
| `zstd_decompress` | 2.699 | 2.445 | 2.935 | 2.688 | 2.454 | 2.929 |
| `sha256_16mb` | 5.410 | 6.346 | 6.342 | 5.404 | 6.393 | 6.325 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The hash table stores one-based indices in a zero-initialized array. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters cover floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.282 | 0.329 | 0.331 | 0.329 | 10.014 | win | win |
| u64_to_str | 11.375 | 19.403 | 106.492 | 73.839 | 209.012 | win | win |
| vec_index_write | 0.00141 | 0.996 | 0.993 | 0.997 | 6.981 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.282 | 0.331 | 0.340 | 0.339 | 10.135 | win | win |
| u64_to_str | 11.362 | 19.462 | 109.338 | 74.327 | 209.634 | win | win |
| vec_index_write | 0.00142 | 0.999 | 0.997 | 1.005 | 7.231 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.149 | 1.986 | 1.987 | 1.995 | 16.457 | win | win |
| lcg | 0.062 | 3.982 | 3.983 | 3.996 | 7.978 | win | win |
| remainder | 3.242 | 3.982 | 3.978 | 3.987 | 4.018 | win | win |
| hailstone | 1.580 | 1.997 | 1.998 | 2.002 | 6.572 | win | win |
| strings | 0.639 | 1.129 | 2.988 | 2.257 | 1.602 | win | win |
| structs | 2.986 | 3.724 | 3.725 | 3.729 | 28.297 | win | win |
| heap | 0.735 | 2.021 | 2.028 | 2.032 | 29.441 | win | win |
| modules | 0.022 | 0.751 | 0.742 | 0.742 | 16.216 | win | win |
| signed | 1.133 | 1.537 | 1.275 | 1.542 | 8.950 | win | win |
| smooth | 1.541 | 1.975 | 1.979 | 1.493 | 7.358 | win | win |
| window | 1.156 | 2.039 | 2.035 | 2.041 | 14.453 | win | win |
| counts | 0.623 | 1.150 | 1.895 | 2.287 | 2.145 | win | win |
| packets | 0.287 | 1.123 | 1.124 | 1.122 | 18.337 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.149 | 1.995 | 1.993 | win | win |
| lcg | 0.062 | 3.979 | 3.979 | win | win |
| remainder | 3.250 | 3.978 | 3.980 | win | win |
| hailstone | 1.583 | 2.006 | 2.004 | win | win |
| strings | 0.650 | 1.131 | 2.960 | win | win |
| structs | 2.993 | 3.746 | 3.735 | win | win |
| heap | 0.741 | 2.035 | 2.040 | win | win |
| modules | 0.022 | 0.753 | 0.747 | win | win |
| signed | 1.136 | 1.545 | 1.285 | win | win |
| smooth | 1.554 | 1.980 | 1.990 | win | win |
| window | 1.157 | 2.048 | 2.045 | win | win |
| counts | 0.642 | 1.171 | 1.904 | win | win |
| packets | 0.294 | 1.128 | 1.126 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Vela won all 26 comparisons in both runs.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 6.165 | 7.741 | 2.48 |
| cold | tokscale | 44.426 | 145.037 | 19.30 |
| warm | vela | 7.253 | 8.849 | 2.47 |
| warm | tokscale | 40.027 | 17.701 | 17.76 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.

## 30,000-row token exports

This supplemental run keeps the CPU correction for all six CLI apps. The same synthetic model export and independent price oracle were used in every language. CPU medians are in milliseconds. The Vela binary hashes matched the corresponding builds in the ten-app comparison. The larger fixture does not affect the ten-app score.

[large-tokens.json](large-tokens.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| tokens-large | 4.290 | 6.200 | 7.889 | 42.502 | 67.872 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 0 inconclusive

[large-tokens-repeat.json](large-tokens-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| tokens-large | 4.271 | 6.195 | 7.904 | 42.023 | 67.784 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 0 inconclusive

In [40 paired launches](large-versions.json), median CPU time went from 4.085 to 4.096 ms (+0.27%). The new Vela build used less CPU in 24 pairs.

## Controlled layouts and new stream sizes

The [extra runner](../../bulk.py) uses the same five programs over four inputs outside the standard ten-app comparison. The first two cases import the same shuffled 4,507 receipts and 100 updates into empty, initialized databases with a common page size. The other cases transfer a fresh random stream of 128 KiB plus 17 bytes or 12 MiB plus 73 bytes. The socket implementations remain different. CPU times include launching the program and are in milliseconds. Each case uses 30 balanced rounds and a two-sided sign test with a 0.05/16 threshold.

[bulk.json](bulk.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| expenses-4096 | 12.493 | 12.666 | 12.970 | 15.768 | 54.324 | inconclusive | win | win | win |
| expenses-16384 | 12.098 | 12.315 | 12.601 | 15.405 | 53.929 | inconclusive | win | win | win |
| tcp-131089 | 1.440 | 1.643 | 1.531 | 1.339 | 41.913 | win | win | inconclusive | win |
| tcp-12582985 | 2.542 | 3.530 | 3.352 | 3.188 | 47.220 | win | win | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 2 inconclusive

[bulk-repeat.json](bulk-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| expenses-4096 | 12.310 | 12.516 | 12.777 | 15.505 | 53.767 | inconclusive | win | win | win |
| expenses-16384 | 12.024 | 12.275 | 12.591 | 15.348 | 53.736 | inconclusive | win | win | win |
| tcp-131089 | 1.435 | 1.622 | 1.515 | 1.339 | 41.809 | inconclusive | inconclusive | inconclusive | win |
| tcp-12582985 | 2.537 | 3.530 | 3.386 | 3.231 | 47.083 | win | win | win | win |

Vela vs Blood and Rust · 4 won · 0 lost · 4 inconclusive

### Wall time on the additional inputs · milliseconds

| Run | Workload | Vela | Blood | Rust | C | PHP |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | expenses-4096 | 14.846 | 14.994 | 15.225 | 18.152 | 58.142 |
| 1 | expenses-16384 | 14.541 | 14.725 | 15.019 | 17.872 | 58.097 |
| 1 | tcp-131089 | 2.955 | 3.181 | 3.037 | 2.815 | 45.877 |
| 1 | tcp-12582985 | 6.143 | 6.554 | 6.789 | 6.197 | 51.174 |
| 2 | expenses-4096 | 14.515 | 14.827 | 14.980 | 17.619 | 57.546 |
| 2 | expenses-16384 | 14.255 | 14.574 | 15.008 | 17.697 | 57.753 |
| 2 | tcp-131089 | 2.901 | 3.140 | 2.993 | 2.737 | 45.627 |
| 2 | tcp-12582985 | 6.109 | 6.450 | 6.816 | 6.146 | 50.954 |
