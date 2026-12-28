# Vela 0.6 bulk import, TCP and floating-point update

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**Vela led both rivals on 34 of 41 workloads in all four passes**, down from 36 in the previous build. All three languages matched every published checksum. These [four-pass results](#four-complete-passes) compare elapsed time, including small differences.

**The strict kernel gate passed.** Vela won 26 of 26 kernel comparisons, 17 of 20 application comparisons and 2 of 4 notebook server comparisons in both CPU runs. Only the single-worker server repeated its wins.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 17 | 0 | 3 |
| Apps including HTTP and TCP | 2 | 20 | 0 | 0 |
| Notebook server | 1 | 3 | 0 | 1 |
| Notebook server | 2 | 3 | 0 | 1 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 26 | 0 | 0 |
| Vela kernels | 2 | 26 | 0 | 0 |

- Four workers, pool · 97.11 µs CPU per request. Blood 98.61 µs (inconclusive), Rust 104.73 µs (win).
- Four workers, pool-repeat · 122.41 µs CPU per request. Blood 130.66 µs (win), Rust 131.99 µs (inconclusive).

The [paired server comparison](#paired-vela-notebook-servers) isolates the change between Vela builds. The application verdicts measure process CPU. Wall times can move differently, especially for concurrent downloads.

Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md). Run `python3 bench/audit.py bench/results/v0.6-bulk` from the repository root to replay the paired comparisons and full workload medians.

## Reusable process workers

The [Vela-only jobs comparison](../../jobs/README.md) runs 128 short text transformations with a limit of four workers. Across 25 randomized pairs, fresh processes took **72.175 ms** and the reusable pool took **7.432 ms** in median elapsed time. The pool was faster in 24 pairs. This measures small jobs in fresh launches. It does not compare the pool with Blood or Rust. [All pairs](jobs.json).

## What changed in 0.6.0-dev

The baseline is the [previous 0.6 build](../v0.6-workers/README.md) at `f4ccd5a`. Both versions identify as 0.6.0-dev. The [direct comparison with Blood](blood.md) shows where elapsed times differ from CPU. The normal fixtures, rival programs and thresholds are unchanged.

- **Expenses.** A first import of at least 64 KiB requests 16 KiB pages before creating the SQLite tables. Existing databases retain their original page size. The standard 2,503-row database uses 224 KiB on this host, up from 176 KiB. Journaling, durability and rollback semantics are unchanged. The controlled measurements below give all five programs identical database layouts.
- **Single TCP download.** Vela requests a larger receive queue and a 512 KiB readiness threshold on macOS, with a one-millisecond limit before falling back to ordinary polling. Reads still use buffers of 64 KiB. All clients read to EOF and verify the full byte count and sum. The optional hint may cost more kernel memory. Linux and reactor waits use at most a 64 KiB socket threshold.
- **Floating point.** The ARM64 backend can pair independent binary64 square roots and divisions sharing a numerator. Operand order in each lane remains unchanged. If a lane has a zero divisor, the checked scalar fallback reproduces the original writes and error. The compiler declines the optimization when it cannot prove the operations independent.
- **Experiments.** Alternate UTF-8 validation schedules, dispatch loop counters and build options for the existing libraries did not show a reliable benefit. The full runs retain the existing implementations and report their losses.

All timings used macOS. ARM64 Linux was tested separately for correctness. The revised compiler also passed scanner bootstrap checks.

### Wire codec follow-up

The same 250,000 records were allocated, encoded and decoded in each invocation. The [wire test](../../upstream/full/test_wire.py) checks payload bytes independently of the official checksum.

| Run | Vela ms | Blood ms | Rust ms | Vela vs faster rival |
| --- | ---: | ---: | ---: | ---: |
| Baseline run 1 | 6.916 | 8.226 | 9.355 | -15.9% |
| Baseline run 2 | 6.962 | 8.189 | 9.306 | -15.0% |
| Current run 1 | 7.960 | 9.507 | 10.940 | -16.3% |
| Current run 2 | 7.115 | 8.498 | 9.777 | -16.3% |

The decimal formatter was **fmt 12.2.1**. Both runs used the same compiler and adapter sources.

- Lower than Blood in both elapsed-time runs on 36 of 41 workloads.
- Lower than Rust in both elapsed-time runs on 37 of 41 workloads.
- Still missing a repeated lead over both rivals on `blake3_16mb`, `str_join`, `nbody`, `service_dispatch`, `utf8_validate_16mb`, `zstd_decompress`.

### Close elapsed-time results

These rows were within 3% of the faster rival in at least one run. A negative percentage favors Vela. The official workload table uses elapsed time, so small leads contribute to the count of lowest medians but do not establish strict CPU wins.

| Workload | First run | Repeat |
| --- | ---: | ---: |
| `map_str_insert` | -2.643% | -5.925% |
| `str_join` | -2.065% | +2.083% |
| `ast_enum_fold` | -2.137% | -7.161% |
| `service_dispatch` | +2.141% | -0.077% |
| `utf8_validate_16mb` | -3.164% | +0.160% |

## What changed since the previous 0.6 build

The [previous results](../v0.6-workers/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 37 workloads previously and 35 here. Repeated application wins changed from 16 to 17 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — none.
- Previous leads that did not repeat — `str_join`, `utf8_validate_16mb`.
- Gained repeated application wins — `expenses` vs Rust, `tcp` vs Blood, `tcp` vs Rust.
- Lost repeated application wins — `http` vs Rust, `tokens` vs Blood.

### Previously unfinished workloads in the first two passes

A lead requires lower elapsed-time medians than both rivals in both sessions of the current comparison. Each difference below is relative to that run’s faster rival. Negative values favor Vela. This table includes every workload where the previous comparison lacked a repeated lead.

| Workload | First run | Repeat | Led both times |
| --- | ---: | ---: | --- |
| `blake3_16mb` | +47.95% | +47.72% | no |
| `nbody` | +6.26% | +7.13% | no |
| `service_dispatch` | +2.14% | -0.08% | no |
| `zstd_decompress` | +25.27% | +21.56% | no |

Vela gained a repeated lead on 0 of the 4 previously unfinished rows. 2 of the previous 37 repeated leads did not carry over.

### Four complete passes

All four passes used identical builds with all six language orders. Each cell compares Vela’s median elapsed time with the faster rival. Negative values favor Vela. The number of leads counts even very small gaps, so a change of rank alone is weak evidence.

Vela led on **34 of 41** workloads in all four passes, compared with 36 previously. The four individual counts were 37, 36, 38, 37. The additional passes leave the original pair and the strict CPU verdicts unchanged.

- New four-pass leads — none.
- Previous four-pass leads that did not repeat — `bytes_eq`, `str_join`.
- No lead in any pass — `blake3_16mb`, `zstd_decompress`.

| Workload | Leads | [First](full.json) | [Repeat](full-repeat.json) | [Third](full-3.json) | [Fourth](full-4.json) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `blake3_16mb` | 0/4 | +47.954% | +47.716% | +47.734% | +45.165% |
| `zstd_decompress` | 0/4 | +25.271% | +21.559% | +23.643% | +20.206% |
| `nbody` | 1/4 | +6.257% | +7.129% | -5.481% | +7.015% |
| `utf8_validate_16mb` | 2/4 | -3.164% | +0.160% | -0.987% | +0.109% |
| `service_dispatch` | 3/4 | +2.141% | -0.077% | -1.399% | -0.276% |
| `bytes_eq` | 3/4 | -3.919% | -4.295% | +3.013% | -1.892% |
| `str_join` | 3/4 | -2.065% | +2.083% | -4.220% | -7.039% |
| `map_str_insert` | 4/4 | -2.643% | -5.925% | -3.029% | -8.590% |
| `ast_enum_fold` | 4/4 | -2.137% | -7.161% | -6.346% | -5.372% |
| `arena_alloc_20k` | 4/4 | -7.469% | -3.463% | -6.025% | -6.600% |
| `f64_parse_and_fmt` | 4/4 | -9.059% | -8.336% | -8.108% | -8.588% |
| `bytes_find_any` | 4/4 | -7.183% | -10.205% | -10.573% | -9.503% |
| `heapsort` | 4/4 | -15.133% | -13.179% | -9.883% | -7.772% |
| `hashmap` | 4/4 | -15.401% | -13.240% | -11.827% | -7.963% |
| `nested_map_vec_mut` | 4/4 | -11.265% | -12.983% | -13.020% | -13.835% |
| `vec_sort_u64` | 4/4 | -16.571% | -13.793% | -10.374% | -14.260% |
| `sha256_16mb` | 4/4 | -15.469% | -14.866% | -14.418% | -14.171% |
| `wire_varint_codec` | 4/4 | -16.276% | -16.281% | -16.446% | -19.667% |
| `interner_100k` | 4/4 | -19.839% | -21.971% | -13.262% | -14.583% |
| `alloc_churn_mixed` | 4/4 | -17.487% | -11.234% | -20.005% | -18.834% |
| `map_count_words` | 4/4 | -18.668% | -20.213% | -21.059% | -23.009% |
| `hex_decode` | 4/4 | -23.756% | -26.072% | -24.811% | -24.204% |
| `vec_sum_i64` | 4/4 | -26.163% | -21.083% | -25.787% | -25.661% |
| `hex_encode` | 4/4 | -20.791% | -30.064% | -28.668% | -28.014% |
| `fails_propagate` | 4/4 | -35.328% | -29.978% | -27.991% | -29.614% |
| `closure_hof_chain` | 4/4 | -32.959% | -33.255% | -32.536% | -31.821% |
| `map_insert_u64` | 4/4 | -36.696% | -40.126% | -37.087% | -35.874% |
| `str_to_u64` | 4/4 | -39.034% | -36.690% | -35.640% | -38.079% |
| `u64_to_str` | 4/4 | -41.301% | -40.642% | -39.816% | -39.221% |
| `json_parse` | 4/4 | -43.838% | -41.255% | -41.545% | -36.062% |
| `diff_10k` | 4/4 | -47.872% | -45.113% | -47.028% | -54.141% |
| `bitset_and` | 4/4 | -53.962% | -53.893% | -56.224% | -57.289% |
| `vec_sort_str` | 4/4 | -57.074% | -54.366% | -56.344% | -54.867% |
| `particles` | 4/4 | -60.453% | -58.640% | -57.984% | -57.721% |
| `str_split_lines` | 4/4 | -67.227% | -68.151% | -62.875% | -69.604% |
| `vec_push_pop` | 4/4 | -73.492% | -73.659% | -75.447% | -76.791% |
| `str_push` | 4/4 | -81.230% | -81.029% | -80.935% | -80.919% |
| `map_u64_lookup` | 4/4 | -81.776% | -81.025% | -83.150% | -82.379% |
| `vec_push` | 4/4 | -84.095% | -82.483% | -82.034% | -83.524% |
| `bytes_push` | 4/4 | -90.658% | -91.275% | -90.327% | -90.573% |
| `vec_index_write` | 4/4 | -99.846% | -99.847% | -99.855% | -99.851% |

### Paired Vela builds

Both versions ran against the same input in [40 randomized pairs per app](versions.json) after one warm-up each. Each version went first in 20 pairs. The [runner](../../versions.py) verified every answer and checked the SQLite rows after every import. These verdicts compare the candidate with the baseline using the 3% margin and a two-sided sign test at 0.05 divided by ten. This is separate from the repeated comparison with Blood and Rust.

| App | Baseline CPU ms | Current CPU ms | Change | Current faster | Same binary | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 2.615 | 2.595 | -0.80% | 21/40 | yes | inconclusive |
| ledger | 3.271 | 3.281 | +0.34% | 20/40 | yes | inconclusive |
| manifest | 2.708 | 2.729 | +0.78% | 17/40 | yes | inconclusive |
| balance | 12.724 | 12.662 | -0.49% | 20/40 | yes | inconclusive |
| tokens | 1.837 | 1.790 | -2.56% | 23/40 | yes | inconclusive |
| expenses | 10.636 | 10.289 | -3.26% | 38/40 | no | win |
| http | 5.736 | 5.883 | +2.58% | 17/40 | yes | inconclusive |
| http-patch | 6.343 | 6.268 | -1.19% | 26/40 | yes | inconclusive |
| tcp | 2.628 | 2.449 | -6.83% | 30/40 | no | win |
| fanout | 3.679 | 3.849 | +4.62% | 15/40 | no | inconclusive |

**Expense report rendering.** The extra comparison used the same 2,503 imported receipts for both builds. Every report matched the baseline HTML byte for byte and the database still matched the input at the end. Median process CPU changed from 3.793 to 3.741 ms (-1.37%). The new build was faster in 19 of 40 pairs. This supplemental measurement has no effect on the verdict for importing receipts.

### Paired Vela workloads

Each full-suite executable in the [paired comparison](../../port_versions.py) was built from its corresponding Vela sources and driver. Both assembly hashes matched the respective full-suite reports. Both builds use the runtime byte comparison and the same third-party libraries. Object hashes are recorded for each build. For each workload, 30 pairs ran in shuffled order with each build first 15 times. Each process checked the published answer and reported the elapsed-time median of five calls. These [diagnostic samples](paired-ports.json) have no strict CPU verdict.

| Workload | Baseline ms | Current ms | Change | Current faster |
| --- | ---: | ---: | ---: | ---: |
| `utf8_validate_16mb` | 0.878 | 0.875 | -0.38% | 14/30 |
| `service_dispatch` | 6.123 | 6.113 | -0.16% | 13/30 |
| `nbody` | 48.628 | 44.256 | -8.99% | 27/30 |
| `blake3_16mb` | 9.102 | 9.855 | +8.28% | 13/30 |
| `zstd_decompress` | 3.785 | 3.746 | -1.03% | 16/30 |
| `arena_alloc_20k` | 0.352 | 0.350 | -0.59% | 18/30 |
| `bytes_eq` | 0.181 | 0.187 | +3.26% | 13/30 |
| `wire_varint_codec` | 8.882 | 8.896 | +0.16% | 16/30 |

### Longer application comparisons

The [Expenses and TCP observations](bulk-pairs.json) and [Manifest and fanout recheck](stability.json) use the same executables as the 40-pair comparison, with 160 new launches of each build for each app. Every result was checked. The CPU and elapsed differences compare medians of the new samples alone. These diagnostics leave the standard app verdicts unchanged.

| Application | Previous CPU ms | Current CPU ms | CPU change | Current faster on CPU | Wall change |
| --- | ---: | ---: | ---: | ---: | ---: |
| expenses | 11.998 | 11.720 | -2.32% | 111/160 | -2.96% |
| tcp | 2.406 | 2.151 | -10.62% | 149/160 | -6.25% |
| manifest | 2.554 | 2.534 | -0.80% | 83/160 | -0.89% |
| fanout | 3.698 | 3.714 | +0.43% | 75/160 | +1.52% |

The string join lost its four-pass lead. A [separate version comparison](join-versions.json) went from 12.666 to 12.593 ms (-0.57%). The new Vela build had the shorter elapsed time in 20 of 30 pairs. The four complete passes remain the basis for the comparison with the other languages.

## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

| Workload | Rival | First run | Repeat |
| --- | --- | --- | --- |
| `tokens` | Blood | -12.44% · 23/30 · pairs | -11.39% · 27/30 · win |
| `expenses` | Blood | -5.06% · 23/30 · pairs | -5.13% · 25/30 · win |
| `http` | Rust | -4.61% · 20/30 · pairs | -10.53% · 29/30 · win |
| `web_notes_4` | Blood | -1.52% · 18/24 · margin | -6.31% · 18/24 · win |
| `web_notes_4` | Rust | -7.28% · 19/24 · win | -7.26% · 16/24 · pairs |

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 2.522 | 2.838 | +12.6% | 58.608 | 72.124 | 35,272 | 35,272 |
| ledger | 3.160 | 3.506 | +11.0% | 60.179 | 97.152 | 35,352 | 35,352 |
| manifest | 2.171 | 2.391 | +10.1% | 64.634 | 105.741 | 52,648 | 52,648 |
| balance | 8.787 | 9.085 | +3.4% | 65.635 | 68.459 | 36,504 | 36,504 |
| tokens | 1.727 | 1.952 | +13.0% | 70.212 | 70.221 | 53,144 | 53,144 |
| expenses | 10.418 | 10.765 | +3.3% | 104.185 | 104.999 | 89,848 | 89,848 |
| http | 5.600 | 6.091 | +8.8% | 61.796 | 64.049 | 35,720 | 35,720 |
| http-patch | 5.884 | 6.681 | +13.5% | 60.990 | 68.936 | 73,336 | 73,336 |
| tcp | 2.404 | 2.261 | -5.9% | 58.118 | 86.754 | 52,888 | 53,032 |
| fanout | 4.235 | 4.128 | -2.5% | 62.361 | 64.799 | 70,664 | 70,664 |

The standard Tokens benchmark validates the same 1,009-row models export in all five languages. The separate offline discovery test below uses an isolated synthetic home. The HTTP transport is shared by several clients.

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `nbody` | 45.838 | 43.016 | -6.2% | no |
| `map_count_words` | 6.193 | 6.026 | -2.7% | yes |
| `u64_to_str` | 12.240 | 12.083 | -1.3% | yes |
| `interner_100k` | 0.721 | 0.689 | -4.4% | yes |
| `str_split_lines` | 0.309 | 0.284 | -8.0% | yes |
| `vec_sum_i64` | 0.313 | 0.292 | -6.8% | yes |
| `vec_sort_str` | 0.946 | 0.925 | -2.2% | yes |
| `bytes_eq` | 0.159 | 0.148 | -6.4% | yes |
| `vec_index_write` | 0.0015 | 0.0016 | +6.9% | yes |
| `bitset_and` | 0.023 | 0.023 | +0.8% | yes |
| `map_u64_lookup` | 0.069 | 0.070 | +0.4% | yes |
| `str_push` | 0.075 | 0.076 | +1.4% | yes |
| `arena_alloc_20k` | 0.326 | 0.328 | +0.5% | yes |
| `hex_decode` | 0.219 | 0.223 | +1.6% | yes |
| `hex_encode` | 0.101 | 0.105 | +3.5% | yes |
| `str_to_u64` | 0.623 | 0.630 | +1.2% | yes |
| `vec_push` | 0.271 | 0.282 | +4.2% | yes |
| `bytes_push` | 0.128 | 0.140 | +9.3% | yes |
| `closure_hof_chain` | 0.499 | 0.534 | +7.0% | yes |
| `vec_sort_u64` | 0.646 | 0.683 | +5.7% | yes |
| `diff_10k` | 1.094 | 1.137 | +4.0% | yes |
| `vec_push_pop` | 0.703 | 0.775 | +10.2% | yes |
| `json_parse` | 1.223 | 1.304 | +6.6% | yes |
| `utf8_validate_16mb` | 0.860 | 0.955 | +11.0% | no |
| `fails_propagate` | 1.351 | 1.459 | +8.0% | yes |
| `map_str_insert` | 2.361 | 2.528 | +7.1% | yes |
| `zstd_decompress` | 2.996 | 3.206 | +7.0% | no |
| `sha256_16mb` | 5.445 | 5.686 | +4.4% | yes |
| `f64_parse_and_fmt` | 2.834 | 3.186 | +12.4% | yes |
| `blake3_16mb` | 7.332 | 7.704 | +5.1% | no |
| `nested_map_vec_mut` | 4.146 | 4.569 | +10.2% | yes |
| `service_dispatch` | 5.992 | 6.444 | +7.5% | no |
| `ast_enum_fold` | 2.483 | 2.983 | +20.2% | yes |
| `wire_varint_codec` | 6.939 | 7.537 | +8.6% | yes |
| `particles` | 22.235 | 22.850 | +2.8% | yes |
| `str_join` | 12.591 | 13.255 | +5.3% | no |
| `hashmap` | 3.000 | 3.703 | +23.4% | yes |
| `map_insert_u64` | 10.578 | 11.431 | +8.1% | yes |
| `bytes_find_any` | 8.610 | 9.519 | +10.6% | yes |
| `alloc_churn_mixed` | 14.640 | 18.008 | +23.0% | yes |
| `heapsort` | 52.577 | 59.597 | +13.4% | yes |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects five checked counters and one price offset per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.872 | 4.436 | 6.604 | 4.487 | 59.856 | win | win | win | win |
| ledger | 3.388 | 3.878 | 3.862 | 3.784 | 78.343 | win | win | win | win |
| manifest | 2.413 | 2.895 | 3.011 | 10.511 | 50.574 | win | win | win | win |
| balance | 9.022 | 9.587 | 9.554 | 9.384 | 53.119 | win | win | inconclusive | win |
| tokens | 1.968 | 2.247 | 2.248 | 3.618 | 47.123 | inconclusive | win | win | win |
| expenses | 10.603 | 11.168 | 11.226 | 12.890 | 55.449 | inconclusive | win | win | win |
| http | 6.379 | 6.957 | 6.687 | 6.799 | 47.864 | win | inconclusive | inconclusive | win |
| http-patch | 6.779 | 7.254 | 7.218 | 7.271 | 48.493 | win | win | win | win |
| tcp | 2.268 | 2.938 | 2.780 | 2.514 | 48.074 | win | win | win | win |
| fanout | 4.176 | 5.476 | 5.284 | 3.943 | 53.188 | win | win | inconclusive | win |

Vela vs Blood and Rust · 17 won · 0 lost · 3 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.804 | 4.349 | 6.946 | 4.655 | 60.650 | win | win | win | win |
| ledger | 3.625 | 4.321 | 4.259 | 4.132 | 87.251 | win | win | win | win |
| manifest | 2.369 | 2.808 | 3.033 | 11.111 | 53.055 | win | win | win | win |
| balance | 9.149 | 9.689 | 9.593 | 9.649 | 53.375 | win | win | inconclusive | win |
| tokens | 1.937 | 2.186 | 2.333 | 3.850 | 50.047 | win | win | win | win |
| expenses | 10.928 | 11.519 | 11.723 | 13.337 | 55.946 | win | win | win | win |
| http | 5.803 | 6.426 | 6.487 | 6.271 | 49.194 | win | win | win | win |
| http-patch | 6.583 | 7.123 | 7.112 | 7.160 | 49.690 | win | win | inconclusive | win |
| tcp | 2.255 | 2.840 | 2.644 | 2.466 | 47.826 | win | win | win | win |
| fanout | 4.080 | 5.463 | 5.284 | 3.893 | 53.411 | win | win | inconclusive | win |

Vela vs Blood and Rust · 20 won · 0 lost · 0 inconclusive

Vela won 17 of 20 comparisons twice. The remaining 3 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `manifest`, `balance`, `http`, `http-patch`, `tcp`, `fanout`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `balance`, `tokens`, `expenses`, `http-patch`, `tcp`, `fanout`.

Vela had lower median CPU time than both rivals on 10 of 10 apps in both runs. The strict comparison also requires a sufficient margin and consistent paired results.

### Concurrent downloads · CPU and elapsed milliseconds

| Run | Vela CPU | Vela elapsed | Blood CPU | Blood elapsed | Rust CPU | Rust elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline run 1 | 3.946 | 13.388 | 5.965 | 10.994 | 4.768 | 10.064 |
| Baseline run 2 | 4.525 | 15.498 | 6.396 | 12.975 | 5.618 | 12.688 |
| Current run 1 | 4.176 | 11.472 | 5.476 | 7.976 | 5.284 | 10.277 |
| Current run 2 | 4.080 | 11.518 | 5.463 | 7.873 | 5.284 | 8.933 |

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 74.191 | 82.753 | 83.044 | win | win | 138.280 | 148.325 | 146.901 |
| [pool · 4 / 4](pool.json) | 97.109 | 98.606 | 104.733 | inconclusive | win | 88.140 | 91.184 | 91.778 |
| [web-repeat · 1 / 1](web-repeat.json) | 85.129 | 95.315 | 93.790 | win | win | 147.129 | 156.676 | 157.029 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 122.408 | 130.659 | 131.994 | win | inconclusive | 93.464 | 95.021 | 97.970 |

Vela won 2 of 4 comparisons twice. The remaining 2 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `web_notes`.
- Repeated wins against Rust on `web_notes`.

### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 2.032 | 3.388 | 324.612 | 164552 |
| web · 1 | Blood | 2.024 | 3.394 | 600.417 | 456120 |
| web · 1 | Rust | 2.445 | 3.761 | 392.118 | 1517336 |
| pool · 4 | Vela | 6.924 | 11.156 | 329.097 | 164552 |
| pool · 4 | Blood | 7.283 | 11.547 | 606.159 | 456120 |
| pool · 4 | Rust | 8.802 | 13.041 | 388.792 | 1517336 |
| web-repeat · 1 | Vela | 2.160 | 3.603 | 349.529 | 164552 |
| web-repeat · 1 | Blood | 2.268 | 3.741 | 626.295 | 456120 |
| web-repeat · 1 | Rust | 2.563 | 3.992 | 418.713 | 1517336 |
| pool-repeat · 4 | Vela | 8.067 | 13.117 | 516.597 | 164552 |
| pool-repeat · 4 | Blood | 8.465 | 13.375 | 1143.699 | 456120 |
| pool-repeat · 4 | Rust | 10.197 | 15.353 | 480.644 | 1517336 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

### Paired Vela notebook servers

The [server runner](../../web_versions.py) alternated the baseline and current worker builds in 40 balanced pairs per configuration. Each worker warmed up on four requests. Each measured batch served 64 new connections. The [raw observations](web-versions.json) include per-process CPU readings and assembly digests. These are diagnostic comparisons. The repeated three-language results and all losses stay in the table above.

| Workers | Baseline CPU µs/request | Current CPU µs/request | CPU change | Current faster on CPU | Baseline wall µs/request | Current wall µs/request | Wall change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 84.150 | 82.073 | -2.47% | 22/40 | 138.526 | 137.966 | -0.40% |
| 4 | 126.794 | 124.081 | -2.14% | 21/40 | 72.036 | 71.996 | -0.05% |

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **37 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 38, equal on 0 and higher on 3.
- Against Rust the Vela median was lower on 37, equal on 0 and higher on 4.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **36 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `service_dispatch`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 37, equal on 0 and higher on 4.
- Against Rust the Vela median was lower on 39, equal on 0 and higher on 2.

Vela had the lowest median in both runs on `vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

The table ranks up to five workloads by extra time per call relative to the faster rival in the repeat. Input sizes differ, so the list prioritizes time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `nbody` | 42.880 | Rust | 40.026 | 2.853 |
| `blake3_16mb` | 7.452 | Blood | 5.045 | 2.407 |
| `zstd_decompress` | 3.174 | Blood | 2.611 | 0.563 |
| `str_join` | 13.342 | Blood | 13.070 | 0.272 |
| `utf8_validate_16mb` | 0.885 | Blood | 0.884 | 0.00142 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.277 | 0.392 | 0.376 | 0.306 | 0.387 | 0.436 |
| `bytes_eq` | 0.146 | 0.152 | 0.155 | 0.151 | 0.167 | 0.158 |
| `str_split_lines` | 0.280 | 0.855 | 0.860 | 0.288 | 0.930 | 0.905 |
| `u64_to_str` | 11.671 | 19.884 | 26.901 | 12.494 | 21.048 | 27.529 |
| `str_to_u64` | 0.635 | 1.041 | 2.444 | 0.626 | 0.988 | 2.376 |
| `hex_encode` | 0.111 | 0.140 | 0.143 | 0.100 | 0.142 | 0.145 |
| `hex_decode` | 0.224 | 0.294 | 0.935 | 0.221 | 0.299 | 0.927 |
| `json_parse` | 1.317 | 2.345 | 10.170 | 1.291 | 2.198 | 7.469 |
| `blake3_16mb` | 7.956 | 5.377 | 7.859 | 7.452 | 5.045 | 7.497 |
| `arena_alloc_20k` | 0.328 | 0.354 | 0.357 | 0.328 | 0.339 | 0.363 |
| `interner_100k` | 0.691 | 0.862 | 2.838 | 0.687 | 0.880 | 2.725 |
| `bitset_and` | 0.023 | 0.065 | 0.051 | 0.022 | 0.055 | 0.048 |
| `map_u64_lookup` | 0.071 | 0.391 | 0.517 | 0.068 | 0.359 | 0.442 |
| `map_str_insert` | 2.601 | 2.671 | 4.583 | 2.455 | 2.609 | 4.449 |
| `diff_10k` | 1.122 | 2.416 | 2.153 | 1.152 | 2.313 | 2.099 |
| `str_push` | 0.077 | 0.667 | 0.409 | 0.076 | 0.531 | 0.400 |
| `map_count_words` | 6.204 | 7.628 | 8.919 | 5.847 | 7.329 | 8.420 |
| `vec_sort_str` | 0.915 | 2.166 | 2.133 | 0.934 | 2.172 | 2.047 |
| `str_join` | 13.167 | 13.445 | 17.355 | 13.342 | 13.070 | 16.419 |
| `vec_sort_u64` | 0.657 | 0.787 | 2.199 | 0.709 | 0.823 | 2.254 |
| `bytes_push` | 0.134 | 1.593 | 1.439 | 0.146 | 1.713 | 1.671 |
| `map_insert_u64` | 11.871 | 18.752 | 52.977 | 10.991 | 18.357 | 50.553 |
| `vec_index_write` | 0.00162 | 1.237 | 1.056 | 0.00158 | 1.157 | 1.035 |
| `vec_push_pop` | 0.771 | 2.910 | 4.841 | 0.778 | 2.954 | 5.447 |
| `vec_push` | 0.265 | 1.665 | 3.479 | 0.300 | 1.711 | 3.568 |
| `heapsort` | 62.085 | 73.157 | 75.477 | 57.109 | 65.932 | 65.777 |
| `nbody` | 43.152 | 71.116 | 40.611 | 42.880 | 71.283 | 40.026 |
| `particles` | 23.061 | 106.991 | 58.314 | 22.640 | 99.843 | 54.739 |
| `hashmap` | 4.122 | 4.873 | 5.025 | 3.284 | 3.785 | 3.983 |
| `ast_enum_fold` | 3.196 | 3.307 | 3.266 | 2.771 | 3.037 | 2.984 |
| `closure_hof_chain` | 0.556 | 0.830 | 0.830 | 0.511 | 0.765 | 0.765 |
| `fails_propagate` | 1.522 | 2.354 | 2.568 | 1.395 | 1.993 | 2.226 |
| `service_dispatch` | 6.690 | 6.549 | 6.561 | 6.198 | 6.203 | 6.214 |
| `alloc_churn_mixed` | 17.148 | 20.782 | 25.332 | 18.869 | 21.257 | 23.179 |
| `nested_map_vec_mut` | 4.641 | 5.404 | 5.230 | 4.496 | 5.167 | 5.350 |
| `bytes_find_any` | 9.967 | 38.624 | 10.738 | 9.070 | 36.264 | 10.101 |
| `utf8_validate_16mb` | 1.025 | 1.059 | 1.375 | 0.885 | 0.884 | 1.234 |
| `f64_parse_and_fmt` | 3.420 | 3.761 | 4.619 | 2.951 | 3.219 | 3.999 |
| `wire_varint_codec` | 7.960 | 9.507 | 10.940 | 7.115 | 8.498 | 9.777 |
| `zstd_decompress` | 3.239 | 2.585 | 3.201 | 3.174 | 2.611 | 3.113 |
| `sha256_16mb` | 5.812 | 6.876 | 6.907 | 5.559 | 6.574 | 6.530 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The hash table stores one-based indices in a zero-initialized array. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters cover floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.316 | 0.416 | 0.423 | 0.422 | 12.145 | win | win |
| u64_to_str | 13.821 | 22.987 | 118.112 | 81.762 | 236.233 | win | win |
| vec_index_write | 0.0016 | 1.120 | 1.129 | 1.128 | 8.179 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.338 | 0.474 | 0.455 | 0.463 | 12.518 | win | win |
| u64_to_str | 14.210 | 24.337 | 128.011 | 88.333 | 250.725 | win | win |
| vec_index_write | 0.00162 | 1.157 | 1.183 | 1.178 | 8.661 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.156 | 2.090 | 2.085 | 2.099 | 18.593 | win | win |
| lcg | 0.065 | 4.173 | 4.171 | 4.272 | 9.577 | win | win |
| remainder | 3.402 | 4.168 | 4.167 | 4.152 | 4.358 | win | win |
| hailstone | 1.656 | 2.096 | 2.093 | 2.119 | 6.927 | win | win |
| strings | 0.658 | 1.167 | 3.243 | 2.382 | 1.685 | win | win |
| structs | 3.130 | 3.910 | 3.905 | 4.001 | 30.102 | win | win |
| heap | 0.781 | 2.118 | 2.133 | 2.192 | 32.535 | win | win |
| modules | 0.023 | 0.789 | 0.778 | 0.797 | 17.663 | win | win |
| signed | 1.187 | 1.612 | 1.339 | 1.671 | 9.839 | win | win |
| smooth | 1.621 | 2.069 | 2.073 | 1.591 | 7.906 | win | win |
| window | 1.212 | 2.143 | 2.141 | 2.186 | 16.343 | win | win |
| counts | 0.682 | 1.207 | 2.076 | 2.483 | 2.264 | win | win |
| packets | 0.297 | 1.181 | 1.178 | 1.195 | 20.328 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.154 | 2.052 | 2.048 | win | win |
| lcg | 0.064 | 4.084 | 4.089 | win | win |
| remainder | 3.350 | 4.080 | 4.098 | win | win |
| hailstone | 1.632 | 2.049 | 2.062 | win | win |
| strings | 0.651 | 1.142 | 3.041 | win | win |
| structs | 3.073 | 3.837 | 3.817 | win | win |
| heap | 0.771 | 2.103 | 2.107 | win | win |
| modules | 0.022 | 0.779 | 0.763 | win | win |
| signed | 1.165 | 1.593 | 1.319 | win | win |
| smooth | 1.601 | 2.028 | 2.025 | win | win |
| window | 1.196 | 2.102 | 2.084 | win | win |
| counts | 0.665 | 1.196 | 1.970 | win | win |
| packets | 0.298 | 1.163 | 1.158 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Vela won all 26 comparisons in both runs.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 6.465 | 8.033 | 2.50 |
| cold | tokscale | 50.287 | 150.307 | 19.13 |
| warm | vela | 6.125 | 7.767 | 2.49 |
| warm | tokscale | 35.026 | 16.953 | 17.75 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.

## 30,000-row token exports

This supplemental run keeps the CPU correction for all six CLI apps. The same synthetic model export and independent price oracle were used in every language. CPU medians are in milliseconds. The Vela binary hashes matched the corresponding builds in the ten-app comparison. The larger fixture does not affect the ten-app score.

[large-tokens.json](large-tokens.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| tokens-large | 5.670 | 8.108 | 10.479 | 55.197 | 92.279 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 0 inconclusive

[large-tokens-repeat.json](large-tokens-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| tokens-large | 5.334 | 7.809 | 9.797 | 53.623 | 90.924 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 0 inconclusive

In [40 paired launches](large-versions.json), median CPU time went from 5.312 to 5.266 ms (-0.88%). The new Vela build used less CPU in 23 pairs.

## Controlled layouts and new stream sizes

The [extra runner](../../bulk.py) uses the same five programs over four inputs outside the standard ten-app comparison. The first two cases import the same shuffled 4,507 receipts and 100 updates into empty, initialized databases with a common page size. The other cases transfer a fresh random stream of 128 KiB plus 17 bytes or 12 MiB plus 73 bytes. The socket implementations remain different. CPU times include launching the program and are in milliseconds. Each case uses 30 balanced rounds and a two-sided sign test with a 0.05/16 threshold.

[bulk.json](bulk.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| expenses-4096 | 21.981 | 22.366 | 23.402 | 26.367 | 76.221 | inconclusive | inconclusive | win | win |
| expenses-16384 | 20.178 | 20.857 | 21.012 | 24.982 | 73.914 | inconclusive | inconclusive | win | win |
| tcp-131089 | 2.099 | 2.336 | 2.331 | 1.972 | 50.653 | win | win | inconclusive | win |
| tcp-12582985 | 3.558 | 4.745 | 4.441 | 4.386 | 59.763 | win | win | win | win |

Vela vs Blood and Rust · 4 won · 0 lost · 4 inconclusive

[bulk-repeat.json](bulk-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| expenses-4096 | 19.335 | 19.441 | 19.712 | 22.668 | 65.352 | inconclusive | inconclusive | win | win |
| expenses-16384 | 20.011 | 19.494 | 21.246 | 24.148 | 69.289 | inconclusive | inconclusive | win | win |
| tcp-131089 | 1.939 | 2.152 | 2.003 | 1.859 | 47.539 | inconclusive | inconclusive | inconclusive | win |
| tcp-12582985 | 3.328 | 4.250 | 4.252 | 4.049 | 52.555 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 6 inconclusive

### Wall time on the additional inputs · milliseconds

| Run | Workload | Vela | Blood | Rust | C | PHP |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | expenses-4096 | 27.118 | 27.867 | 29.092 | 32.409 | 86.116 |
| 1 | expenses-16384 | 23.500 | 23.910 | 24.149 | 28.045 | 79.602 |
| 1 | tcp-131089 | 4.037 | 4.305 | 4.257 | 3.935 | 55.117 |
| 1 | tcp-12582985 | 8.069 | 8.550 | 8.815 | 8.080 | 65.529 |
| 2 | expenses-4096 | 33.257 | 34.760 | 31.385 | 33.743 | 82.480 |
| 2 | expenses-16384 | 22.867 | 22.773 | 24.208 | 26.943 | 74.481 |
| 2 | tcp-131089 | 4.041 | 4.050 | 3.975 | 3.852 | 52.448 |
| 2 | tcp-12582985 | 8.619 | 9.070 | 8.937 | 8.373 | 60.667 |
