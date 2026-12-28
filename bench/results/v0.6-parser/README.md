# Vela 0.6 expression parser and native performance

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**Vela led both rivals on 36 of 41 workloads in all four passes**, compared with 37 in the previous build. All three languages matched every published checksum. These [four-pass results](#four-complete-passes) compare elapsed time, including small differences.

**The strict kernel gate passed.** Vela won 26 of 26 kernel comparisons, 20 of 20 application comparisons and 4 of 4 notebook server comparisons in both CPU runs.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 20 | 0 | 0 |
| Apps including HTTP and TCP | 2 | 20 | 0 | 0 |
| Notebook server | 1 | 4 | 0 | 0 |
| Notebook server | 2 | 4 | 0 | 0 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 26 | 0 | 0 |
| Vela kernels | 2 | 26 | 0 | 0 |

- Four streams, fanout · 12.921 ms elapsed. Blood 14.047 ms, Rust 14.161 ms.
- Four streams, fanout-repeat · 8.771 ms elapsed. Blood 12.619 ms, Rust 10.581 ms.
- Four workers, pool · 99.25 µs CPU per request. Blood 123.01 µs (win), Rust 122.35 µs (win).
- Four workers, pool-repeat · 121.49 µs CPU per request. Blood 137.70 µs (win), Rust 148.51 µs (win).

The [paired server comparison](#paired-vela-notebook-servers) alternates two Vela builds. Fresh connections and a new database handle for each request keep that work in the measurement. The application verdicts measure process CPU. Wall times can move differently, especially for concurrent downloads.

### What the paired tests show

- **N-body** changed from 40.954 to 39.806 ms elapsed (-2.80%). The new build was faster in 30 of 30 pairs.
- **Zstandard decompression** changed from 2.928 to 2.606 ms elapsed (-11.00%). The new build was faster in 30 of 30 pairs.
- **BLAKE3** changed from 7.458 to 7.495 ms elapsed (+0.50%). The new build was faster in 15 of 30 pairs.
- **Service dispatch** changed from 6.172 to 6.182 ms elapsed (+0.16%). The new build was faster in 17 of 30 pairs.
- **Four workers, 40 pairs.** CPU per request went from 105.06 to 106.60 µs (+1.47%). Batch wall time changed by -3.16%. The new build used less CPU in 19 pairs and finished sooner in 21.
- **Four workers, 160 pairs.** CPU per request went from 110.73 to 109.58 µs (-1.04%). Batch wall time changed by -3.15%. The new build used less CPU in 92 pairs and finished sooner in 82.

The four-worker CPU change switched direction between runs, and the new server finished sooner in only about half the pairs. The regression remains open. The Zstandard improvement comes from changes to the build of a native dependency. The paired elapsed times and worker comparisons above are diagnostics. They have no strict verdict. See the [app comparison with the previous build](#paired-vela-builds) for paired CPU verdicts and the [supplemental cases](#controlled-layouts-and-new-stream-sizes) for other page and stream sizes.

**All ten application binaries matched the previous build byte for byte.** Differences in their CPU verdicts versus Blood or Rust reflect the measurement sessions. No speedup in these ten executables is attributable to this compiler change. The SQLite web worker is built separately and does include new native code.

Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md). Run `python3 bench/audit.py bench/results/v0.6-parser` from the repository root to replay the paired comparisons and full workload medians.

## Reusable process workers

The [Vela-only jobs comparison](../../jobs/README.md) runs 128 short text transformations with a limit of four workers. Across 25 randomized pairs, fresh processes took **77.580 ms** and the reusable pool took **7.687 ms** in median elapsed time. The pool was faster in 24 pairs. This measures small jobs in fresh launches. It does not compare the pool with Blood or Rust. [All pairs](jobs.json).

## Changes in this 0.6.0-dev build

The baseline is the [previous 0.6 build](../v0.6-throughput/README.md), **including** its local improvements to dictionary insertion, integer scanning, Expenses and Zstandard. Both builds identify as 0.6.0-dev. The candidate was assembled in isolation while separate HTTP and Web changes were in progress. The [Blood](blood.md) and [Rust](rust.md) comparisons distinguish CPU from elapsed time. All 41 workloads kept their original inputs, rival programs and published checksums.

- **Compiler bootstrap.** The [Vela operator parser](../../../packages/vela/bootstrap/expression.vel) handles precedence, grouping, prefix operators, postfix `?`, newlines and depth limits. Rust still owns the other grammar rules and the syntax tree. The [tests](../../../docs/bootstrap.md) compared 1,076 syntax trees and 1,230 diagnostics, including invalid input. Both compilers emitted identical assembly for the bootstrap sources, Islands, Tokens and the 41 workloads. Timed runs use the seed driver. Runtime measurements exclude parsing and compilation.
- **Floating-point scheduling.** The [ARM64 scheduler](../../../packages/vela/src/arm/repeat_schedule.rs) uses dependencies from two future loop iterations to choose the order of instructions in one iteration. It can recompute a scalar difference to free a register. Each paired division retains its two zero checks. The original loop handles failed guards. The numerical workload and floating-point reduction order stay the same.
- **Zstandard.** The [ARM64 build](../../upstream/full/zstd.md) loads each sequence symbol as a single word, extracts state bits with a register mask and avoids two empty length reads when a bitstream reload is unnecessary. The pinned Zstandard dependency, complete decode, frame checksum and Vela output fold remain in the measurement. Compilation cost is separate.
- **Worker memory.** The [SQLite pool](../../../packages/vela-sqlite/README.md#native-web-workers) adds reusable 256-byte, 4 KiB and 8 KiB slots. Reserved storage rises from 104 to 138 KiB per process. The suggested connection lookaside falls from 32 to 8 KiB. Each request still opens a fresh database connection and every batch checks the full response. Native worker code is linked after generation of the Vela assembly, so the two paired runs now record both assembly and binary fingerprints.
- **BLAKE3 and service dispatch.** The LLVM library trial and a sweep over 16 dispatch loop layouts showed no reproducible gain. Both implementations remain unchanged. The [earlier C control](../../blake3-control/README.md) and the probe below help distinguish library time from surrounding work.

### Native adapter costs

The [instrumented runs](codec-costs.json) separate buffer preparation, the native call and output processing. Each value is a median in milliseconds. Instrumentation timing and the earlier BLAKE3 control are independent of the four complete passes.

| Workload | Invocation | Setup | Native call | Finish |
| --- | --- | ---: | ---: | ---: |
| `zstd_decompress` | first | 0.001729 | 2.202166 | 0.536188 |
| `zstd_decompress` | later | 0.022312 | 1.953750 | 0.539354 |
| `blake3_16mb` | first | 0.000416 | 7.498812 | 0.000396 |
| `blake3_16mb` | later | 0.000250 | 7.406833 | 0.000459 |

### Wire codec follow-up

The same 250,000 records were allocated, encoded and decoded in each invocation. The [wire test](../../upstream/full/test_wire.py) checks payload bytes independently of the official checksum.

| Run | Vela ms | Blood ms | Rust ms | Vela vs faster rival |
| --- | ---: | ---: | ---: | ---: |
| Baseline run 1 | 6.869 | 8.188 | 9.268 | -16.1% |
| Baseline run 2 | 6.902 | 8.196 | 9.340 | -15.8% |
| Current run 1 | 7.339 | 8.717 | 9.858 | -15.8% |
| Current run 2 | 7.115 | 8.464 | 9.628 | -15.9% |

The decimal formatter was **fmt 12.2.1**. Both runs used the same compiler and adapter sources.

- Lower than Blood in both elapsed-time runs on 38 of 41 workloads.
- Lower than Rust in both elapsed-time runs on 39 of 41 workloads.
- Still missing a repeated lead over both rivals on `blake3_16mb`, `service_dispatch`, `zstd_decompress`.

### Close elapsed-time results

These rows were within 3% of the faster rival in at least one run. A negative percentage favors Vela. The official workload table uses elapsed time, so small leads contribute to the count of lowest medians but do not establish strict CPU wins.

| Workload | First run | Repeat |
| --- | ---: | ---: |
| `bytes_eq` | -0.549% | -2.507% |
| `nbody` | -1.007% | -1.338% |
| `service_dispatch` | +0.650% | +0.525% |
| `zstd_decompress` | +1.058% | -0.360% |

## What changed since the previous 0.6 build

The [previous results](../v0.6-throughput/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 37 workloads previously and 38 here. Repeated application wins changed from 19 to 20 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — `nbody`.
- Previous leads that did not repeat — none.
- Gained repeated application wins — `tokens` vs Blood.
- Lost repeated application wins — none.

### Previously unfinished workloads in the first two passes

A lead requires lower elapsed-time medians than both rivals in both sessions of the current comparison. Each difference below is relative to that run’s faster rival. Negative values favor Vela. This table includes every workload where the previous comparison lacked a repeated lead.

| Workload | First run | Repeat | Led both times |
| --- | ---: | ---: | --- |
| `blake3_16mb` | +49.81% | +40.86% | no |
| `nbody` | -1.01% | -1.34% | yes |
| `service_dispatch` | +0.65% | +0.52% | no |
| `zstd_decompress` | +1.06% | -0.36% | no |

Vela gained a repeated lead on 1 of the 4 previously unfinished rows. 0 of the previous 37 repeated leads did not carry over.

### Four complete passes

All four passes used the same sources and build options with all six language orders. Each cell compares Vela’s median elapsed time with the faster rival. Negative values favor Vela. The number of leads counts even very small gaps, so a change of rank alone is weak evidence.

Vela led on **36 of 41** workloads in all four passes, compared with 37 previously. The four individual counts were 38, 39, 37, 39. Requiring at least 3% less elapsed time than both rivals in every session leaves 35 of 41. This extra threshold has no statistical test. The additional passes leave the original pair and the strict CPU verdicts unchanged.

- New four-pass leads — none.
- Previous four-pass leads that did not repeat — `bytes_eq`.
- No lead in any pass — `blake3_16mb`.

| Workload | Leads | [First](full.json) | [Repeat](full-repeat.json) | [Third](full-3.json) | [Fourth](full-4.json) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `blake3_16mb` | 0/4 | +49.811% | +40.861% | +48.272% | +55.822% |
| `service_dispatch` | 1/4 | +0.650% | +0.525% | -0.279% | +0.660% |
| `zstd_decompress` | 2/4 | +1.058% | -0.360% | +0.609% | -1.653% |
| `bytes_eq` | 3/4 | -0.549% | -2.507% | +2.013% | -0.739% |
| `nbody` | 3/4 | -1.007% | -1.338% | +3.035% | -1.197% |
| `str_join` | 4/4 | -3.363% | -4.022% | -3.265% | -3.814% |
| `arena_alloc_20k` | 4/4 | -5.076% | -4.280% | -2.842% | -4.517% |
| `ast_enum_fold` | 4/4 | -5.241% | -4.509% | -8.710% | -6.457% |
| `f64_parse_and_fmt` | 4/4 | -8.481% | -7.764% | -8.203% | -8.548% |
| `bytes_find_any` | 4/4 | -9.060% | -10.076% | -13.927% | -9.778% |
| `heapsort` | 4/4 | -9.933% | -9.681% | -10.492% | -10.310% |
| `hashmap` | 4/4 | -10.296% | -20.097% | -14.821% | -10.579% |
| `vec_sort_u64` | 4/4 | -14.640% | -13.251% | -13.561% | -10.413% |
| `nested_map_vec_mut` | 4/4 | -14.431% | -10.301% | -12.789% | -14.522% |
| `sha256_16mb` | 4/4 | -16.107% | -14.331% | -14.048% | -14.929% |
| `wire_varint_codec` | 4/4 | -15.810% | -15.933% | -15.937% | -16.249% |
| `interner_100k` | 4/4 | -17.040% | -15.055% | -16.014% | -15.991% |
| `map_str_insert` | 4/4 | -14.736% | -16.101% | -16.422% | -16.466% |
| `alloc_churn_mixed` | 4/4 | -18.432% | -17.165% | -5.490% | -17.901% |
| `map_count_words` | 4/4 | -21.126% | -20.835% | -22.955% | -21.238% |
| `utf8_validate_16mb` | 4/4 | -23.591% | -23.066% | -24.477% | -22.338% |
| `vec_sum_i64` | 4/4 | -24.168% | -25.377% | -20.995% | -23.984% |
| `hex_decode` | 4/4 | -25.603% | -28.761% | -24.062% | -25.817% |
| `hex_encode` | 4/4 | -28.197% | -25.352% | -27.028% | -29.103% |
| `fails_propagate` | 4/4 | -28.376% | -28.858% | -33.131% | -29.749% |
| `closure_hof_chain` | 4/4 | -32.653% | -32.725% | -32.544% | -33.686% |
| `map_insert_u64` | 4/4 | -35.859% | -35.918% | -35.994% | -37.090% |
| `str_to_u64` | 4/4 | -37.290% | -37.874% | -37.498% | -35.933% |
| `json_parse` | 4/4 | -40.072% | -38.360% | -39.660% | -46.207% |
| `u64_to_str` | 4/4 | -39.528% | -42.796% | -40.995% | -33.480% |
| `diff_10k` | 4/4 | -50.062% | -47.752% | -47.329% | -48.115% |
| `bitset_and` | 4/4 | -53.700% | -51.611% | -53.411% | -54.466% |
| `vec_sort_str` | 4/4 | -54.350% | -55.472% | -55.337% | -56.177% |
| `particles` | 4/4 | -57.930% | -57.729% | -57.996% | -57.528% |
| `str_split_lines` | 4/4 | -63.857% | -65.000% | -65.143% | -62.069% |
| `vec_push_pop` | 4/4 | -76.051% | -74.251% | -75.062% | -75.755% |
| `map_u64_lookup` | 4/4 | -81.245% | -81.243% | -81.081% | -81.223% |
| `str_push` | 4/4 | -81.328% | -81.217% | -81.335% | -81.380% |
| `vec_push` | 4/4 | -82.762% | -82.847% | -82.592% | -82.833% |
| `bytes_push` | 4/4 | -89.398% | -90.305% | -90.468% | -90.788% |
| `vec_index_write` | 4/4 | -99.851% | -99.852% | -99.853% | -99.851% |

### Four-pass times for the four original gaps

The table includes each workload that missed a lead in the previous four passes, plus any new misses. Times are the median of the four session medians in milliseconds. The lead count above still requires Vela to finish ahead of both rivals in every session.

| Workload | Vela | Blood | Rust | Vela vs Blood | Vela vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| `blake3_16mb` | 7.677 | 5.081 | 7.621 | +51.11% | +0.74% |
| `bytes_eq` | 0.152 | 0.156 | 0.156 | -2.70% | -2.96% |
| `nbody` | 39.575 | 70.501 | 40.016 | -43.87% | -1.10% |
| `service_dispatch` | 6.175 | 6.154 | 6.190 | +0.34% | -0.24% |
| `zstd_decompress` | 2.569 | 2.582 | 3.136 | -0.53% | -18.09% |

### Extended comparison of missed leads

The [runner](../../elapsed_recheck.py) selected all five workloads on which Vela missed a lead in at least one full pass. Each workload ran for 30 more rounds with five timed calls per process and five repeats of all six language orders. Each process checked the published answer. These [additional samples](elapsed-recheck.json) use elapsed time in milliseconds. The last two columns count rounds in which Vela finished faster. The original four-pass count and the strict CPU verdicts stay unchanged.

| Workload | Vela ms | Blood ms | Rust ms | Faster than Blood | Faster than Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| `bytes_eq` | 0.1567 | 0.1603 | 0.1660 | 22/30 | 22/30 |
| `blake3_16mb` | 7.4847 | 5.1159 | 7.4767 | 0/30 | 14/30 |
| `nbody` | 39.8557 | 70.9543 | 40.3036 | 30/30 | 28/30 |
| `service_dispatch` | 6.1455 | 6.1406 | 6.1510 | 14/30 | 16/30 |
| `zstd_decompress` | 2.4835 | 2.5218 | 3.0291 | 23/30 | 30/30 |

Vela had the lowest extended median on `bytes_eq`, `nbody`, `zstd_decompress`. Blood led on `blake3_16mb`, `service_dispatch`. The small gap on service dispatch leaves its ranking sensitive to noise.

### Paired Vela builds

Both versions ran against the same input in [40 randomized pairs per app](versions.json) after one warm-up each. Each version went first in 20 pairs. The [runner](../../versions.py) verified every answer and checked the SQLite rows after every import. These verdicts compare the candidate with the baseline using the 3% margin and a two-sided sign test at 0.05 divided by ten. This is separate from the repeated comparison with Blood and Rust.

| App | Baseline CPU ms | Current CPU ms | Change | Current faster | Same binary | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 2.739 | 2.653 | -3.12% | 23/40 | yes | inconclusive |
| ledger | 3.367 | 3.248 | -3.53% | 26/40 | yes | inconclusive |
| manifest | 2.212 | 2.212 | -0.02% | 25/40 | yes | inconclusive |
| balance | 8.736 | 8.765 | +0.34% | 18/40 | yes | inconclusive |
| tokens | 1.734 | 1.671 | -3.66% | 26/40 | yes | inconclusive |
| expenses | 8.069 | 8.100 | +0.38% | 18/40 | yes | inconclusive |
| http | 6.016 | 5.964 | -0.86% | 22/40 | yes | inconclusive |
| http-patch | 6.263 | 6.279 | +0.27% | 17/40 | yes | inconclusive |
| tcp | 2.175 | 2.244 | +3.22% | 18/40 | yes | inconclusive |
| fanout | 3.421 | 3.253 | -4.92% | 19/40 | yes | inconclusive |

**Expense report rendering.** The extra comparison used the same 2,503 imported receipts for both builds. Every report matched the baseline HTML byte for byte and the database still matched the input at the end. Median process CPU changed from 3.522 to 3.507 ms (-0.44%). The new build was faster in 23 of 40 pairs. This supplemental measurement has no effect on the verdict for importing receipts.

### Paired Vela workloads

Each full-suite executable in the [paired comparison](../../port_versions.py) was built from its corresponding Vela sources and driver. Both assembly hashes matched the respective full-suite reports. Both builds use the same BLAKE3 provider. Both use pinned Zstandard sources. The current build adds the packed sequence reads described above. Object hashes are recorded for each build. For each workload, 30 pairs ran in shuffled order with each build first 15 times. Each process checked the published answer and reported the elapsed-time median of five calls. These [diagnostic samples](paired-ports.json) have no strict CPU verdict.

| Workload | Baseline ms | Current ms | Change | Current faster |
| --- | ---: | ---: | ---: | ---: |
| `map_str_insert` | 2.332 | 2.365 | +1.41% | 17/30 |
| `service_dispatch` | 6.172 | 6.182 | +0.16% | 17/30 |
| `nbody` | 40.954 | 39.806 | -2.80% | 30/30 |
| `blake3_16mb` | 7.458 | 7.495 | +0.50% | 15/30 |
| `zstd_decompress` | 2.928 | 2.606 | -11.00% | 30/30 |
| `wire_varint_codec` | 7.261 | 7.216 | -0.62% | 14/30 |

### Longer application comparisons

The [Expenses and TCP observations](bulk-pairs.json) and [Manifest and fanout recheck](stability.json) use the same executables as the 40-pair comparison, with 160 new launches of each build for each app. Every result was checked. The CPU and elapsed differences compare medians of the new samples alone. These diagnostics leave the standard app verdicts unchanged.

| Application | Previous CPU ms | Current CPU ms | CPU change | Current faster on CPU | Wall change |
| --- | ---: | ---: | ---: | ---: | ---: |
| expenses | 8.370 | 8.280 | -1.08% | 93/160 | -0.54% |
| tcp | 2.636 | 2.622 | -0.53% | 81/160 | +0.60% |
| manifest | 1.956 | 1.982 | +1.33% | 78/160 | -0.42% |
| fanout | 3.236 | 3.321 | +2.60% | 80/160 | +1.84% |

## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

Every strict comparison won twice.

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 2.205 | 2.511 | +13.9% | 57.669 | 64.525 | 35,304 | 35,304 |
| ledger | 2.776 | 3.099 | +11.6% | 58.951 | 62.138 | 35,384 | 35,384 |
| manifest | 1.920 | 2.212 | +15.2% | 58.075 | 68.560 | 52,680 | 52,680 |
| balance | 8.348 | 8.783 | +5.2% | 56.925 | 70.406 | 36,536 | 36,536 |
| tokens | 1.472 | 1.875 | +27.4% | 61.798 | 71.399 | 53,176 | 53,176 |
| expenses | 7.404 | 8.268 | +11.7% | 99.487 | 103.431 | 89,880 | 89,880 |
| http | 5.065 | 5.966 | +17.8% | 61.800 | 71.116 | 35,768 | 35,768 |
| http-patch | 5.473 | 6.612 | +20.8% | 65.888 | 75.852 | 90,616 | 90,616 |
| tcp | 1.859 | 2.188 | +17.7% | 59.005 | 65.824 | 53,064 | 53,064 |
| fanout | 4.555 | 4.333 | -4.9% | 59.238 | 67.388 | 70,840 | 70,840 |

The standard Tokens benchmark validates the same 1,009-row models export in all five languages. The separate offline discovery test below uses an isolated synthetic home. The HTTP transport is shared by several clients.

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `nbody` | 39.699 | 39.545 | -0.4% | yes |
| `zstd_decompress` | 2.694 | 2.587 | -4.0% | no |
| `str_split_lines` | 0.313 | 0.313 | -0.1% | yes |
| `vec_index_write` | 0.00152 | 0.0015 | -1.3% | yes |
| `bitset_and` | 0.022 | 0.023 | +4.0% | yes |
| `str_push` | 0.073 | 0.075 | +3.4% | yes |
| `vec_push` | 0.264 | 0.267 | +1.0% | yes |
| `vec_sum_i64` | 0.289 | 0.293 | +1.3% | yes |
| `map_u64_lookup` | 0.066 | 0.071 | +6.8% | yes |
| `bytes_push` | 0.125 | 0.130 | +4.3% | yes |
| `hex_encode` | 0.102 | 0.109 | +6.7% | yes |
| `bytes_eq` | 0.145 | 0.152 | +4.8% | yes |
| `arena_alloc_20k` | 0.320 | 0.328 | +2.5% | yes |
| `closure_hof_chain` | 0.496 | 0.511 | +3.2% | yes |
| `hex_decode` | 0.215 | 0.231 | +7.5% | yes |
| `vec_sort_u64` | 0.609 | 0.626 | +2.8% | yes |
| `utf8_validate_16mb` | 0.673 | 0.694 | +3.1% | yes |
| `interner_100k` | 0.684 | 0.713 | +4.2% | yes |
| `fails_propagate` | 1.378 | 1.409 | +2.2% | yes |
| `vec_sort_str` | 0.894 | 0.933 | +4.4% | yes |
| `vec_push_pop` | 0.634 | 0.679 | +7.1% | yes |
| `str_to_u64` | 0.615 | 0.662 | +7.6% | yes |
| `diff_10k` | 1.032 | 1.122 | +8.7% | yes |
| `service_dispatch` | 6.008 | 6.175 | +2.8% | no |
| `f64_parse_and_fmt` | 2.801 | 2.974 | +6.2% | yes |
| `json_parse` | 1.219 | 1.399 | +14.8% | yes |
| `sha256_16mb` | 5.407 | 5.635 | +4.2% | yes |
| `map_str_insert` | 1.990 | 2.272 | +14.2% | yes |
| `wire_varint_codec` | 6.885 | 7.227 | +5.0% | yes |
| `str_join` | 12.263 | 12.628 | +3.0% | yes |
| `map_insert_u64` | 10.203 | 10.576 | +3.7% | yes |
| `particles` | 22.116 | 22.501 | +1.7% | yes |
| `blake3_16mb` | 7.283 | 7.677 | +5.4% | no |
| `ast_enum_fold` | 2.394 | 2.813 | +17.5% | yes |
| `nested_map_vec_mut` | 4.137 | 4.582 | +10.8% | yes |
| `map_count_words` | 5.610 | 6.068 | +8.2% | yes |
| `hashmap` | 2.930 | 3.419 | +16.7% | yes |
| `bytes_find_any` | 8.610 | 9.122 | +5.9% | yes |
| `alloc_churn_mixed` | 14.679 | 15.261 | +4.0% | yes |
| `u64_to_str` | 11.687 | 13.451 | +15.1% | yes |
| `heapsort` | 50.933 | 56.436 | +10.8% | yes |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects five checked counters and one price offset per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.630 | 4.059 | 6.303 | 4.229 | 54.847 | win | win | win | win |
| ledger | 3.223 | 3.850 | 3.889 | 3.715 | 76.938 | win | win | win | win |
| manifest | 2.209 | 2.729 | 2.833 | 10.451 | 49.538 | win | win | win | win |
| balance | 8.739 | 9.388 | 9.345 | 9.172 | 51.401 | win | win | win | win |
| tokens | 1.877 | 2.173 | 2.231 | 3.737 | 47.277 | win | win | win | win |
| expenses | 8.391 | 8.748 | 8.891 | 10.684 | 53.276 | win | win | win | win |
| http | 6.083 | 6.479 | 6.497 | 6.602 | 48.206 | win | win | win | win |
| http-patch | 6.748 | 7.203 | 7.167 | 7.077 | 48.756 | win | win | win | win |
| tcp | 2.134 | 2.627 | 2.453 | 2.387 | 45.718 | win | win | inconclusive | win |
| fanout | 4.655 | 6.727 | 5.739 | 4.229 | 49.816 | win | win | inconclusive | win |

Vela vs Blood and Rust · 20 won · 0 lost · 0 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.393 | 3.860 | 6.016 | 3.948 | 51.976 | win | win | win | win |
| ledger | 2.975 | 3.560 | 3.587 | 3.357 | 73.611 | win | win | win | win |
| manifest | 2.215 | 2.755 | 2.926 | 10.395 | 48.938 | win | win | win | win |
| balance | 8.827 | 9.523 | 9.412 | 9.274 | 52.465 | win | win | win | win |
| tokens | 1.875 | 2.107 | 2.159 | 3.623 | 47.014 | win | win | win | win |
| expenses | 8.145 | 8.418 | 8.639 | 10.365 | 52.005 | win | win | win | win |
| http | 5.850 | 6.258 | 6.156 | 6.267 | 47.171 | win | win | win | win |
| http-patch | 6.476 | 6.767 | 6.913 | 6.939 | 48.003 | win | win | win | win |
| tcp | 2.243 | 2.816 | 2.650 | 2.483 | 47.147 | win | win | win | win |
| fanout | 4.010 | 6.712 | 5.556 | 4.238 | 54.463 | win | win | inconclusive | win |

Vela vs Blood and Rust · 20 won · 0 lost · 0 inconclusive

Vela won all 20 comparisons in both runs.

Vela had lower median CPU time than both rivals on 10 of 10 apps in both runs. The strict comparison also requires a sufficient margin and consistent paired results.

### Concurrent downloads · CPU and elapsed milliseconds

| Run | Vela CPU | Vela elapsed | Blood CPU | Blood elapsed | Rust CPU | Rust elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline run 1 | 4.546 | 12.615 | 6.686 | 13.755 | 5.609 | 13.743 |
| Baseline run 2 | 4.564 | 12.515 | 6.712 | 13.744 | 5.660 | 13.803 |
| Current run 1 | 4.655 | 12.921 | 6.727 | 14.047 | 5.739 | 14.161 |
| Current run 2 | 4.010 | 8.771 | 6.712 | 12.619 | 5.556 | 10.581 |

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 73.419 | 89.078 | 87.679 | win | win | 138.046 | 149.736 | 154.393 |
| [pool · 4 / 4](pool.json) | 99.249 | 123.007 | 122.347 | win | win | 103.257 | 105.813 | 109.315 |
| [web-repeat · 1 / 1](web-repeat.json) | 73.730 | 89.702 | 89.330 | win | win | 138.745 | 157.326 | 155.379 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 121.490 | 137.701 | 148.508 | win | win | 97.099 | 101.633 | 100.107 |

Vela won all 4 comparisons in both runs.

### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 1.970 | 3.368 | 356.048 | 165352 |
| web · 1 | Blood | 2.050 | 3.486 | 636.739 | 473112 |
| web · 1 | Rust | 2.426 | 3.841 | 414.446 | 1517768 |
| pool · 4 | Vela | 7.984 | 12.981 | 354.840 | 165352 |
| pool · 4 | Blood | 8.227 | 13.449 | 616.922 | 473112 |
| pool · 4 | Rust | 9.982 | 15.110 | 423.553 | 1517768 |
| web-repeat · 1 | Vela | 2.117 | 3.520 | 371.976 | 165352 |
| web-repeat · 1 | Blood | 2.266 | 3.685 | 849.492 | 473112 |
| web-repeat · 1 | Rust | 2.513 | 3.908 | 569.486 | 1517768 |
| pool-repeat · 4 | Vela | 9.320 | 15.296 | 374.297 | 165352 |
| pool-repeat · 4 | Blood | 9.378 | 15.505 | 651.591 | 473112 |
| pool-repeat · 4 | Rust | 11.505 | 17.735 | 431.456 | 1517768 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

### Paired Vela notebook servers

The [server runner](../../web_versions.py) alternated the baseline and current worker builds in 40 balanced pairs per configuration. Each worker warmed up on four requests. Each measured batch served 64 new connections. The [raw observations](web-versions.json) include per-process CPU readings and assembly digests. The [longer recheck](web-recheck.json) used 160 new pairs and an independent seed. The two comparisons used matching assembly and linked binary digests for each version. These are diagnostic comparisons. The repeated three-language results and all losses stay in the table above.

| Workers | Pairs | Baseline CPU µs/request | Current CPU µs/request | CPU change | Current faster on CPU | Baseline wall µs/request | Current wall µs/request | Wall change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 40 | 73.403 | 72.985 | -0.57% | 21 | 134.733 | 135.799 | +0.79% |
| 4 | 40 | 105.057 | 106.598 | +1.47% | 19 | 68.463 | 66.300 | -3.16% |
| 1 | 160 | 69.832 | 69.055 | -1.11% | 100 | 151.132 | 150.075 | -0.70% |
| 4 | 160 | 110.733 | 109.580 | -1.04% | 92 | 98.520 | 95.422 | -3.15% |

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **38 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `nbody`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 38, equal on 0 and higher on 3.
- Against Rust the Vela median was lower on 39, equal on 0 and higher on 2.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **39 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `nbody`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `zstd_decompress`, `sha256_16mb`.

- Against Blood the Vela median was lower on 39, equal on 0 and higher on 2.
- Against Rust the Vela median was lower on 40, equal on 0 and higher on 1.

Vela had the lowest median in both runs on `vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `nbody`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

The table ranks up to five workloads by extra time per call relative to the faster rival in the repeat. Input sizes differ, so the list prioritizes time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `blake3_16mb` | 7.807 | Blood | 5.542 | 2.265 |
| `service_dispatch` | 6.184 | Blood | 6.152 | 0.032 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.291 | 0.384 | 0.388 | 0.294 | 0.399 | 0.394 |
| `bytes_eq` | 0.151 | 0.152 | 0.158 | 0.152 | 0.162 | 0.156 |
| `str_split_lines` | 0.311 | 0.860 | 0.878 | 0.314 | 0.898 | 0.905 |
| `u64_to_str` | 12.676 | 20.962 | 27.434 | 14.226 | 24.869 | 31.549 |
| `str_to_u64` | 0.628 | 1.002 | 2.389 | 0.695 | 1.119 | 2.834 |
| `hex_encode` | 0.099 | 0.138 | 0.139 | 0.118 | 0.162 | 0.159 |
| `hex_decode` | 0.219 | 0.294 | 0.944 | 0.242 | 0.340 | 1.129 |
| `json_parse` | 1.238 | 2.066 | 7.293 | 1.559 | 2.530 | 8.627 |
| `blake3_16mb` | 7.548 | 5.039 | 7.454 | 7.807 | 5.542 | 8.146 |
| `arena_alloc_20k` | 0.327 | 0.344 | 0.364 | 0.329 | 0.344 | 0.361 |
| `interner_100k` | 0.713 | 0.860 | 2.735 | 0.713 | 0.840 | 2.790 |
| `bitset_and` | 0.022 | 0.057 | 0.048 | 0.023 | 0.060 | 0.048 |
| `map_u64_lookup` | 0.068 | 0.363 | 0.453 | 0.073 | 0.390 | 0.548 |
| `map_str_insert` | 2.190 | 2.568 | 4.359 | 2.354 | 2.806 | 4.639 |
| `diff_10k` | 1.060 | 2.388 | 2.123 | 1.184 | 2.521 | 2.266 |
| `str_push` | 0.074 | 0.586 | 0.398 | 0.076 | 0.583 | 0.403 |
| `map_count_words` | 5.848 | 7.415 | 9.083 | 6.288 | 7.942 | 8.893 |
| `vec_sort_str` | 0.936 | 2.177 | 2.050 | 0.930 | 2.174 | 2.088 |
| `str_join` | 12.613 | 13.052 | 16.487 | 12.642 | 13.171 | 15.651 |
| `vec_sort_u64` | 0.628 | 0.736 | 2.053 | 0.624 | 0.719 | 2.045 |
| `bytes_push` | 0.132 | 1.247 | 1.383 | 0.129 | 1.326 | 1.393 |
| `map_insert_u64` | 10.524 | 16.408 | 48.333 | 10.628 | 16.585 | 48.322 |
| `vec_index_write` | 0.0015 | 1.129 | 1.008 | 0.0015 | 1.132 | 1.014 |
| `vec_push_pop` | 0.637 | 2.661 | 4.846 | 0.721 | 2.800 | 4.951 |
| `vec_push` | 0.267 | 1.548 | 3.428 | 0.266 | 1.553 | 3.499 |
| `heapsort` | 56.544 | 66.017 | 62.780 | 56.328 | 63.715 | 62.366 |
| `nbody` | 39.625 | 70.452 | 40.028 | 39.466 | 70.550 | 40.001 |
| `particles` | 22.469 | 99.675 | 53.408 | 22.532 | 99.382 | 53.305 |
| `hashmap` | 3.351 | 3.735 | 3.922 | 3.487 | 4.372 | 4.364 |
| `ast_enum_fold` | 2.811 | 3.016 | 2.966 | 2.815 | 3.057 | 2.948 |
| `closure_hof_chain` | 0.512 | 0.766 | 0.761 | 0.511 | 0.759 | 0.765 |
| `fails_propagate` | 1.415 | 1.976 | 2.244 | 1.403 | 1.973 | 2.213 |
| `service_dispatch` | 6.165 | 6.157 | 6.125 | 6.184 | 6.152 | 6.163 |
| `alloc_churn_mixed` | 15.229 | 18.671 | 21.666 | 15.293 | 18.462 | 22.147 |
| `nested_map_vec_mut` | 4.503 | 5.421 | 5.263 | 4.660 | 5.272 | 5.196 |
| `bytes_find_any` | 9.339 | 34.796 | 10.269 | 8.905 | 33.772 | 9.903 |
| `utf8_validate_16mb` | 0.701 | 0.918 | 1.260 | 0.686 | 0.892 | 1.227 |
| `f64_parse_and_fmt` | 2.992 | 3.269 | 4.228 | 2.957 | 3.206 | 4.021 |
| `wire_varint_codec` | 7.339 | 8.717 | 9.858 | 7.115 | 8.464 | 9.628 |
| `zstd_decompress` | 2.654 | 2.626 | 3.445 | 2.520 | 2.529 | 3.125 |
| `sha256_16mb` | 5.639 | 6.722 | 6.728 | 5.631 | 6.603 | 6.572 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The hash table stores one-based indices in a zero-initialized array. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters cover floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.290 | 0.352 | 0.367 | 0.354 | 10.289 | win | win |
| u64_to_str | 11.589 | 19.877 | 107.978 | 75.156 | 212.520 | win | win |
| vec_index_write | 0.00142 | 1.006 | 1.012 | 1.008 | 7.236 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.291 | 0.371 | 0.371 | 0.370 | 11.150 | win | win |
| u64_to_str | 11.823 | 19.954 | 108.360 | 75.731 | 214.303 | win | win |
| vec_index_write | 0.00142 | 1.019 | 1.030 | 1.016 | 7.271 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.155 | 2.083 | 2.087 | 2.056 | 18.273 | win | win |
| lcg | 0.065 | 4.165 | 4.128 | 4.125 | 8.930 | win | win |
| remainder | 3.403 | 4.157 | 4.135 | 4.117 | 4.162 | win | win |
| hailstone | 1.643 | 2.066 | 2.066 | 2.068 | 6.750 | win | win |
| strings | 0.672 | 1.178 | 3.312 | 2.319 | 1.663 | win | win |
| structs | 3.106 | 3.872 | 3.874 | 3.854 | 29.198 | win | win |
| heap | 0.798 | 2.106 | 2.126 | 2.103 | 30.797 | win | win |
| modules | 0.023 | 0.781 | 0.773 | 0.765 | 16.771 | win | win |
| signed | 1.188 | 1.614 | 1.333 | 1.595 | 9.297 | win | win |
| smooth | 1.629 | 2.083 | 2.081 | 1.535 | 7.500 | win | win |
| window | 1.247 | 2.119 | 2.113 | 2.109 | 15.987 | win | win |
| counts | 0.688 | 1.219 | 1.988 | 2.372 | 2.220 | win | win |
| packets | 0.296 | 1.176 | 1.164 | 1.148 | 19.082 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.153 | 2.048 | 2.042 | win | win |
| lcg | 0.064 | 4.093 | 4.081 | win | win |
| remainder | 3.341 | 4.086 | 4.088 | win | win |
| hailstone | 1.615 | 2.060 | 2.056 | win | win |
| strings | 0.655 | 1.153 | 3.030 | win | win |
| structs | 3.074 | 3.833 | 3.831 | win | win |
| heap | 0.755 | 2.081 | 2.099 | win | win |
| modules | 0.022 | 0.769 | 0.766 | win | win |
| signed | 1.172 | 1.578 | 1.314 | win | win |
| smooth | 1.587 | 2.028 | 2.030 | win | win |
| window | 1.189 | 2.101 | 2.093 | win | win |
| counts | 0.648 | 1.194 | 1.950 | win | win |
| packets | 0.301 | 1.163 | 1.158 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Vela won all 26 comparisons in both runs.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 6.309 | 7.984 | 2.51 |
| cold | tokscale | 48.453 | 145.310 | 19.15 |
| warm | vela | 6.089 | 7.623 | 2.48 |
| warm | tokscale | 38.328 | 16.798 | 17.79 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.

## 30,000-row token exports

This supplemental run keeps the CPU correction for all six CLI apps. The same synthetic model export and independent price oracle were used in every language. CPU medians are in milliseconds. The Vela binary hashes matched the corresponding builds in the ten-app comparison. The larger fixture does not affect the ten-app score.

[large-tokens.json](large-tokens.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| tokens-large | 4.859 | 6.883 | 8.500 | 44.984 | 74.719 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 0 inconclusive

[large-tokens-repeat.json](large-tokens-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| tokens-large | 4.752 | 6.855 | 8.472 | 44.794 | 74.880 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 0 inconclusive

In [40 paired launches](large-versions.json), median CPU time went from 4.744 to 4.683 ms (-1.28%). The new Vela build used less CPU in 21 pairs.

## Controlled layouts and new stream sizes

The [extra runner](../../bulk.py) uses the same five programs over four inputs outside the standard ten-app comparison. The first two cases import the same shuffled 4,507 receipts and 100 updates into empty, initialized databases with a common page size. The other cases transfer a fresh random stream of 128 KiB plus 17 bytes or 12 MiB plus 73 bytes. The socket implementations remain different. CPU times include launching the program and are in milliseconds. Each case uses 30 balanced rounds and a two-sided sign test with a 0.05/16 threshold.

[bulk.json](bulk.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| expenses-4096 | 13.781 | 14.033 | 14.318 | 17.340 | 59.090 | inconclusive | win | win | win |
| expenses-16384 | 13.613 | 13.890 | 14.232 | 17.642 | 59.889 | inconclusive | win | win | win |
| tcp-131089 | 1.995 | 2.225 | 2.175 | 1.958 | 46.534 | win | inconclusive | inconclusive | win |
| tcp-12582985 | 3.251 | 4.268 | 3.959 | 3.913 | 52.021 | win | win | win | win |

Vela vs Blood and Rust · 5 won · 0 lost · 3 inconclusive

[bulk-repeat.json](bulk-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| expenses-4096 | 14.373 | 14.841 | 14.950 | 18.375 | 62.755 | inconclusive | win | win | win |
| expenses-16384 | 14.200 | 14.608 | 14.825 | 18.339 | 61.459 | inconclusive | inconclusive | win | win |
| tcp-131089 | 1.976 | 2.312 | 2.206 | 1.976 | 46.575 | win | inconclusive | inconclusive | win |
| tcp-12582985 | 3.383 | 4.358 | 4.207 | 4.118 | 55.116 | win | win | win | win |

Vela vs Blood and Rust · 4 won · 0 lost · 4 inconclusive

### Wall time on the additional inputs · milliseconds

| Run | Workload | Vela | Blood | Rust | C | PHP |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | expenses-4096 | 16.480 | 16.730 | 17.007 | 20.221 | 63.607 |
| 1 | expenses-16384 | 16.460 | 16.875 | 17.069 | 20.441 | 64.609 |
| 1 | tcp-131089 | 4.002 | 4.179 | 4.095 | 3.932 | 51.488 |
| 1 | tcp-12582985 | 7.415 | 7.598 | 7.800 | 7.310 | 57.445 |
| 2 | expenses-4096 | 17.378 | 17.632 | 17.728 | 21.242 | 67.748 |
| 2 | expenses-16384 | 17.049 | 17.731 | 17.512 | 21.198 | 66.084 |
| 2 | tcp-131089 | 3.969 | 4.265 | 4.205 | 3.894 | 51.272 |
| 2 | tcp-12582985 | 7.555 | 7.955 | 8.064 | 7.884 | 60.554 |
