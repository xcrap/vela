# Vela 0.6 concurrent networking and server performance

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**Vela led both rivals on 36 of 41 workloads in all four passes**, compared with 34 in the previous build. All three languages matched every published checksum. These [four-pass results](#four-complete-passes) compare elapsed time, including small differences.

**The strict kernel gate passed.** Vela won 26 of 26 kernel comparisons, 14 of 20 application comparisons and 4 of 4 notebook server comparisons in both CPU runs.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 14 | 0 | 6 |
| Apps including HTTP and TCP | 2 | 19 | 0 | 1 |
| Notebook server | 1 | 4 | 0 | 0 |
| Notebook server | 2 | 4 | 0 | 0 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 26 | 0 | 0 |
| Vela kernels | 2 | 26 | 0 | 0 |

- Four streams, fanout · 13.098 ms elapsed. Blood 13.922 ms, Rust 13.317 ms.
- Four streams, fanout-repeat · 12.562 ms elapsed. Blood 13.576 ms, Rust 13.688 ms.
- Four workers, pool · 134.10 µs CPU per request. Blood 149.01 µs (win), Rust 151.78 µs (win).
- Four workers, pool-repeat · 85.25 µs CPU per request. Blood 96.34 µs (win), Rust 99.88 µs (win).

The [paired server comparison](#paired-vela-notebook-servers) isolates the change between Vela builds. The application verdicts measure process CPU. Wall times can move differently, especially for concurrent downloads.

### What the paired tests show

Compared directly with the earlier Vela executable, UTF-8 validation took 21.0% less elapsed time and N-body took 4.5% less. Both finished sooner in all 30 pairs. The byte comparison and string join changed by less than 1% in the paired tests, so their improved ranks have weak evidence of a speedup. The wire codec led both rivals in every pass.

Four-worker CPU per request fell 6.9% across 40 pairs. The four-stream client shows more variation. Its initial 40 pairs had a 1.0% higher median elapsed time. The 160-pair recheck showed a 9.5% lower median, with the new client faster in 92 pairs. Its CPU change in that recheck was only −1.2%. Machine load varied between sessions. Compare builds within each session and treat small rank changes cautiously.

BLAKE3 and Zstandard have the largest remaining gaps. Those library-assisted timings include the chosen native implementations. Service dispatch was within 0.3% of the fastest rival in all four passes. String-map insertion missed a lead by 0.14% once. N-body still trailed Rust by 0.85–4.69%.


Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md). Run `python3 bench/audit.py bench/results/v0.6-parallel` from the repository root to replay the paired comparisons and full workload medians.

## Reusable process workers

The [Vela-only jobs comparison](../../jobs/README.md) runs 128 short text transformations with a limit of four workers. Across 25 randomized pairs, fresh processes took **64.776 ms** and the reusable pool took **6.412 ms** in median elapsed time. The pool was faster in 24 pairs. This measures small jobs in fresh launches. It does not compare the pool with Blood or Rust. [All pairs](jobs.json).

## Integration with HTTP and Web

The [additional application and server checks](integrated/README.md) include the newer HTTP and Web commits. Vela repeated 15 of 20 strict application wins and all four server wins in those sessions. The full suite still generated identical Vela assembly. The additional measurements include a separate profile of Zstandard and BLAKE3.

## Changes in this 0.6.0-dev build

The baseline is the [previous 0.6 build](../v0.6-bulk/README.md) at `0dad4bb`. Both versions identify as 0.6.0-dev. The direct comparisons with [Blood](blood.md) and [Rust](rust.md) show where elapsed times differ from CPU. The normal fixtures, rival programs and thresholds are unchanged.

This snapshot was built in isolation from the baseline with the changes below. Later HTTP transport and Web framework work is outside this measurement. The Web benchmark exercises the portable notebook server with a real SQLite database.

- **Four concurrent downloads.** On macOS, batched TCP readers can use one-shot kqueue read filters. A full polling rotation at the next millisecond or after 16 waits gives short reads a turn even when another connection is continuously ready. Other task types and Linux retain poll. The example requests 32 KiB batches, down from 64 KiB, and checks every byte through EOF.
- **Server allocations.** The opt-in SQLite worker adds 256 aligned slots of 128 bytes each alongside its 72 KiB page pool. The total is 104 KiB per process plus connection-local lookaside. Larger requests and overflow go to the original allocator. Every request opens a fresh connection. No query or row cache was added.
- **UTF-8 validation.** After a dense run the ARM64 validator can group 1,024 bytes by position. It skips redundant ASCII in the multibyte checks only after proving both the byte and its predecessor are ASCII. It still checks for NUL, preserves sequence boundaries, and falls back on ordinary validation for unsuitable groups. A scalar reference checked 36,818,412 calls per build under two ARM64 compiler targets.
- **Numerical code.** The ARM64 backend schedules independent square roots and divisions ahead of their consumers. It keeps read-only values live until they are overwritten. Each lane keeps its original operation order and zero-divisor checks with scalar replay on error.
- **Rejected trials.** Changes to short string copies, byte scans, dispatch loop alignment, BLAKE3 build flags and Zstandard context reuse did not produce reliable gains. These rows keep their existing implementations. No rival, checksum, input, comparison threshold or published workload was changed.

### Wire codec follow-up

The same 250,000 records were allocated, encoded and decoded in each invocation. The [wire test](../../upstream/full/test_wire.py) checks payload bytes independently of the official checksum.

| Run | Vela ms | Blood ms | Rust ms | Vela vs faster rival |
| --- | ---: | ---: | ---: | ---: |
| Baseline run 1 | 7.960 | 9.507 | 10.940 | -16.3% |
| Baseline run 2 | 7.115 | 8.498 | 9.777 | -16.3% |
| Current run 1 | 9.876 | 10.336 | 12.658 | -4.4% |
| Current run 2 | 6.918 | 8.187 | 9.287 | -15.5% |

The decimal formatter was **fmt 12.2.1**. Both runs used the same compiler and adapter sources.

- Lower than Blood in both elapsed-time runs on 37 of 41 workloads.
- Lower than Rust in both elapsed-time runs on 38 of 41 workloads.
- Still missing a repeated lead over both rivals on `blake3_16mb`, `map_str_insert`, `nbody`, `service_dispatch`, `zstd_decompress`.

### Close elapsed-time results

These rows were within 3% of the faster rival in at least one run. A negative percentage favors Vela. The official workload table uses elapsed time, so small leads contribute to the count of lowest medians but do not establish strict CPU wins.

| Workload | First run | Repeat |
| --- | ---: | ---: |
| `bytes_eq` | -6.773% | -2.902% |
| `arena_alloc_20k` | -2.955% | -4.629% |
| `map_str_insert` | +0.137% | -7.853% |
| `nbody` | +4.686% | +1.707% |
| `service_dispatch` | +0.285% | +0.104% |

## What changed since the previous 0.6 build

The [previous results](../v0.6-bulk/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 35 workloads previously and 36 here. Repeated application wins changed from 17 to 14 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — `str_join`, `utf8_validate_16mb`.
- Previous leads that did not repeat — `map_str_insert`.
- Gained repeated application wins — `expenses` vs Blood.
- Lost repeated application wins — `balance` vs Blood, `balance` vs Rust, `http` vs Blood, `tokens` vs Rust.

### Previously unfinished workloads in the first two passes

A lead requires lower elapsed-time medians than both rivals in both sessions of the current comparison. Each difference below is relative to that run’s faster rival. Negative values favor Vela. This table includes every workload where the previous comparison lacked a repeated lead.

| Workload | First run | Repeat | Led both times |
| --- | ---: | ---: | --- |
| `blake3_16mb` | +46.57% | +47.27% | no |
| `str_join` | -7.46% | -3.91% | yes |
| `nbody` | +4.69% | +1.71% | no |
| `service_dispatch` | +0.29% | +0.10% | no |
| `utf8_validate_16mb` | -17.31% | -21.57% | yes |
| `zstd_decompress` | +17.06% | +20.57% | no |

Vela gained a repeated lead on 2 of the 6 previously unfinished rows. 1 of the previous 35 repeated leads did not carry over.

### Four complete passes

All four passes used the same sources and build options with all six language orders. Each cell compares Vela’s median elapsed time with the faster rival. Negative values favor Vela. The number of leads counts even very small gaps, so a change of rank alone is weak evidence.

Vela led on **36 of 41** workloads in all four passes, compared with 34 previously. The four individual counts were 36, 37, 38, 37. The additional passes leave the original pair and the strict CPU verdicts unchanged.

- New four-pass leads — `bytes_eq`, `str_join`, `utf8_validate_16mb`.
- Previous four-pass leads that did not repeat — `map_str_insert`.
- No lead in any pass — `blake3_16mb`, `nbody`, `zstd_decompress`.

| Workload | Leads | [First](full.json) | [Repeat](full-repeat.json) | [Third](full-3.json) | [Fourth](full-4.json) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `blake3_16mb` | 0/4 | +46.574% | +47.266% | +46.817% | +48.801% |
| `zstd_decompress` | 0/4 | +17.062% | +20.570% | +19.927% | +25.032% |
| `nbody` | 0/4 | +4.686% | +1.707% | +2.203% | +0.847% |
| `service_dispatch` | 1/4 | +0.285% | +0.104% | -0.076% | +0.050% |
| `map_str_insert` | 3/4 | +0.137% | -7.853% | -8.950% | -8.151% |
| `bytes_eq` | 4/4 | -6.773% | -2.902% | -2.603% | -3.253% |
| `str_join` | 4/4 | -7.463% | -3.911% | -4.159% | -4.014% |
| `arena_alloc_20k` | 4/4 | -2.955% | -4.629% | -4.605% | -8.831% |
| `f64_parse_and_fmt` | 4/4 | -3.124% | -7.665% | -8.875% | -8.644% |
| `heapsort` | 4/4 | -12.386% | -9.008% | -10.002% | -7.672% |
| `bytes_find_any` | 4/4 | -9.274% | -9.984% | -9.794% | -9.703% |
| `hashmap` | 4/4 | -20.384% | -8.432% | -12.914% | -8.892% |
| `nested_map_vec_mut` | 4/4 | -11.548% | -13.338% | -10.814% | -11.987% |
| `ast_enum_fold` | 4/4 | -5.549% | -14.819% | -16.640% | -11.722% |
| `vec_sort_u64` | 4/4 | -13.528% | -13.390% | -14.113% | -12.882% |
| `sha256_16mb` | 4/4 | -11.223% | -14.514% | -14.502% | -14.654% |
| `wire_varint_codec` | 4/4 | -4.446% | -15.492% | -16.057% | -16.906% |
| `interner_100k` | 4/4 | -14.447% | -15.804% | -17.291% | -16.337% |
| `alloc_churn_mixed` | 4/4 | -17.219% | -17.572% | -17.004% | -18.093% |
| `map_count_words` | 4/4 | -21.419% | -20.351% | -21.440% | -20.223% |
| `utf8_validate_16mb` | 4/4 | -17.313% | -21.572% | -21.284% | -22.029% |
| `hex_decode` | 4/4 | -24.710% | -24.822% | -25.091% | -25.176% |
| `vec_sum_i64` | 4/4 | -27.468% | -22.666% | -26.257% | -28.684% |
| `hex_encode` | 4/4 | -27.078% | -28.631% | -28.947% | -28.046% |
| `fails_propagate` | 4/4 | -30.202% | -29.657% | -29.895% | -29.245% |
| `closure_hof_chain` | 4/4 | -33.639% | -32.905% | -33.229% | -33.422% |
| `map_insert_u64` | 4/4 | -36.689% | -35.359% | -35.690% | -34.881% |
| `json_parse` | 4/4 | -43.672% | -36.890% | -36.508% | -36.231% |
| `str_to_u64` | 4/4 | -37.174% | -37.223% | -36.777% | -36.550% |
| `u64_to_str` | 4/4 | -38.876% | -40.874% | -41.060% | -41.092% |
| `diff_10k` | 4/4 | -50.408% | -46.504% | -47.287% | -47.667% |
| `bitset_and` | 4/4 | -54.622% | -52.070% | -52.137% | -53.115% |
| `vec_sort_str` | 4/4 | -54.607% | -56.711% | -56.240% | -54.947% |
| `particles` | 4/4 | -58.417% | -57.588% | -57.479% | -57.734% |
| `str_split_lines` | 4/4 | -69.842% | -65.610% | -66.311% | -66.105% |
| `vec_push_pop` | 4/4 | -74.503% | -76.151% | -75.955% | -76.481% |
| `map_u64_lookup` | 4/4 | -81.070% | -81.221% | -81.420% | -81.343% |
| `str_push` | 4/4 | -81.974% | -81.344% | -81.580% | -81.690% |
| `vec_push` | 4/4 | -86.806% | -82.424% | -82.314% | -82.729% |
| `bytes_push` | 4/4 | -87.680% | -90.718% | -90.398% | -90.261% |
| `vec_index_write` | 4/4 | -99.838% | -99.853% | -99.852% | -99.850% |

### Paired Vela builds

Both versions ran against the same input in [40 randomized pairs per app](versions.json) after one warm-up each. Each version went first in 20 pairs. The [runner](../../versions.py) verified every answer and checked the SQLite rows after every import. These verdicts compare the candidate with the baseline using the 3% margin and a two-sided sign test at 0.05 divided by ten. This is separate from the repeated comparison with Blood and Rust.

| App | Baseline CPU ms | Current CPU ms | Change | Current faster | Same binary | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 2.035 | 2.092 | +2.80% | 16/40 | no | inconclusive |
| ledger | 2.683 | 2.684 | +0.04% | 18/40 | no | inconclusive |
| manifest | 1.720 | 1.726 | +0.38% | 19/40 | no | inconclusive |
| balance | 8.380 | 8.235 | -1.74% | 24/40 | no | inconclusive |
| tokens | 1.518 | 1.558 | +2.64% | 20/40 | no | inconclusive |
| expenses | 9.630 | 9.585 | -0.46% | 24/40 | no | inconclusive |
| http | 5.021 | 5.097 | +1.51% | 19/40 | no | inconclusive |
| http-patch | 5.420 | 5.574 | +2.83% | 18/40 | no | inconclusive |
| tcp | 1.841 | 1.780 | -3.31% | 25/40 | no | inconclusive |
| fanout | 2.841 | 2.930 | +3.13% | 17/40 | no | inconclusive |

**Expense report rendering.** The extra comparison used the same 2,503 imported receipts for both builds. Every report matched the baseline HTML byte for byte and the database still matched the input at the end. Median process CPU changed from 2.925 to 2.941 ms (+0.55%). The new build was faster in 22 of 40 pairs. This supplemental measurement has no effect on the verdict for importing receipts.

### Paired Vela workloads

Each full-suite executable in the [paired comparison](../../port_versions.py) was built from its corresponding Vela sources and driver. Both assembly hashes matched the respective full-suite reports. Both builds use the runtime byte comparison and the same third-party libraries. Object hashes are recorded for each build. For each workload, 30 pairs ran in shuffled order with each build first 15 times. Each process checked the published answer and reported the elapsed-time median of five calls. These [diagnostic samples](paired-ports.json) have no strict CPU verdict.

| Workload | Baseline ms | Current ms | Change | Current faster |
| --- | ---: | ---: | ---: | ---: |
| `utf8_validate_16mb` | 0.876 | 0.692 | -20.98% | 30/30 |
| `service_dispatch` | 6.188 | 6.218 | +0.49% | 12/30 |
| `nbody` | 43.339 | 41.397 | -4.48% | 30/30 |
| `blake3_16mb` | 7.314 | 7.308 | -0.09% | 16/30 |
| `zstd_decompress` | 3.175 | 3.219 | +1.40% | 14/30 |
| `str_join` | 12.464 | 12.398 | -0.53% | 16/30 |
| `bytes_eq` | 0.145 | 0.146 | +0.42% | 13/30 |
| `wire_varint_codec` | 6.970 | 6.987 | +0.25% | 14/30 |

### Longer application comparisons

The [Expenses and TCP observations](bulk-pairs.json) and [Manifest and fanout recheck](stability.json) use the same executables as the 40-pair comparison, with 160 new launches of each build for each app. Every result was checked. The CPU and elapsed differences compare medians of the new samples alone. These diagnostics leave the standard app verdicts unchanged.

| Application | Previous CPU ms | Current CPU ms | CPU change | Current faster on CPU | Wall change |
| --- | ---: | ---: | ---: | ---: | ---: |
| expenses | 9.971 | 9.932 | -0.39% | 79/160 | -0.91% |
| tcp | 2.240 | 2.249 | +0.42% | 77/160 | +1.38% |
| manifest | 1.966 | 1.899 | -3.46% | 81/160 | -1.98% |
| fanout | 3.143 | 3.106 | -1.19% | 81/160 | -9.52% |

## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

| Workload | Rival | First run | Repeat |
| --- | --- | --- | --- |
| `balance` | Blood | -1.64% · 20/30 · margin + pairs | -5.48% · 29/30 · win |
| `balance` | Rust | -4.30% · 23/30 · pairs | -4.64% · 29/30 · win |
| `tokens` | Blood | -0.61% · 18/30 · margin + pairs | -11.09% · 23/30 · pairs |
| `tokens` | Rust | -6.28% · 21/30 · pairs | -18.40% · 28/30 · win |
| `http` | Blood | -2.51% · 18/29 · margin + pairs | -6.04% · 25/30 · win |
| `http` | Rust | -6.12% · 22/30 · pairs | -6.04% · 27/30 · win |

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 2.838 | 2.854 | +0.6% | 72.124 | 67.813 | 35,272 | 35,304 |
| ledger | 3.506 | 3.609 | +2.9% | 97.152 | 72.762 | 35,352 | 35,384 |
| manifest | 2.391 | 2.405 | +0.6% | 105.741 | 73.164 | 52,648 | 52,680 |
| balance | 9.085 | 9.194 | +1.2% | 68.459 | 67.847 | 36,504 | 36,536 |
| tokens | 1.952 | 2.404 | +23.1% | 70.221 | 73.933 | 53,144 | 53,176 |
| expenses | 10.765 | 10.086 | -6.3% | 104.999 | 107.980 | 89,848 | 89,880 |
| http | 6.091 | 6.354 | +4.3% | 64.049 | 67.037 | 35,720 | 35,768 |
| http-patch | 6.681 | 5.929 | -11.3% | 68.936 | 79.524 | 73,336 | 73,368 |
| tcp | 2.261 | 2.157 | -4.6% | 86.754 | 57.498 | 53,032 | 53,064 |
| fanout | 4.128 | 4.675 | +13.2% | 64.799 | 62.084 | 70,664 | 70,840 |

The standard Tokens benchmark validates the same 1,009-row models export in all five languages. The separate offline discovery test below uses an isolated synthetic home. The HTTP transport is shared by several clients.

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `alloc_churn_mixed` | 18.008 | 15.083 | -16.2% | yes |
| `nbody` | 43.016 | 42.054 | -2.2% | no |
| `str_join` | 13.255 | 12.562 | -5.2% | yes |
| `bytes_find_any` | 9.519 | 8.834 | -7.2% | yes |
| `map_insert_u64` | 11.431 | 10.996 | -3.8% | yes |
| `blake3_16mb` | 7.704 | 7.290 | -5.4% | no |
| `hashmap` | 3.703 | 3.304 | -10.8% | yes |
| `service_dispatch` | 6.444 | 6.152 | -4.5% | no |
| `ast_enum_fold` | 2.983 | 2.704 | -9.4% | yes |
| `nested_map_vec_mut` | 4.569 | 4.341 | -5.0% | yes |
| `utf8_validate_16mb` | 0.955 | 0.733 | -23.3% | yes |
| `particles` | 22.850 | 22.669 | -0.8% | yes |
| `map_str_insert` | 2.528 | 2.410 | -4.6% | no |
| `json_parse` | 1.304 | 1.229 | -5.8% | yes |
| `fails_propagate` | 1.459 | 1.393 | -4.5% | yes |
| `diff_10k` | 1.137 | 1.078 | -5.2% | yes |
| `vec_sort_u64` | 0.683 | 0.628 | -8.1% | yes |
| `f64_parse_and_fmt` | 3.186 | 3.144 | -1.3% | yes |
| `map_count_words` | 6.026 | 5.999 | -0.4% | yes |
| `closure_hof_chain` | 0.534 | 0.508 | -4.8% | yes |
| `vec_push` | 0.282 | 0.266 | -5.8% | yes |
| `vec_sort_str` | 0.925 | 0.916 | -0.9% | yes |
| `bytes_push` | 0.140 | 0.132 | -6.0% | yes |
| `hex_encode` | 0.105 | 0.097 | -7.5% | yes |
| `arena_alloc_20k` | 0.328 | 0.321 | -2.0% | yes |
| `hex_decode` | 0.223 | 0.217 | -2.8% | yes |
| `vec_push_pop` | 0.775 | 0.769 | -0.7% | yes |
| `map_u64_lookup` | 0.070 | 0.067 | -3.5% | yes |
| `str_push` | 0.076 | 0.074 | -2.9% | yes |
| `bitset_and` | 0.023 | 0.022 | -3.4% | yes |
| `vec_index_write` | 0.0016 | 0.00154 | -3.9% | yes |
| `str_to_u64` | 0.630 | 0.631 | +0.0% | yes |
| `str_split_lines` | 0.284 | 0.285 | +0.2% | yes |
| `vec_sum_i64` | 0.292 | 0.293 | +0.6% | yes |
| `interner_100k` | 0.689 | 0.694 | +0.7% | yes |
| `bytes_eq` | 0.148 | 0.159 | +7.1% | yes |
| `u64_to_str` | 12.083 | 12.331 | +2.1% | yes |
| `sha256_16mb` | 5.686 | 6.057 | +6.5% | yes |
| `zstd_decompress` | 3.206 | 3.901 | +21.7% | no |
| `wire_varint_codec` | 7.537 | 8.397 | +11.4% | yes |
| `heapsort` | 59.597 | 60.899 | +2.2% | yes |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects five checked counters and one price offset per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 3.160 | 4.666 | 7.205 | 5.136 | 59.611 | win | win | win | win |
| ledger | 3.861 | 4.371 | 4.322 | 4.183 | 84.236 | win | win | win | win |
| manifest | 2.624 | 3.244 | 3.341 | 10.853 | 52.627 | win | win | win | win |
| balance | 10.079 | 10.246 | 10.531 | 10.095 | 55.688 | inconclusive | inconclusive | inconclusive | win |
| tokens | 3.164 | 3.183 | 3.376 | 4.831 | 63.949 | inconclusive | inconclusive | win | win |
| expenses | 10.877 | 11.417 | 11.372 | 13.218 | 59.007 | win | win | win | win |
| http | 7.114 | 7.297 | 7.577 | 7.551 | 51.081 | inconclusive | inconclusive | win | win |
| http-patch | 5.976 | 6.444 | 6.393 | 6.396 | 45.436 | win | win | win | win |
| tcp | 2.266 | 2.816 | 2.656 | 2.481 | 47.133 | win | win | win | win |
| fanout | 4.785 | 7.061 | 5.771 | 4.195 | 51.964 | win | win | inconclusive | win |

Vela vs Blood and Rust · 14 won · 0 lost · 6 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.548 | 3.939 | 6.255 | 4.155 | 53.460 | win | win | win | win |
| ledger | 3.358 | 3.921 | 3.962 | 3.771 | 76.603 | win | win | win | win |
| manifest | 2.187 | 2.676 | 2.818 | 10.129 | 48.045 | win | win | win | win |
| balance | 8.309 | 8.790 | 8.713 | 8.545 | 48.490 | win | win | inconclusive | win |
| tokens | 1.643 | 1.848 | 2.014 | 3.326 | 44.495 | inconclusive | win | win | win |
| expenses | 9.296 | 9.726 | 9.964 | 11.525 | 50.708 | win | win | win | win |
| http | 5.595 | 5.954 | 5.954 | 5.949 | 47.023 | win | win | win | win |
| http-patch | 5.883 | 6.249 | 6.368 | 6.165 | 46.081 | win | win | win | win |
| tcp | 2.048 | 2.487 | 2.384 | 2.179 | 44.535 | win | win | win | win |
| fanout | 4.564 | 6.729 | 5.622 | 4.168 | 49.761 | win | win | inconclusive | win |

Vela vs Blood and Rust · 19 won · 0 lost · 1 inconclusive

Vela won 14 of 20 comparisons twice. The remaining 6 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `manifest`, `expenses`, `http-patch`, `tcp`, `fanout`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `expenses`, `http-patch`, `tcp`, `fanout`.

Vela had lower median CPU time than both rivals on 10 of 10 apps in both runs. The strict comparison also requires a sufficient margin and consistent paired results.

### Concurrent downloads · CPU and elapsed milliseconds

| Run | Vela CPU | Vela elapsed | Blood CPU | Blood elapsed | Rust CPU | Rust elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline run 1 | 4.176 | 11.472 | 5.476 | 7.976 | 5.284 | 10.277 |
| Baseline run 2 | 4.080 | 11.518 | 5.463 | 7.873 | 5.284 | 8.933 |
| Current run 1 | 4.785 | 13.098 | 7.061 | 13.922 | 5.771 | 13.317 |
| Current run 2 | 4.564 | 12.562 | 6.729 | 13.576 | 5.622 | 13.688 |

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 94.788 | 113.658 | 111.373 | win | win | 176.412 | 196.732 | 194.566 |
| [pool · 4 / 4](pool.json) | 134.098 | 149.010 | 151.777 | win | win | 93.142 | 97.470 | 96.415 |
| [web-repeat · 1 / 1](web-repeat.json) | 68.509 | 80.516 | 80.919 | win | win | 130.614 | 142.930 | 144.598 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 85.248 | 96.336 | 99.881 | win | win | 90.136 | 91.030 | 90.675 |

Vela won all 4 comparisons in both runs.

### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 2.470 | 3.998 | 392.671 | 164808 |
| web · 1 | Blood | 2.437 | 3.982 | 681.367 | 456152 |
| web · 1 | Rust | 3.231 | 4.840 | 445.605 | 1517368 |
| pool · 4 | Vela | 10.289 | 16.230 | 371.858 | 164808 |
| pool · 4 | Blood | 10.722 | 16.781 | 660.552 | 456152 |
| pool · 4 | Rust | 12.246 | 18.668 | 461.161 | 1517368 |
| web-repeat · 1 | Vela | 1.829 | 3.033 | 322.500 | 164808 |
| web-repeat · 1 | Blood | 1.827 | 2.941 | 586.111 | 456152 |
| web-repeat · 1 | Rust | 2.225 | 3.361 | 388.288 | 1517368 |
| pool-repeat · 4 | Vela | 6.162 | 9.945 | 330.401 | 164808 |
| pool-repeat · 4 | Blood | 6.477 | 10.305 | 595.924 | 456152 |
| pool-repeat · 4 | Rust | 7.892 | 11.675 | 381.309 | 1517368 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

### Paired Vela notebook servers

The [server runner](../../web_versions.py) alternated the baseline and current worker builds in 40 balanced pairs per configuration. Each worker warmed up on four requests. Each measured batch served 64 new connections. The [raw observations](web-versions.json) include per-process CPU readings and assembly digests. These are diagnostic comparisons. The repeated three-language results and all losses stay in the table above.

| Workers | Baseline CPU µs/request | Current CPU µs/request | CPU change | Current faster on CPU | Baseline wall µs/request | Current wall µs/request | Wall change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 77.128 | 72.485 | -6.02% | 38/40 | 141.065 | 133.735 | -5.20% |
| 4 | 111.082 | 103.454 | -6.87% | 30/40 | 67.296 | 63.683 | -5.37% |

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **36 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 37, equal on 0 and higher on 4.
- Against Rust the Vela median was lower on 38, equal on 0 and higher on 3.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **37 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 38, equal on 0 and higher on 3.
- Against Rust the Vela median was lower on 39, equal on 0 and higher on 2.

Vela had the lowest median in both runs on `vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

The table ranks up to five workloads by extra time per call relative to the faster rival in the repeat. Input sizes differ, so the list prioritizes time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `blake3_16mb` | 7.140 | Blood | 4.848 | 2.292 |
| `nbody` | 40.455 | Rust | 39.776 | 0.679 |
| `zstd_decompress` | 2.958 | Blood | 2.454 | 0.505 |
| `service_dispatch` | 6.050 | Blood | 6.044 | 0.00629 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.301 | 0.468 | 0.414 | 0.286 | 0.384 | 0.370 |
| `bytes_eq` | 0.176 | 0.202 | 0.189 | 0.142 | 0.147 | 0.148 |
| `str_split_lines` | 0.284 | 0.943 | 0.963 | 0.285 | 0.837 | 0.828 |
| `u64_to_str` | 13.146 | 21.507 | 29.155 | 11.516 | 19.477 | 26.218 |
| `str_to_u64` | 0.652 | 1.039 | 2.372 | 0.609 | 0.970 | 2.290 |
| `hex_encode` | 0.099 | 0.135 | 0.166 | 0.096 | 0.134 | 0.139 |
| `hex_decode` | 0.218 | 0.290 | 0.920 | 0.215 | 0.287 | 0.899 |
| `json_parse` | 1.271 | 2.256 | 8.181 | 1.187 | 1.880 | 6.663 |
| `blake3_16mb` | 7.441 | 5.077 | 7.471 | 7.140 | 4.848 | 7.166 |
| `arena_alloc_20k` | 0.326 | 0.336 | 0.362 | 0.316 | 0.332 | 0.349 |
| `interner_100k` | 0.708 | 0.828 | 2.741 | 0.679 | 0.806 | 2.569 |
| `bitset_and` | 0.022 | 0.055 | 0.048 | 0.022 | 0.054 | 0.047 |
| `map_u64_lookup` | 0.068 | 0.357 | 0.481 | 0.067 | 0.356 | 0.441 |
| `map_str_insert` | 2.593 | 2.589 | 4.501 | 2.228 | 2.418 | 4.041 |
| `diff_10k` | 1.126 | 2.486 | 2.271 | 1.030 | 2.230 | 1.925 |
| `str_push` | 0.076 | 0.631 | 0.419 | 0.073 | 0.633 | 0.390 |
| `map_count_words` | 6.362 | 8.095 | 9.187 | 5.636 | 7.076 | 8.170 |
| `vec_sort_str` | 0.937 | 2.191 | 2.065 | 0.895 | 2.115 | 2.067 |
| `str_join` | 12.880 | 13.919 | 17.098 | 12.244 | 12.743 | 15.967 |
| `vec_sort_u64` | 0.642 | 0.743 | 2.082 | 0.613 | 0.708 | 1.962 |
| `bytes_push` | 0.138 | 1.122 | 1.383 | 0.125 | 1.533 | 1.348 |
| `map_insert_u64` | 11.713 | 18.501 | 51.435 | 10.279 | 15.902 | 47.167 |
| `vec_index_write` | 0.00162 | 1.119 | 1.004 | 0.00146 | 1.109 | 0.992 |
| `vec_push_pop` | 0.920 | 3.606 | 5.519 | 0.619 | 2.595 | 4.312 |
| `vec_push` | 0.272 | 2.065 | 3.864 | 0.259 | 1.476 | 3.278 |
| `heapsort` | 71.487 | 81.593 | 82.161 | 50.311 | 56.456 | 55.292 |
| `nbody` | 43.653 | 75.291 | 41.699 | 40.455 | 69.898 | 39.776 |
| `particles` | 23.146 | 102.217 | 55.663 | 22.191 | 97.490 | 52.322 |
| `hashmap` | 3.587 | 4.622 | 4.505 | 3.021 | 3.299 | 3.386 |
| `ast_enum_fold` | 2.887 | 3.094 | 3.057 | 2.520 | 2.986 | 2.959 |
| `closure_hof_chain` | 0.504 | 0.759 | 0.765 | 0.512 | 0.765 | 0.763 |
| `fails_propagate` | 1.391 | 1.993 | 2.237 | 1.395 | 1.984 | 2.223 |
| `service_dispatch` | 6.253 | 6.236 | 6.251 | 6.050 | 6.044 | 6.054 |
| `alloc_churn_mixed` | 15.263 | 18.437 | 22.128 | 14.904 | 18.081 | 21.581 |
| `nested_map_vec_mut` | 4.557 | 5.342 | 5.152 | 4.125 | 4.760 | 4.762 |
| `bytes_find_any` | 9.008 | 34.084 | 9.929 | 8.660 | 32.871 | 9.620 |
| `utf8_validate_16mb` | 0.785 | 0.949 | 1.353 | 0.680 | 0.867 | 1.216 |
| `f64_parse_and_fmt` | 3.390 | 3.499 | 4.690 | 2.897 | 3.138 | 3.875 |
| `wire_varint_codec` | 9.876 | 10.336 | 12.658 | 6.918 | 8.187 | 9.287 |
| `zstd_decompress` | 4.844 | 4.138 | 4.582 | 2.958 | 2.454 | 2.949 |
| `sha256_16mb` | 6.702 | 7.935 | 7.550 | 5.413 | 6.361 | 6.332 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The hash table stores one-based indices in a zero-initialized array. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters cover floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.292 | 0.392 | 0.389 | 0.388 | 10.179 | win | win |
| u64_to_str | 11.443 | 19.532 | 108.045 | 74.307 | 209.234 | win | win |
| vec_index_write | 0.00141 | 1.003 | 1.003 | 1.013 | 7.022 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.297 | 0.393 | 0.390 | 0.404 | 10.072 | win | win |
| u64_to_str | 11.463 | 19.625 | 107.363 | 74.473 | 209.897 | win | win |
| vec_index_write | 0.0014 | 1.004 | 1.018 | 1.013 | 7.052 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.153 | 2.049 | 2.052 | 2.009 | 16.245 | win | win |
| lcg | 0.064 | 4.071 | 4.103 | 4.023 | 8.668 | win | win |
| remainder | 3.334 | 4.101 | 4.118 | 4.019 | 4.074 | win | win |
| hailstone | 1.623 | 2.057 | 2.048 | 2.018 | 6.587 | win | win |
| strings | 0.665 | 1.143 | 3.149 | 2.252 | 1.597 | win | win |
| structs | 3.071 | 3.810 | 3.861 | 3.752 | 28.700 | win | win |
| heap | 0.766 | 2.085 | 2.091 | 2.056 | 29.873 | win | win |
| modules | 0.022 | 0.771 | 0.770 | 0.749 | 16.360 | win | win |
| signed | 1.167 | 1.584 | 1.314 | 1.560 | 9.027 | win | win |
| smooth | 1.602 | 2.046 | 2.023 | 1.507 | 7.366 | win | win |
| window | 1.185 | 2.112 | 2.101 | 2.066 | 14.511 | win | win |
| counts | 0.647 | 1.190 | 1.975 | 2.320 | 2.159 | win | win |
| packets | 0.309 | 1.163 | 1.161 | 1.136 | 18.477 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.150 | 2.007 | 2.006 | win | win |
| lcg | 0.063 | 4.022 | 4.010 | win | win |
| remainder | 3.276 | 4.020 | 4.014 | win | win |
| hailstone | 1.591 | 2.017 | 2.017 | win | win |
| strings | 0.653 | 1.133 | 2.983 | win | win |
| structs | 3.009 | 3.756 | 3.765 | win | win |
| heap | 0.742 | 2.039 | 2.056 | win | win |
| modules | 0.022 | 0.760 | 0.749 | win | win |
| signed | 1.142 | 1.551 | 1.287 | win | win |
| smooth | 1.557 | 1.990 | 1.991 | win | win |
| window | 1.167 | 2.058 | 2.057 | win | win |
| counts | 0.630 | 1.161 | 1.906 | win | win |
| packets | 0.312 | 1.132 | 1.134 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Vela won all 26 comparisons in both runs.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 6.864 | 8.465 | 2.48 |
| cold | tokscale | 40.112 | 141.384 | 19.16 |
| warm | vela | 6.332 | 7.824 | 2.48 |
| warm | tokscale | 37.986 | 16.890 | 17.70 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.

## 30,000-row token exports

This supplemental run keeps the CPU correction for all six CLI apps. The same synthetic model export and independent price oracle were used in every language. CPU medians are in milliseconds. The Vela binary hashes matched the corresponding builds in the ten-app comparison. The larger fixture does not affect the ten-app score.

[large-tokens.json](large-tokens.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| tokens-large | 4.516 | 6.487 | 8.021 | 42.920 | 70.939 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 0 inconclusive

[large-tokens-repeat.json](large-tokens-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| tokens-large | 4.442 | 6.452 | 8.007 | 43.280 | 69.761 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 0 inconclusive

In [40 paired launches](large-versions.json), median CPU time went from 4.651 to 4.636 ms (-0.33%). The new Vela build used less CPU in 21 pairs.

## Controlled layouts and new stream sizes

The [extra runner](../../bulk.py) uses the same five programs over four inputs outside the standard ten-app comparison. The first two cases import the same shuffled 4,507 receipts and 100 updates into empty, initialized databases with a common page size. The other cases transfer a fresh random stream of 128 KiB plus 17 bytes or 12 MiB plus 73 bytes. The socket implementations remain different. CPU times include launching the program and are in milliseconds. Each case uses 30 balanced rounds and a two-sided sign test with a 0.05/16 threshold.

[bulk.json](bulk.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| expenses-4096 | 17.361 | 17.593 | 17.846 | 20.599 | 60.121 | inconclusive | inconclusive | win | win |
| expenses-16384 | 17.738 | 17.897 | 18.273 | 21.401 | 62.870 | inconclusive | inconclusive | win | win |
| tcp-131089 | 1.781 | 2.044 | 1.892 | 1.769 | 45.023 | inconclusive | inconclusive | inconclusive | win |
| tcp-12582985 | 2.899 | 3.937 | 3.764 | 3.640 | 50.051 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 6 inconclusive

[bulk-repeat.json](bulk-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| expenses-4096 | 18.022 | 18.252 | 18.486 | 21.448 | 62.660 | inconclusive | inconclusive | win | win |
| expenses-16384 | 16.767 | 16.998 | 17.145 | 20.027 | 59.153 | inconclusive | inconclusive | win | win |
| tcp-131089 | 1.758 | 1.888 | 1.821 | 1.498 | 43.965 | inconclusive | inconclusive | inconclusive | win |
| tcp-12582985 | 2.727 | 3.676 | 3.472 | 3.390 | 48.455 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 6 inconclusive

### Wall time on the additional inputs · milliseconds

| Run | Workload | Vela | Blood | Rust | C | PHP |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | expenses-4096 | 19.995 | 20.163 | 20.528 | 23.320 | 64.526 |
| 1 | expenses-16384 | 20.650 | 20.833 | 21.189 | 24.510 | 67.519 |
| 1 | tcp-131089 | 3.534 | 3.892 | 3.734 | 3.514 | 49.277 |
| 1 | tcp-12582985 | 6.810 | 7.261 | 7.614 | 7.041 | 54.745 |
| 2 | expenses-4096 | 20.908 | 21.036 | 21.305 | 24.411 | 66.986 |
| 2 | expenses-16384 | 19.390 | 19.550 | 19.754 | 22.677 | 63.352 |
| 2 | tcp-131089 | 3.480 | 3.505 | 3.516 | 3.193 | 48.608 |
| 2 | tcp-12582985 | 6.531 | 6.809 | 7.201 | 6.627 | 52.683 |
