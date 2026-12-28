# Vela 0.6 development results

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**The strict performance gate failed.** Vela won 10 of 20 application comparisons twice. All 41 official Blood checksums matched in both runs. Vela had the lowest elapsed time on 35 workloads in the first run, 37 in the repeat and 35 in both.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 11 | 0 | 9 |
| Apps including HTTP and TCP | 2 | 15 | 0 | 5 |
| Notebook server | 1 | 0 | 0 | 4 |
| Notebook server | 2 | 0 | 0 | 4 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 21 | 0 | 5 |
| Vela kernels | 2 | 21 | 0 | 5 |

Two [additional passes](#four-complete-passes) tested repeatability. Vela led on 33 workloads across all four passes. Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md). Run `python3 bench/audit.py bench/results/v0.6` from the repository root to replay the paired comparisons and full workload medians.

## Build and verification

The [first development build](../v0.6-preview/README.md) could reject valid JSON when the space after a colon changed from one row to the next. The corrected build consumes any following JSON whitespace after a cached prefix. Both ARM64 targets passed the added cases for valid whitespace, malformed values and offset positions. The main tables use two fresh runs with the correction. The four-pass table adds two independent checks. The earlier samples are preserved separately.

The compiler rebuilt its Vela scanner on macOS and in a Debian ARM64 guest. Each scanner passed 19,948 comparisons. Both compilers produced identical assembly for the scanner, Islands, Tokens and the 41-workload program on each target. The remaining compiler is written in Rust and assembly.

The Linux HTTP tests caught a server exit during HTTP/2 shutdown when a TLS peer disconnected. The transport now uses the Linux socket write path that suppresses SIGPIPE per send. The full guest integration suite passed, as did 12 repetitions of the failing parallel-handler test. The guest linked a cross-built concurrent transport. Linux includes the portable and concurrent notebooks. The full account and deployment starter still uses macOS frameworks.

## Reusable process workers

The [Vela-only jobs comparison](../../jobs/README.md) runs 128 short text transformations with a limit of four workers. Across 25 randomized pairs, fresh processes took **77.435 ms** and the reusable pool took **8.102 ms** in median elapsed time. The pool was faster in 24 pairs. This measures small jobs in fresh launches. It does not compare the pool with Blood or Rust. [All pairs](jobs.json).

## What 0.6 changes

- The compiler uses ARM64 bit-field extraction and scaled addressing for eligible expressions. The AST evaluator handles literal children directly. A differential test checks the resulting tree operations against a separate scalar reference.
- The hash table stores indices into the original input. This halves its storage, while retaining full key comparisons, insertion order, hash, capacity and probe order. Every lookup is folded in the original sequence.
- The string dictionary checksum processes four- to eight-byte keys with an unrolled loop. All other lengths use normal byte iteration. Every eighth key is still looked up, with an extra presence check for zero. An independent test covers empty keys, UTF-8, wrapping and both sides of the short-key range.
- The JSON reader can match an exact separator and key together for a repeated row. It checks every value. SQLite checks the first and last eight bytes of short fields with overlapping vector loads before choosing the direct copy path. Ordinary parsing and escaping remain available.
- [Fanout](../../../apps/vela-fanout/README.md) requests larger socket queues and fewer wakeups. This can trade elapsed time for less CPU work. The single-stream client uses standard settings. All payloads and checksum checks stay the same.
- [Bootstrap](../../../docs/bootstrap.md) verifies a second compiler using the Vela scanner. Measurements use the normal driver. [Linux ARM64](../../../docs/linux.md) has separate native correctness checks. The measured binaries ran on Apple Silicon.

### What the trials ruled out

The AST change removes recursive calls on literal children. The hash table still checks full keys in the original input. Issuing extra hash probes in batches cost more than keeping a single index per slot. The retained version uses sequential lookup order. All changes to the Vela ports are separate from the untouched Blood and Rust programs.

Changing the order of arithmetic in service dispatch and trying different UTF-8 batch sizes did not show a reliable improvement. Neither path received a new specialized implementation. N-body still needs a way to keep vector registers live between loop iterations without reordering checks. No hand-coded n-body path is in the compiler. Trials with different compiler flags for the existing BLAKE3 and zstd libraries failed to close the gap, so their original builds remain in place. The byte equality trials also found that reverse scans and explicit prefetching slowed down the existing forward scan. Small changes in these medians can reflect run variability.

### Wire codec follow-up

The same 250,000 records were allocated, encoded and decoded in each invocation. The [wire test](../../upstream/full/test_wire.py) checks payload bytes independently of the official checksum.

| Run | Vela ms | Blood ms | Rust ms | Vela vs faster rival |
| --- | ---: | ---: | ---: | ---: |
| 0.5 run 1 | 6.982 | 8.327 | 9.501 | -16.2% |
| 0.5 run 2 | 6.868 | 8.198 | 9.291 | -16.2% |
| 0.6 run 1 | 7.397 | 8.624 | 9.801 | -14.2% |
| 0.6 run 2 | 7.364 | 8.720 | 9.820 | -15.5% |

The mean of the two Vela wire medians was 6.925 ms in 0.5 and 7.381 ms in 0.6 (+6.6%). These measurements came from separate sessions.

The decimal formatter was **fmt 12.2.1**. Both runs used the same compiler and adapter sources.

- Lower than Blood in both elapsed-time runs on 37 of 41 workloads.
- Lower than Rust in both elapsed-time runs on 36 of 41 workloads.
- Still missing a repeated lead over both rivals on `vec_sum_i64`, `blake3_16mb`, `map_str_insert`, `nbody`, `service_dispatch`, `zstd_decompress`.

### Close elapsed-time results

These rows were within 3% of the faster rival in at least one run. A negative percentage favors Vela. The official workload table uses elapsed time, so small leads contribute to the count of lowest medians but do not establish strict CPU wins.

| Workload | First run | Repeat |
| --- | ---: | ---: |
| `arena_alloc_20k` | -0.326% | -4.720% |
| `service_dispatch` | +0.058% | +0.543% |
| `utf8_validate_16mb` | -0.005% | -1.864% |

## What changed since the previous 0.5 run

The [previous results](../v0.5-wire/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 34 workloads previously and 35 here. Repeated application wins changed from 13 to 10 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — `ast_enum_fold`, `hashmap`, `utf8_validate_16mb`.
- Previous leads that did not repeat — `map_str_insert`, `vec_sum_i64`.
- Gained repeated application wins — `fanout` vs Blood, `fanout` vs Rust.
- Lost repeated application wins — `balance` vs Rust, `http` vs Rust, `http-patch` vs Blood, `http-patch` vs Rust, `tokens` vs Rust.

### Previously unfinished workloads

A lead requires lower elapsed-time medians than both rivals in both sessions of the current comparison. Each difference below is relative to that run’s faster rival. Negative values favor Vela. This table includes every workload where the previous comparison lacked a repeated lead.

| Workload | First run | Repeat | Led both times |
| --- | ---: | ---: | --- |
| `blake3_16mb` | +43.58% | +48.92% | no |
| `nbody` | +23.10% | +22.61% | no |
| `hashmap` | -7.13% | -11.00% | yes |
| `ast_enum_fold` | -8.94% | -7.88% | yes |
| `service_dispatch` | +0.06% | +0.54% | no |
| `utf8_validate_16mb` | -0.005% | -1.86% | yes |
| `zstd_decompress` | +20.75% | +25.96% | no |

Vela gained a repeated lead on three of the seven previously unfinished rows. Two of the previous 34 repeated leads did not carry over.

### Four complete passes

Background activity was unusually high during part of the first elapsed-time pass. For example, Vela's six vector sum process medians ranged from 0.360 to 0.772 ms. Two further passes with the same build and all six language orders check how sensitive the first pair was to timing variation. No sample was removed. These additional runs have no effect on the first pair's tally or on the strict CPU verdicts.

Vela led on **33 of 41 workloads in all four passes**. It led on 35, 37, 35 and 36 rows respectively. It led on 35 rows in both additional passes. Of the seven incomplete rows from 0.5, the ones with a lead in all four passes were `ast_enum_fold`, `hashmap`.

Each percentage compares Vela's elapsed time with the faster of Blood and Rust in that pass. Negative values favor Vela. Even a very small margin affects the count. The dashboard and raw reports contain all three timings.

| Workload | Leads | [First](full.json) | [Repeat](full-repeat.json) | [Third](full-3.json) | [Fourth](full-4.json) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `blake3_16mb` | 0/4 | +43.579% | +48.924% | +54.761% | +46.681% |
| `zstd_decompress` | 0/4 | +20.754% | +25.962% | +27.982% | +21.575% |
| `nbody` | 0/4 | +23.096% | +22.611% | +22.303% | +22.587% |
| `service_dispatch` | 0/4 | +0.058% | +0.543% | +0.260% | +0.172% |
| `bytes_eq` | 2/4 | -8.742% | -3.437% | +0.160% | +1.290% |
| `utf8_validate_16mb` | 3/4 | -0.005% | -1.864% | +0.168% | -1.828% |
| `map_str_insert` | 3/4 | +5.764% | -6.532% | -3.789% | -2.893% |
| `vec_sum_i64` | 3/4 | +14.208% | -24.570% | -33.858% | -30.322% |
| `str_join` | 4/4 | -23.657% | -5.110% | -3.280% | -2.919% |
| `arena_alloc_20k` | 4/4 | -0.326% | -4.720% | -6.087% | -5.115% |
| `ast_enum_fold` | 4/4 | -8.944% | -7.878% | -6.974% | -7.511% |
| `f64_parse_and_fmt` | 4/4 | -7.370% | -6.140% | -9.184% | -8.222% |
| `bytes_find_any` | 4/4 | -10.414% | -9.116% | -8.696% | -9.008% |
| `heapsort` | 4/4 | -9.603% | -8.791% | -0.786% | -13.151% |
| `hashmap` | 4/4 | -7.127% | -11.005% | -8.529% | -15.004% |
| `nested_map_vec_mut` | 4/4 | -10.529% | -10.150% | -13.015% | -12.434% |
| `vec_sort_u64` | 4/4 | -17.369% | -13.651% | -15.248% | -12.475% |
| `wire_varint_codec` | 4/4 | -14.232% | -15.550% | -14.396% | -15.150% |
| `sha256_16mb` | 4/4 | -18.584% | -14.731% | -12.240% | -15.634% |
| `interner_100k` | 4/4 | -20.308% | -14.237% | -17.191% | -11.151% |
| `alloc_churn_mixed` | 4/4 | -17.786% | -15.565% | -16.761% | -18.051% |
| `map_count_words` | 4/4 | -23.036% | -21.092% | -21.487% | -18.581% |
| `hex_decode` | 4/4 | -22.122% | -23.179% | -22.574% | -26.061% |
| `hex_encode` | 4/4 | -27.080% | -30.341% | -28.504% | -28.307% |
| `fails_propagate` | 4/4 | -30.336% | -30.587% | -29.580% | -26.073% |
| `closure_hof_chain` | 4/4 | -33.206% | -34.657% | -32.488% | -34.628% |
| `map_insert_u64` | 4/4 | -37.197% | -33.808% | -34.205% | -35.328% |
| `str_to_u64` | 4/4 | -34.964% | -37.997% | -36.416% | -37.159% |
| `json_parse` | 4/4 | -44.676% | -37.925% | -38.387% | -42.639% |
| `u64_to_str` | 4/4 | -38.070% | -42.758% | -40.091% | -41.600% |
| `diff_10k` | 4/4 | -48.887% | -48.800% | -49.144% | -50.819% |
| `bitset_and` | 4/4 | -59.708% | -53.138% | -52.274% | -53.812% |
| `vec_sort_str` | 4/4 | -58.366% | -56.252% | -57.756% | -56.269% |
| `particles` | 4/4 | -59.759% | -57.971% | -57.930% | -58.391% |
| `str_split_lines` | 4/4 | -69.315% | -69.837% | -63.955% | -69.296% |
| `vec_push_pop` | 4/4 | -74.537% | -74.704% | -73.611% | -71.323% |
| `map_u64_lookup` | 4/4 | -81.674% | -81.772% | -81.454% | -81.076% |
| `str_push` | 4/4 | -83.073% | -81.756% | -80.684% | -81.498% |
| `vec_push` | 4/4 | -81.657% | -83.930% | -84.312% | -82.889% |
| `bytes_push` | 4/4 | -91.051% | -89.755% | -88.486% | -90.630% |
| `vec_index_write` | 4/4 | -99.854% | -99.850% | -99.852% | -99.853% |

## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

| Workload | Rival | First run | Repeat |
| --- | --- | --- | --- |
| `balance` | Rust | -4.48% · 23/30 · pairs | -6.63% · 26/30 · win |
| `tokens` | Blood | -14.25% · 19/30 · pairs | -4.14% · 18/30 · pairs |
| `tokens` | Rust | -16.12% · 24/30 · win | -9.58% · 17/30 · pairs |
| `expenses` | Blood | -2.22% · 22/30 · margin + pairs | +0.72% · 15/30 · margin + pairs |
| `expenses` | Rust | -2.11% · 23/30 · margin + pairs | -2.56% · 21/30 · margin + pairs |
| `http` | Rust | -5.31% · 22/30 · pairs | -5.96% · 24/30 · win |
| `http-patch` | Blood | -5.99% · 21/30 · pairs | -6.64% · 27/30 · win |
| `http-patch` | Rust | -3.55% · 21/30 · pairs | -5.86% · 26/30 · win |
| `tcp` | Blood | -6.61% · 17/30 · pairs | -10.72% · 25/30 · win |
| `tcp` | Rust | -5.35% · 19/30 · pairs | -7.72% · 22/30 · pairs |
| `web_notes` | Blood | -2.26% · 16/24 · margin + pairs | +2.24% · 8/24 · margin + pairs |
| `web_notes` | Rust | +2.57% · 11/24 · margin + pairs | -1.50% · 13/24 · margin + pairs |
| `web_notes_4` | Blood | +3.15% · 12/24 · margin + pairs | -0.94% · 13/24 · margin + pairs |
| `web_notes_4` | Rust | +4.94% · 12/24 · margin + pairs | +1.81% · 8/24 · margin + pairs |
| `signed` | Rust | +3.73% · 8/24 · margin + pairs | +0.75% · 6/24 · margin + pairs |
| `smooth` | Blood | +1.25% · 9/24 · margin + pairs | +0.96% · 4/24 · margin + pairs |
| `smooth` | Rust | +2.13% · 7/24 · margin + pairs | +2.17% · 4/24 · margin + pairs |
| `window` | Blood | +0.74% · 8/24 · margin + pairs | -0.56% · 12/24 · margin + pairs |
| `window` | Rust | +0.11% · 13/24 · margin + pairs | +0.41% · 12/24 · margin + pairs |

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 2.364 | 3.000 | +26.9% | 57.282 | 70.553 | 35,272 | 35,272 |
| ledger | 2.930 | 3.534 | +20.6% | 58.187 | 76.554 | 35,352 | 35,352 |
| manifest | 2.016 | 2.445 | +21.3% | 69.047 | 81.236 | 53,832 | 53,832 |
| balance | 8.688 | 9.668 | +11.3% | 57.996 | 76.370 | 36,504 | 36,504 |
| tokens | 1.510 | 2.214 | +46.6% | 83.987 | 87.632 | 70,968 | 70,968 |
| expenses | 9.697 | 11.174 | +15.2% | 102.644 | 160.465 | 90,504 | 90,504 |
| http | 5.931 | 6.935 | +16.9% | 57.997 | 66.966 | 35,688 | 35,688 |
| http-patch | 6.207 | 8.129 | +31.0% | 60.135 | 77.386 | 73,288 | 73,288 |
| tcp | 2.331 | 2.828 | +21.3% | 60.823 | 72.972 | 53,288 | 53,288 |
| fanout | 4.681 | 3.925 | -16.1% | 60.550 | 70.436 | 70,888 | 71,064 |

The Tokens export app parses ordinary cost fields directly from validated JSON offsets. Decimal values with exponents or longer fractions still go through the general exact conversion. Tests cover half-up rounding, large inputs and malformed data. The separate offline discovery test below uses an isolated synthetic home. Competitor implementations and timed inputs are unchanged.

### Paired Vela builds

Host conditions may differ between the 0.5 and 0.6 sessions above. To check for regressions, the [paired runner](../../versions.py) rebuilt both versions and interleaved them on identical fixtures. It recorded [40 pairs per app](versions.json) after warming up each build once. Each version went first in 20 pairs. The runner verified every answer and checked the SQLite rows after every import.

Vela 0.6 had lower median CPU time on 4 of 10 apps. Of the 10 differences, 9 were inconclusive under the 3% margin and the corrected paired sign test. The four-stream download client was the only clear improvement, using 6.89% less median CPU time and finishing with less CPU time in 30 of 40 pairs. The two versions produced identical executables for 4 apps. Their timing changes illustrate the variation across launches. The repeated wins over Blood and Rust measure a different comparison.

| App | 0.5 CPU ms | 0.6 CPU ms | Change | 0.6 faster | Same binary | 0.6 vs 0.5 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 2.904 | 2.868 | -1.22% | 23/40 | yes | inconclusive |
| ledger | 3.402 | 3.357 | -1.35% | 20/40 | yes | inconclusive |
| manifest | 2.391 | 2.546 | +6.46% | 18/40 | no | inconclusive |
| balance | 9.322 | 9.281 | -0.43% | 23/40 | no | inconclusive |
| tokens | 1.986 | 2.081 | +4.76% | 21/40 | no | inconclusive |
| expenses | 10.742 | 10.772 | +0.28% | 17/40 | no | inconclusive |
| http | 6.692 | 6.710 | +0.28% | 24/40 | yes | inconclusive |
| http-patch | 7.218 | 7.259 | +0.56% | 18/40 | yes | inconclusive |
| tcp | 2.717 | 2.781 | +2.36% | 21/40 | no | inconclusive |
| fanout | 4.005 | 3.729 | -6.89% | 30/40 | no | win |

### Paired Vela workloads

For a closer look at the wire codec and three modified ports, the 0.5 and 0.6 drivers regenerated the full programs from their respective checkouts. Both assembly digests matched their recorded full-suite reports. Both binaries linked the same native objects. Thirty pairs ran per workload, with 15 launches of each version first in shuffled order. Every process checked its result and returned the median elapsed time of five calls. These are [diagnostic samples](paired-ports.json), separate from the comparison with Blood and Rust.

| Workload | 0.5 ms | 0.6 ms | Change | 0.6 faster |
| --- | ---: | ---: | ---: | ---: |
| `wire_varint_codec` | 7.121 | 7.106 | -0.20% | 20/30 |
| `ast_enum_fold` | 3.149 | 2.752 | -12.61% | 30/30 |
| `hashmap` | 4.018 | 3.456 | -13.98% | 26/30 |
| `map_str_insert` | 2.651 | 2.513 | -5.21% | 23/30 |

The wire medians differed by 0.2% when measured side by side. This paired run did not reproduce the 6.6% increase between sessions. The wire encoder, decoder and timed wrapper emitted the same instructions in both builds after normalizing local label numbers. This comparison still includes allocation and native helpers. The fixture generator runs before the timed region.

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `ast_enum_fold` | 3.016 | 2.784 | -7.7% | yes |
| `str_push` | 0.073 | 0.073 | -0.4% | yes |
| `vec_index_write` | 0.0015 | 0.00154 | +2.8% | yes |
| `bitset_and` | 0.022 | 0.023 | +0.2% | yes |
| `closure_hof_chain` | 0.503 | 0.505 | +0.4% | yes |
| `hex_encode` | 0.097 | 0.101 | +4.5% | yes |
| `bytes_push` | 0.127 | 0.133 | +4.2% | yes |
| `arena_alloc_20k` | 0.327 | 0.332 | +1.7% | yes |
| `map_u64_lookup` | 0.067 | 0.073 | +9.1% | yes |
| `hex_decode` | 0.219 | 0.227 | +3.9% | yes |
| `str_split_lines` | 0.285 | 0.296 | +3.9% | yes |
| `utf8_validate_16mb` | 0.870 | 0.884 | +1.6% | yes |
| `interner_100k` | 0.704 | 0.722 | +2.6% | yes |
| `bytes_eq` | 0.146 | 0.165 | +13.0% | yes |
| `fails_propagate` | 1.380 | 1.403 | +1.6% | yes |
| `vec_sort_u64` | 0.618 | 0.642 | +3.9% | yes |
| `vec_sort_str` | 0.913 | 0.940 | +3.0% | yes |
| `str_to_u64` | 0.614 | 0.642 | +4.6% | yes |
| `vec_push` | 0.261 | 0.303 | +16.2% | yes |
| `vec_push_pop` | 0.695 | 0.744 | +7.0% | yes |
| `diff_10k` | 1.087 | 1.179 | +8.4% | yes |
| `vec_sum_i64` | 0.290 | 0.395 | +36.3% | no |
| `json_parse` | 1.213 | 1.336 | +10.1% | yes |
| `service_dispatch` | 6.075 | 6.204 | +2.1% | no |
| `hashmap` | 3.625 | 3.768 | +3.9% | yes |
| `map_str_insert` | 2.441 | 2.616 | +7.2% | no |
| `f64_parse_and_fmt` | 2.845 | 3.025 | +6.3% | yes |
| `zstd_decompress` | 3.018 | 3.200 | +6.0% | no |
| `sha256_16mb` | 5.439 | 5.666 | +4.2% | yes |
| `bytes_find_any` | 8.720 | 9.101 | +4.4% | yes |
| `blake3_16mb` | 7.266 | 7.695 | +5.9% | no |
| `nested_map_vec_mut` | 4.271 | 4.714 | +10.4% | yes |
| `wire_varint_codec` | 6.925 | 7.381 | +6.6% | yes |
| `alloc_churn_mixed` | 15.021 | 15.541 | +3.5% | yes |
| `map_count_words` | 5.724 | 6.270 | +9.5% | yes |
| `particles` | 22.316 | 22.889 | +2.6% | yes |
| `map_insert_u64` | 10.407 | 12.364 | +18.8% | yes |
| `str_join` | 12.339 | 14.735 | +19.4% | yes |
| `u64_to_str` | 11.646 | 14.665 | +25.9% | yes |
| `nbody` | 49.019 | 52.108 | +6.3% | no |
| `heapsort` | 55.328 | 69.455 | +25.5% | yes |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects six source offsets per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 3.028 | 4.396 | 6.564 | 4.495 | 55.910 | win | win | win | win |
| ledger | 3.533 | 4.050 | 3.986 | 3.878 | 78.757 | win | win | win | win |
| manifest | 2.378 | 2.934 | 3.063 | 10.574 | 50.194 | win | win | win | win |
| balance | 9.236 | 9.716 | 9.669 | 9.523 | 53.211 | win | inconclusive | inconclusive | win |
| tokens | 1.985 | 2.315 | 2.366 | 3.936 | 49.998 | inconclusive | win | win | win |
| expenses | 11.083 | 11.335 | 11.322 | 13.165 | 56.225 | inconclusive | inconclusive | win | win |
| http | 7.096 | 7.625 | 7.495 | 7.605 | 49.572 | win | inconclusive | win | win |
| http-patch | 8.970 | 9.542 | 9.301 | 9.126 | 57.102 | inconclusive | inconclusive | inconclusive | win |
| tcp | 3.016 | 3.229 | 3.187 | 2.993 | 51.807 | inconclusive | inconclusive | inconclusive | win |
| fanout | 4.194 | 6.298 | 5.423 | 4.703 | 58.164 | win | win | inconclusive | win |

Vela vs Blood and Rust · 11 won · 0 lost · 9 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.971 | 4.457 | 6.718 | 4.619 | 57.853 | win | win | win | win |
| ledger | 3.534 | 4.247 | 4.092 | 3.970 | 80.908 | win | win | win | win |
| manifest | 2.511 | 3.142 | 3.273 | 11.081 | 54.410 | win | win | win | win |
| balance | 10.100 | 10.627 | 10.816 | 10.515 | 58.493 | win | win | inconclusive | win |
| tokens | 2.443 | 2.549 | 2.703 | 4.282 | 53.180 | inconclusive | inconclusive | win | win |
| expenses | 11.265 | 11.184 | 11.562 | 13.213 | 56.977 | inconclusive | inconclusive | win | win |
| http | 6.774 | 7.340 | 7.204 | 7.444 | 49.627 | win | win | win | win |
| http-patch | 7.288 | 7.806 | 7.742 | 7.614 | 48.353 | win | win | inconclusive | win |
| tcp | 2.640 | 2.957 | 2.861 | 2.599 | 49.472 | win | inconclusive | inconclusive | win |
| fanout | 3.656 | 5.431 | 4.894 | 4.152 | 55.440 | win | win | inconclusive | win |

Vela vs Blood and Rust · 15 won · 0 lost · 5 inconclusive

Vela won 10 of 20 comparisons twice. The remaining 10 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `manifest`, `balance`, `http`, `fanout`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `fanout`.

Vela had lower median CPU time than both rivals on 9 of 10 apps in both runs. The strict comparison also requires a sufficient margin and consistent paired results.

### Concurrent downloads · CPU and elapsed milliseconds

| Run | Vela CPU | Vela elapsed | Blood CPU | Blood elapsed | Rust CPU | Rust elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.5 run 1 | 5.197 | 11.853 | 5.254 | 8.699 | 5.337 | 12.861 |
| 0.5 run 2 | 4.165 | 8.364 | 5.364 | 8.024 | 5.184 | 12.597 |
| 0.6 run 1 | 4.194 | 8.435 | 6.298 | 8.879 | 5.423 | 8.837 |
| 0.6 run 2 | 3.656 | 7.451 | 5.431 | 8.137 | 4.894 | 7.937 |

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 135.535 | 138.670 | 132.135 | inconclusive | inconclusive | 243.942 | 252.462 | 244.102 |
| [pool · 4 / 4](pool.json) | 168.668 | 163.520 | 160.730 | inconclusive | inconclusive | 101.138 | 104.958 | 102.269 |
| [web-repeat · 1 / 1](web-repeat.json) | 104.682 | 102.392 | 106.278 | inconclusive | inconclusive | 181.388 | 180.084 | 184.523 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 137.044 | 138.350 | 134.602 | inconclusive | inconclusive | 76.543 | 77.085 | 75.922 |

Vela won 0 of 4 comparisons twice. The remaining 4 comparisons had inconclusive or changing verdicts.


### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 2.686 | 4.358 | 352.122 | 147704 |
| web · 1 | Blood | 2.731 | 4.421 | 674.572 | 456008 |
| web · 1 | Rust | 3.173 | 4.855 | 442.067 | 1517224 |
| pool · 4 | Vela | 10.861 | 17.848 | 411.295 | 147704 |
| pool · 4 | Blood | 10.799 | 18.092 | 775.480 | 456008 |
| pool · 4 | Rust | 12.751 | 19.471 | 528.306 | 1517224 |
| web-repeat · 1 | Vela | 2.469 | 4.032 | 344.700 | 147704 |
| web-repeat · 1 | Blood | 2.400 | 3.901 | 636.544 | 456008 |
| web-repeat · 1 | Rust | 2.822 | 4.327 | 435.212 | 1517224 |
| pool-repeat · 4 | Vela | 9.218 | 14.514 | 338.957 | 147704 |
| pool-repeat · 4 | Blood | 9.314 | 14.654 | 624.066 | 456008 |
| pool-repeat · 4 | Rust | 10.916 | 16.503 | 435.514 | 1517224 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **35 of 41** workloads, including library-assisted rows.

`bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 38, equal on 0 and higher on 3.
- Against Rust the Vela median was lower on 38, equal on 0 and higher on 3.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **37 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 38, equal on 0 and higher on 3.
- Against Rust the Vela median was lower on 38, equal on 0 and higher on 3.

Vela had the lowest median in both runs on `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

Up to five workloads are ranked by excess milliseconds per call relative to the faster rival in the repeat. Input sizes differ, so this ordering reflects the time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `nbody` | 51.302 | Rust | 41.841 | 9.461 |
| `blake3_16mb` | 7.691 | Blood | 5.164 | 2.527 |
| `zstd_decompress` | 3.312 | Blood | 2.630 | 0.683 |
| `service_dispatch` | 6.163 | Blood | 6.130 | 0.033 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.504 | 0.564 | 0.441 | 0.286 | 0.425 | 0.379 |
| `bytes_eq` | 0.180 | 0.198 | 0.230 | 0.150 | 0.156 | 0.155 |
| `str_split_lines` | 0.326 | 1.109 | 1.061 | 0.266 | 0.881 | 0.890 |
| `u64_to_str` | 17.244 | 27.844 | 35.723 | 12.087 | 21.115 | 28.348 |
| `str_to_u64` | 0.667 | 1.025 | 2.453 | 0.617 | 0.996 | 2.399 |
| `hex_encode` | 0.104 | 0.142 | 0.145 | 0.099 | 0.142 | 0.143 |
| `hex_decode` | 0.235 | 0.301 | 0.978 | 0.220 | 0.287 | 0.916 |
| `json_parse` | 1.381 | 2.496 | 9.178 | 1.291 | 2.080 | 7.895 |
| `blake3_16mb` | 7.700 | 5.363 | 7.911 | 7.691 | 5.164 | 7.690 |
| `arena_alloc_20k` | 0.338 | 0.339 | 0.370 | 0.327 | 0.343 | 0.357 |
| `interner_100k` | 0.736 | 0.924 | 3.018 | 0.708 | 0.826 | 2.914 |
| `bitset_and` | 0.023 | 0.057 | 0.057 | 0.022 | 0.054 | 0.047 |
| `map_u64_lookup` | 0.080 | 0.437 | 0.591 | 0.066 | 0.362 | 0.447 |
| `map_str_insert` | 2.826 | 2.672 | 4.694 | 2.406 | 2.575 | 4.550 |
| `diff_10k` | 1.274 | 2.725 | 2.493 | 1.084 | 2.339 | 2.118 |
| `str_push` | 0.073 | 0.623 | 0.429 | 0.073 | 0.635 | 0.399 |
| `map_count_words` | 6.469 | 8.405 | 10.122 | 6.071 | 7.694 | 9.026 |
| `vec_sort_str` | 0.950 | 2.285 | 2.283 | 0.930 | 2.162 | 2.125 |
| `str_join` | 16.496 | 21.608 | 28.758 | 12.973 | 13.671 | 17.025 |
| `vec_sort_u64` | 0.663 | 0.802 | 2.421 | 0.621 | 0.720 | 2.042 |
| `bytes_push` | 0.140 | 1.565 | 1.706 | 0.125 | 1.220 | 1.380 |
| `map_insert_u64` | 13.515 | 21.519 | 56.730 | 11.213 | 16.940 | 49.078 |
| `vec_index_write` | 0.00158 | 1.259 | 1.083 | 0.0015 | 1.125 | 1.003 |
| `vec_push_pop` | 0.796 | 3.125 | 5.042 | 0.692 | 2.736 | 4.587 |
| `vec_push` | 0.339 | 1.850 | 3.805 | 0.266 | 1.655 | 3.421 |
| `heapsort` | 74.704 | 87.329 | 82.639 | 64.207 | 70.555 | 70.395 |
| `nbody` | 52.914 | 72.383 | 42.986 | 51.302 | 71.727 | 41.841 |
| `particles` | 22.762 | 100.611 | 56.564 | 23.016 | 101.853 | 54.763 |
| `hashmap` | 3.730 | 4.016 | 4.146 | 3.807 | 4.277 | 4.352 |
| `ast_enum_fold` | 2.717 | 3.013 | 2.984 | 2.851 | 3.095 | 3.120 |
| `closure_hof_chain` | 0.504 | 0.754 | 0.764 | 0.506 | 0.781 | 0.775 |
| `fails_propagate` | 1.402 | 2.013 | 2.509 | 1.403 | 2.021 | 2.435 |
| `service_dispatch` | 6.245 | 6.264 | 6.241 | 6.163 | 6.130 | 6.168 |
| `alloc_churn_mixed` | 15.414 | 18.748 | 22.427 | 15.668 | 18.557 | 22.401 |
| `nested_map_vec_mut` | 4.677 | 5.452 | 5.228 | 4.751 | 5.380 | 5.288 |
| `bytes_find_any` | 9.041 | 34.428 | 10.091 | 9.162 | 35.084 | 10.081 |
| `utf8_validate_16mb` | 0.897 | 0.897 | 1.252 | 0.872 | 0.888 | 1.240 |
| `f64_parse_and_fmt` | 3.059 | 3.302 | 4.073 | 2.991 | 3.187 | 3.972 |
| `wire_varint_codec` | 7.397 | 8.624 | 9.801 | 7.364 | 8.720 | 9.820 |
| `zstd_decompress` | 3.087 | 2.556 | 3.272 | 3.312 | 2.630 | 3.240 |
| `sha256_16mb` | 5.626 | 6.966 | 6.910 | 5.706 | 6.750 | 6.692 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The hash table stores one-based indices in a zero-initialized array. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters still cover byte equality, floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.325 | 0.449 | 0.456 | 0.457 | 11.511 | win | win |
| u64_to_str | 13.396 | 21.963 | 114.428 | 80.551 | 234.971 | win | win |
| vec_index_write | 0.00151 | 1.067 | 1.099 | 1.082 | 7.982 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.298 | 0.400 | 0.397 | 0.396 | 11.146 | win | win |
| u64_to_str | 11.841 | 20.392 | 112.566 | 78.371 | 221.406 | win | win |
| vec_index_write | 0.00144 | 1.037 | 1.050 | 1.043 | 7.591 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.156 | 2.073 | 2.082 | 2.040 | 17.732 | win | win |
| lcg | 0.065 | 4.155 | 4.209 | 4.133 | 8.618 | win | win |
| remainder | 3.441 | 4.210 | 4.210 | 4.133 | 4.114 | win | win |
| hailstone | 1.656 | 2.093 | 2.100 | 2.078 | 6.886 | win | win |
| strings | 0.676 | 1.161 | 3.190 | 2.320 | 1.653 | win | win |
| structs | 3.145 | 3.926 | 3.948 | 3.888 | 29.095 | win | win |
| heap | 0.831 | 2.146 | 2.121 | 2.092 | 30.586 | win | win |
| modules | 0.023 | 0.808 | 0.797 | 0.765 | 16.698 | win | win |
| signed | 1.390 | 1.607 | 1.340 | 1.596 | 9.309 | win | inconclusive |
| smooth | 2.107 | 2.081 | 2.063 | 1.539 | 7.589 | inconclusive | inconclusive |
| window | 2.155 | 2.139 | 2.152 | 2.109 | 15.159 | inconclusive | inconclusive |
| counts | 0.719 | 1.216 | 2.073 | 2.372 | 2.203 | win | win |
| packets | 0.305 | 1.184 | 1.185 | 1.143 | 18.873 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.156 | 2.079 | 2.086 | win | win |
| lcg | 0.065 | 4.173 | 4.157 | win | win |
| remainder | 3.411 | 4.158 | 4.168 | win | win |
| hailstone | 1.648 | 2.087 | 2.084 | win | win |
| strings | 0.672 | 1.168 | 3.100 | win | win |
| structs | 3.120 | 3.914 | 3.905 | win | win |
| heap | 0.784 | 2.124 | 2.125 | win | win |
| modules | 0.023 | 0.789 | 0.790 | win | win |
| signed | 1.357 | 1.618 | 1.346 | win | inconclusive |
| smooth | 2.107 | 2.087 | 2.062 | inconclusive | inconclusive |
| window | 2.128 | 2.140 | 2.119 | inconclusive | inconclusive |
| counts | 0.658 | 1.213 | 1.982 | win | win |
| packets | 0.295 | 1.173 | 1.169 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Vela won 21 of 26 comparisons twice. The remaining 5 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `signed`, `counts`, `packets`.
- Repeated wins against Rust on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `counts`, `packets`.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 6.129 | 7.638 | 2.55 |
| cold | tokscale | 46.395 | 150.332 | 19.23 |
| warm | vela | 6.194 | 7.870 | 2.52 |
| warm | tokscale | 40.436 | 17.005 | 17.78 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.
