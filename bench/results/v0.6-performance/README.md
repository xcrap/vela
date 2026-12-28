# Vela 0.6 performance update

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**The strict kernel gate passed.** Vela won 26 of 26 kernel comparisons and 15 of 20 application comparisons twice. All three languages matched the 41 published checksums in all four passes. Vela had the lowest elapsed time on 36 workloads in the first run, 37 in the repeat and 35 in both. The [four-pass table](#four-complete-passes) includes two more runs.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 16 | 0 | 4 |
| Apps including HTTP and TCP | 2 | 15 | 0 | 5 |
| Notebook server | 1 | 0 | 0 | 4 |
| Notebook server | 2 | 0 | 2 | 2 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 26 | 0 | 0 |
| Vela kernels | 2 | 26 | 0 | 0 |

The four-worker notebook server lost to both Blood and Rust in the second run. The separate 40-pair comparison with the previous Vela build found no significant change for either server configuration. The application verdicts measure process CPU. Wall times can move differently, especially for concurrent downloads.

Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md). Run `python3 bench/audit.py bench/results/v0.6-performance` from the repository root to replay the paired comparisons and full workload medians.

## Reusable process workers

The [Vela-only jobs comparison](../../jobs/README.md) runs 128 short text transformations with a limit of four workers. Across 25 randomized pairs, fresh processes took **66.983 ms** and the reusable pool took **6.606 ms** in median elapsed time. The pool was faster in 24 pairs. This measures small jobs in fresh launches. It does not compare the pool with Blood or Rust. [All pairs](jobs.json).

## What changed in 0.6.0-dev

The baseline is the public 0.6.0-dev build at `ef19e6e`. Both versions print the same version string. The [paired build comparison](#paired-vela-builds) isolates changes from shifts in machine load between sessions. The source archive includes the new samples separately from the [baseline](../v0.6/README.md).

The [initial kernel run](before-signed/kernels.json) and [repeat](before-signed/repeat.json) each won 25 of 26 comparisons. Signed division against Rust was inconclusive. The [first C and PHP replay](before-signed/extra.json) is also preserved. The final change improved signed division. The kernel tables and the C and PHP replay below use that final compiler. The standard application, server and Blood runs used the preceding build. The longer Manifest and fanout checks used the final build and reproduced the original binary hashes. An [assembly comparison](identity.json) of 23 programs found a change only in `_vela_signed` in the kernel suite. All the other programs emitted identical assembly. Their recorded source hashes describe the preceding compiler.

- For signed division by a positive power of two followed by addition, the backend tests the sign and discarded bits. The carry flag corrects the quotient and sum when a negative dividend has a remainder. Both compiler builds matched [104,160 differential cases](exhaustive.json) across shifts 1 through 62.
- The ARM64 backend checks exponent ranges before combining a multiplication by a positive power of two and its single consuming addition. When the input or product falls outside the normal range it emits the original operations. This preserves both rounding steps where the product can round. Separate tests check signed zero, subnormals, overflow and NaN payloads.
- Indexed loops with an affine state update can calculate two consecutive states from the same starting value. Every access, mutation and bounds check stays in source order. The scalar tail handles odd lengths. A second assignment to the induction variable prevents this rewrite. Masked checks against zero can use a direct bit test.
- The HTTP client receives text directly into the allocation it can return after UTF-8 validation. It treats Content-Length as a hint and enforces the limit on expanded bytes. Compressed, truncated, redirected and binary responses have separate coverage. The UTF-8 validator checks for embedded NULs throughout dense 4 KiB batches. Competing clients using the shared native transport benefit from its changes too.
- SQLite encodes short fields using bounded overlapping copies. The expense report reads each returned object once and no longer computes a window count across all receipts. The five timed importers still use the same SQL. HTML rendering has its own diagnostic measurement.

No benchmark input, competitor source or pass threshold changed. The 41 Vela ports and their native library adapters stayed unchanged. The full suite includes work done by external libraries, including the official BLAKE3 C implementation and zstd. Trials with a distributed counter in service dispatch and a reusable zstd context gave no reliable gain. Further trials with a reusable zeroed buffer for decompression, a JSON string classifier and earlier route rejection also showed no consistent improvement. These trials are excluded from the build.

The compiler and its Vela scanner rebuilt on macOS and in the Debian ARM64 guest. The scanners passed 19,948 comparisons per target. On each target, the bootstrap check produced identical assembly for the scanner, Islands, Tokens and the 41-workload program. The Linux guest also matched 744 signed division and addition cases across all 62 shifts. The guest used the existing cross-built concurrent HTTP archive. All timed comparisons ran on macOS.

### Wire codec follow-up

The same 250,000 records were allocated, encoded and decoded in each invocation. The [wire test](../../upstream/full/test_wire.py) checks payload bytes independently of the official checksum.

| Run | Vela ms | Blood ms | Rust ms | Vela vs faster rival |
| --- | ---: | ---: | ---: | ---: |
| Baseline run 1 | 7.397 | 8.624 | 9.801 | -14.2% |
| Baseline run 2 | 7.364 | 8.720 | 9.820 | -15.5% |
| Current run 1 | 7.045 | 8.490 | 9.559 | -17.0% |
| Current run 2 | 7.260 | 8.670 | 9.872 | -16.3% |

The decimal formatter was **fmt 12.2.1**. Both runs used the same compiler and adapter sources.

- Lower than Blood in both elapsed-time runs on 36 of 41 workloads.
- Lower than Rust in both elapsed-time runs on 37 of 41 workloads.
- Still missing a repeated lead over both rivals on `bytes_eq`, `blake3_16mb`, `arena_alloc_20k`, `nbody`, `service_dispatch`, `zstd_decompress`.

### Close elapsed-time results

These rows were within 3% of the faster rival in at least one run. A negative percentage favors Vela. The official workload table uses elapsed time, so small leads contribute to the count of lowest medians but do not establish strict CPU wins.

| Workload | First run | Repeat |
| --- | ---: | ---: |
| `bytes_eq` | +2.279% | -1.241% |
| `service_dispatch` | -0.179% | +0.141% |
| `utf8_validate_16mb` | -0.997% | -1.057% |

## What changed since the previous 0.6 build

The [previous results](../v0.6/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 35 workloads previously and 35 here. Repeated application wins changed from 10 to 15 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — `map_str_insert`, `vec_sum_i64`.
- Previous leads that did not repeat — `arena_alloc_20k`, `bytes_eq`.
- Gained repeated application wins — `balance` vs Rust, `expenses` vs Rust, `http` vs Rust, `http-patch` vs Blood, `http-patch` vs Rust, `tokens` vs Rust.
- Lost repeated application wins — `fanout` vs Blood.

### Previously unfinished workloads

A lead requires lower elapsed-time medians than both rivals in both sessions of the current comparison. Each difference below is relative to that run’s faster rival. Negative values favor Vela. This table includes every workload where the previous comparison lacked a repeated lead.

| Workload | First run | Repeat | Led both times |
| --- | ---: | ---: | --- |
| `vec_sum_i64` | -26.84% | -37.72% | yes |
| `blake3_16mb` | +56.32% | +47.33% | no |
| `map_str_insert` | -6.52% | -8.03% | yes |
| `nbody` | +22.96% | +22.63% | no |
| `service_dispatch` | -0.18% | +0.14% | no |
| `zstd_decompress` | +19.77% | +21.61% | no |

Vela gained a repeated lead on 2 of the 6 previously unfinished rows. 2 of the previous 35 repeated leads did not carry over.

### Four complete passes

All four passes used identical builds with all six language orders. Each cell compares Vela’s median elapsed time with the faster rival. Negative values favor Vela. The number of leads counts even very small gaps, so a change of rank alone is weak evidence.

Vela led on **35 of 41** workloads in all four passes, compared with 33 previously. The four individual counts were 36, 37, 37, 38. The additional passes leave the original pair and the strict CPU verdicts unchanged.

- New four-pass leads — `map_str_insert`, `utf8_validate_16mb`, `vec_sum_i64`.
- Previous four-pass leads that did not repeat — `arena_alloc_20k`.
- No lead in any pass — `blake3_16mb`, `nbody`, `zstd_decompress`.

| Workload | Leads | [First](full.json) | [Repeat](full-repeat.json) | [Third](full-3.json) | [Fourth](full-4.json) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `blake3_16mb` | 0/4 | +56.315% | +47.327% | +46.813% | +47.060% |
| `nbody` | 0/4 | +22.965% | +22.632% | +22.140% | +22.199% |
| `zstd_decompress` | 0/4 | +19.770% | +21.607% | +20.963% | +21.416% |
| `service_dispatch` | 2/4 | -0.179% | +0.141% | +0.724% | -0.258% |
| `bytes_eq` | 3/4 | +2.279% | -1.241% | -1.464% | -1.548% |
| `arena_alloc_20k` | 3/4 | +16.423% | -4.132% | -4.102% | -3.239% |
| `utf8_validate_16mb` | 4/4 | -0.997% | -1.057% | -1.336% | -0.604% |
| `str_join` | 4/4 | -4.264% | -3.466% | -4.226% | -4.272% |
| `map_str_insert` | 4/4 | -6.518% | -8.035% | -8.845% | -10.208% |
| `f64_parse_and_fmt` | 4/4 | -9.003% | -7.698% | -8.419% | -8.877% |
| `heapsort` | 4/4 | -10.725% | -9.088% | -11.172% | -8.593% |
| `hashmap` | 4/4 | -7.905% | -11.403% | -11.631% | -9.118% |
| `bytes_find_any` | 4/4 | -10.927% | -9.207% | -10.225% | -10.571% |
| `nested_map_vec_mut` | 4/4 | -11.181% | -12.694% | -12.302% | -13.771% |
| `vec_sort_u64` | 4/4 | -16.594% | -13.929% | -14.526% | -13.894% |
| `sha256_16mb` | 4/4 | -14.659% | -14.705% | -14.661% | -14.998% |
| `ast_enum_fold` | 4/4 | -14.866% | -16.868% | -15.033% | -16.421% |
| `wire_varint_codec` | 4/4 | -17.016% | -16.259% | -15.835% | -16.691% |
| `interner_100k` | 4/4 | -19.900% | -17.825% | -17.583% | -15.524% |
| `alloc_churn_mixed` | 4/4 | -17.900% | -16.891% | -18.272% | -18.606% |
| `map_count_words` | 4/4 | -23.180% | -21.410% | -22.100% | -21.001% |
| `hex_decode` | 4/4 | -30.056% | -23.056% | -22.946% | -24.638% |
| `hex_encode` | 4/4 | -21.919% | -28.923% | -29.096% | -30.089% |
| `vec_sum_i64` | 4/4 | -26.839% | -37.715% | -32.342% | -18.227% |
| `fails_propagate` | 4/4 | -30.695% | -30.268% | -29.820% | -31.141% |
| `closure_hof_chain` | 4/4 | -32.625% | -33.538% | -33.160% | -33.151% |
| `map_insert_u64` | 4/4 | -37.481% | -35.035% | -36.223% | -34.987% |
| `json_parse` | 4/4 | -45.064% | -37.075% | -36.997% | -35.966% |
| `str_to_u64` | 4/4 | -39.380% | -37.597% | -36.911% | -38.077% |
| `u64_to_str` | 4/4 | -39.321% | -41.792% | -41.796% | -41.978% |
| `diff_10k` | 4/4 | -50.797% | -48.720% | -47.316% | -47.240% |
| `bitset_and` | 4/4 | -58.708% | -53.167% | -55.050% | -53.372% |
| `vec_sort_str` | 4/4 | -57.203% | -56.889% | -57.122% | -57.038% |
| `particles` | 4/4 | -57.402% | -57.716% | -57.459% | -57.686% |
| `str_split_lines` | 4/4 | -67.199% | -66.686% | -66.933% | -66.926% |
| `vec_push_pop` | 4/4 | -73.990% | -74.323% | -74.837% | -76.146% |
| `map_u64_lookup` | 4/4 | -80.671% | -80.747% | -81.166% | -81.014% |
| `str_push` | 4/4 | -81.824% | -81.618% | -81.771% | -81.418% |
| `vec_push` | 4/4 | -83.512% | -83.069% | -83.409% | -82.365% |
| `bytes_push` | 4/4 | -89.763% | -90.263% | -90.406% | -90.561% |
| `vec_index_write` | 4/4 | -99.853% | -99.849% | -99.856% | -99.854% |

### Paired Vela builds

Both versions ran against the same input in [40 randomized pairs per app](versions.json) after one warm-up each. Each version went first in 20 pairs. The [runner](../../versions.py) verified every answer and checked the SQLite rows after every import. These verdicts compare the candidate with the baseline using the 3% margin and a two-sided sign test at 0.05 divided by ten. This is separate from the repeated comparison with Blood and Rust.

| App | Baseline CPU ms | Current CPU ms | Change | Current faster | Same binary | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 2.357 | 2.235 | -5.18% | 32/40 | no | win |
| ledger | 2.829 | 2.866 | +1.33% | 20/40 | no | inconclusive |
| manifest | 1.849 | 1.943 | +5.06% | 14/40 | no | inconclusive |
| balance | 8.607 | 8.636 | +0.34% | 20/40 | no | inconclusive |
| tokens | 1.427 | 1.427 | +0.00% | 18/40 | no | inconclusive |
| expenses | 9.508 | 9.484 | -0.26% | 24/40 | no | inconclusive |
| http | 5.936 | 5.290 | -10.89% | 40/40 | no | win |
| http-patch | 6.252 | 5.665 | -9.38% | 37/40 | no | win |
| tcp | 2.122 | 2.110 | -0.54% | 21/40 | no | inconclusive |
| fanout | 2.760 | 2.867 | +3.88% | 23/40 | no | inconclusive |

**Expense report rendering.** The extra comparison used the same 2,503 imported receipts for both builds. Every report matched the baseline HTML byte for byte and the database still matched the input at the end. Median process CPU changed from 3.608 to 2.866 ms (-20.55%). The new build was faster in 40 of 40 pairs. This supplemental measurement has no effect on the verdict for importing receipts.

### Rechecking apparent slowdowns

Manifest and fanout had CPU increases above 3% in the initial comparison. Neither passed the paired significance test. In a separate [160-pair check](stability.json) the binaries matched the initial hashes, with each version running first 80 times. These observations use seed 938 and the same two fixtures in the order below. They leave the original verdicts unchanged.

| Application | Baseline CPU ms | Current CPU ms | CPU change | Current faster | Elapsed change |
| --- | ---: | ---: | ---: | ---: | ---: |
| manifest | 2.067 | 2.090 | +1.14% | 70/160 | +0.65% |
| fanout | 3.494 | 3.446 | -1.39% | 85/160 | -2.03% |

Neither CPU difference reached 3% in the longer check. Fanout still took more elapsed time than both competitors in the two five-language runs. The paired checks only address the change between Vela versions.

### Paired Vela workloads

Each full-suite executable was built from its corresponding Vela sources and driver. Both assembly hashes matched the respective full-suite reports. Both binaries used the same native objects. For each workload, 30 pairs ran in shuffled order with each build first 15 times. Each process checked the published answer and reported the elapsed-time median of five calls. These [diagnostic samples](paired-ports.json) have no strict CPU verdict.

| Workload | Baseline ms | Current ms | Change | Current faster |
| --- | ---: | ---: | ---: | ---: |
| `wire_varint_codec` | 6.925 | 6.923 | -0.03% | 16/30 |
| `utf8_validate_16mb` | 0.861 | 0.855 | -0.69% | 23/30 |
| `service_dispatch` | 6.033 | 6.021 | -0.20% | 16/30 |
| `nbody` | 48.317 | 48.370 | +0.11% | 12/30 |

## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

| Workload | Rival | First run | Repeat |
| --- | --- | --- | --- |
| `tokens` | Blood | -12.73% · 20/30 · pairs | -15.58% · 23/30 · pairs |
| `expenses` | Blood | -2.80% · 23/30 · margin + pairs | -1.49% · 26/30 · margin |
| `tcp` | Blood | -5.10% · 17/30 · pairs | -7.37% · 21/30 · pairs |
| `tcp` | Rust | +1.47% · 16/30 · margin + pairs | -0.76% · 23/30 · margin |
| `fanout` | Blood | -29.99% · 25/30 · win | -21.34% · 21/30 · pairs |
| `web_notes` | Blood | +4.10% · 7/24 · margin + pairs | +2.71% · 2/24 · margin + pairs |
| `web_notes` | Rust | -0.57% · 10/24 · margin + pairs | +1.80% · 11/24 · margin + pairs |
| `web_notes_4` | Blood | -2.46% · 14/24 · margin + pairs | +5.91% · 5/24 · margin + pairs |
| `web_notes_4` | Rust | +2.45% · 9/24 · margin + pairs | +8.47% · 1/24 · margin + pairs |

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 3.000 | 2.495 | -16.8% | 70.553 | 61.767 | 35,272 | 35,272 |
| ledger | 3.534 | 3.023 | -14.4% | 76.554 | 60.954 | 35,352 | 35,352 |
| manifest | 2.445 | 2.048 | -16.2% | 81.236 | 68.829 | 53,832 | 53,832 |
| balance | 9.668 | 8.294 | -14.2% | 76.370 | 57.628 | 36,504 | 36,504 |
| tokens | 2.214 | 1.468 | -33.7% | 87.632 | 75.871 | 70,968 | 70,968 |
| expenses | 11.174 | 9.636 | -13.8% | 160.465 | 103.419 | 90,504 | 90,680 |
| http | 6.935 | 5.430 | -21.7% | 66.966 | 59.948 | 35,688 | 35,720 |
| http-patch | 8.129 | 5.709 | -29.8% | 77.386 | 61.173 | 73,288 | 73,336 |
| tcp | 2.828 | 2.284 | -19.2% | 72.972 | 57.609 | 53,288 | 53,288 |
| fanout | 3.925 | 4.413 | +12.4% | 70.436 | 58.982 | 71,064 | 71,064 |

The standard Tokens benchmark validates the same models export in all five languages. The separate offline discovery test below uses an isolated synthetic home. The HTTP transport is shared by several clients.

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `heapsort` | 69.455 | 51.564 | -25.8% | yes |
| `nbody` | 52.108 | 48.154 | -7.6% | no |
| `u64_to_str` | 14.665 | 12.699 | -13.4% | yes |
| `str_join` | 14.735 | 12.826 | -13.0% | yes |
| `map_insert_u64` | 12.364 | 11.091 | -10.3% | yes |
| `hashmap` | 3.768 | 3.049 | -19.1% | yes |
| `particles` | 22.889 | 22.251 | -2.8% | yes |
| `alloc_churn_mixed` | 15.541 | 15.003 | -3.5% | yes |
| `nested_map_vec_mut` | 4.714 | 4.368 | -7.3% | yes |
| `ast_enum_fold` | 2.784 | 2.452 | -11.9% | yes |
| `bytes_find_any` | 9.101 | 8.844 | -2.8% | yes |
| `map_str_insert` | 2.616 | 2.365 | -9.6% | yes |
| `map_count_words` | 6.270 | 6.020 | -4.0% | yes |
| `wire_varint_codec` | 7.381 | 7.152 | -3.1% | yes |
| `diff_10k` | 1.179 | 1.051 | -10.8% | yes |
| `service_dispatch` | 6.204 | 6.087 | -1.9% | no |
| `vec_sum_i64` | 0.395 | 0.289 | -26.8% | yes |
| `sha256_16mb` | 5.666 | 5.563 | -1.8% | yes |
| `zstd_decompress` | 3.200 | 3.098 | -3.2% | no |
| `f64_parse_and_fmt` | 3.025 | 2.939 | -2.8% | yes |
| `json_parse` | 1.336 | 1.266 | -5.3% | yes |
| `vec_push_pop` | 0.744 | 0.701 | -5.8% | yes |
| `vec_push` | 0.303 | 0.262 | -13.5% | yes |
| `fails_propagate` | 1.403 | 1.366 | -2.6% | yes |
| `str_split_lines` | 0.296 | 0.286 | -3.4% | yes |
| `bytes_eq` | 0.165 | 0.157 | -5.2% | no |
| `map_u64_lookup` | 0.073 | 0.069 | -5.8% | yes |
| `utf8_validate_16mb` | 0.884 | 0.881 | -0.4% | yes |
| `str_to_u64` | 0.642 | 0.640 | -0.2% | yes |
| `closure_hof_chain` | 0.505 | 0.504 | -0.1% | yes |
| `vec_index_write` | 0.00154 | 0.00149 | -3.4% | yes |
| `bitset_and` | 0.023 | 0.023 | -0.0% | yes |
| `str_push` | 0.073 | 0.073 | +0.4% | yes |
| `bytes_push` | 0.133 | 0.135 | +1.6% | yes |
| `vec_sort_str` | 0.940 | 0.946 | +0.6% | yes |
| `hex_encode` | 0.101 | 0.109 | +7.1% | yes |
| `hex_decode` | 0.227 | 0.237 | +4.4% | yes |
| `vec_sort_u64` | 0.642 | 0.656 | +2.2% | yes |
| `interner_100k` | 0.722 | 0.748 | +3.6% | yes |
| `arena_alloc_20k` | 0.332 | 0.361 | +8.5% | no |
| `blake3_16mb` | 7.695 | 7.751 | +0.7% | no |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects six source offsets per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.432 | 3.804 | 6.013 | 3.991 | 51.460 | win | win | win | win |
| ledger | 3.001 | 3.421 | 3.509 | 3.357 | 72.982 | win | win | win | win |
| manifest | 2.057 | 2.506 | 2.725 | 9.392 | 46.794 | win | win | win | win |
| balance | 8.291 | 8.700 | 8.771 | 8.469 | 48.605 | win | win | inconclusive | win |
| tokens | 1.488 | 1.705 | 1.768 | 3.115 | 43.066 | inconclusive | win | win | win |
| expenses | 9.683 | 9.961 | 10.029 | 11.661 | 50.752 | inconclusive | win | win | win |
| http | 5.588 | 6.115 | 5.917 | 6.043 | 46.535 | win | win | win | win |
| http-patch | 5.766 | 6.123 | 6.055 | 6.135 | 45.016 | win | win | win | win |
| tcp | 2.280 | 2.403 | 2.248 | 2.167 | 44.666 | inconclusive | inconclusive | inconclusive | win |
| fanout | 4.654 | 6.648 | 5.540 | 4.168 | 50.201 | win | win | inconclusive | win |

Vela vs Blood and Rust · 16 won · 0 lost · 4 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.559 | 4.003 | 6.279 | 4.160 | 52.692 | win | win | win | win |
| ledger | 3.046 | 3.485 | 3.547 | 3.337 | 72.821 | win | win | win | win |
| manifest | 2.040 | 2.505 | 2.594 | 9.423 | 46.160 | win | win | win | win |
| balance | 8.297 | 8.747 | 8.791 | 8.517 | 48.502 | win | win | inconclusive | win |
| tokens | 1.449 | 1.716 | 1.796 | 3.139 | 43.944 | inconclusive | win | win | win |
| expenses | 9.588 | 9.733 | 9.912 | 11.553 | 50.651 | inconclusive | win | win | win |
| http | 5.272 | 5.766 | 5.747 | 5.699 | 44.815 | win | win | win | win |
| http-patch | 5.652 | 6.103 | 6.045 | 6.130 | 44.924 | win | win | win | win |
| tcp | 2.288 | 2.470 | 2.305 | 2.147 | 44.281 | inconclusive | inconclusive | inconclusive | win |
| fanout | 4.173 | 5.305 | 5.362 | 4.071 | 49.752 | inconclusive | win | inconclusive | win |

Vela vs Blood and Rust · 15 won · 0 lost · 5 inconclusive

Vela won 15 of 20 comparisons twice. The remaining 5 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `manifest`, `balance`, `http`, `http-patch`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `balance`, `tokens`, `expenses`, `http`, `http-patch`, `fanout`.

Vela had lower median CPU time than both rivals on 9 of 10 apps in both runs. The strict comparison also requires a sufficient margin and consistent paired results.

### Concurrent downloads · CPU and elapsed milliseconds

| Run | Vela CPU | Vela elapsed | Blood CPU | Blood elapsed | Rust CPU | Rust elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline run 1 | 4.194 | 8.435 | 6.298 | 8.879 | 5.423 | 8.837 |
| Baseline run 2 | 3.656 | 7.451 | 5.431 | 8.137 | 4.894 | 7.937 |
| Current run 1 | 4.654 | 16.888 | 6.648 | 13.456 | 5.540 | 13.331 |
| Current run 2 | 4.173 | 14.024 | 5.305 | 9.948 | 5.362 | 13.003 |

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 83.192 | 79.911 | 83.666 | inconclusive | inconclusive | 147.202 | 142.593 | 146.691 |
| [pool · 4 / 4](pool.json) | 100.572 | 103.109 | 98.163 | inconclusive | inconclusive | 88.378 | 87.084 | 91.304 |
| [web-repeat · 1 / 1](web-repeat.json) | 83.055 | 80.867 | 81.589 | inconclusive | inconclusive | 148.626 | 144.626 | 148.301 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 107.130 | 101.155 | 98.765 | loss | loss | 87.461 | 90.478 | 90.168 |

Vela won 0 of 4 comparisons twice. The remaining 4 comparisons had inconclusive or changing verdicts.


### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 2.035 | 3.398 | 307.956 | 147704 |
| web · 1 | Blood | 2.077 | 3.469 | 598.356 | 456008 |
| web · 1 | Rust | 2.484 | 3.788 | 379.367 | 1517224 |
| pool · 4 | Vela | 6.367 | 10.559 | 308.076 | 147704 |
| pool · 4 | Blood | 6.746 | 10.770 | 580.194 | 456008 |
| pool · 4 | Rust | 8.151 | 12.273 | 379.545 | 1517224 |
| web-repeat · 1 | Vela | 1.931 | 3.250 | 306.626 | 147704 |
| web-repeat · 1 | Blood | 1.997 | 3.302 | 598.657 | 456008 |
| web-repeat · 1 | Rust | 2.369 | 3.635 | 383.071 | 1517224 |
| pool-repeat · 4 | Vela | 6.630 | 10.774 | 312.916 | 147704 |
| pool-repeat · 4 | Blood | 6.869 | 10.970 | 603.500 | 456008 |
| pool-repeat · 4 | Rust | 8.467 | 12.666 | 378.847 | 1517224 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

### Paired Vela notebook servers

The [server runner](../../web_versions.py) alternated the baseline and current worker builds in 40 balanced pairs per configuration. Each worker warmed up on four requests. Each measured batch served 64 new connections. The [raw observations](web-versions.json) include per-process CPU readings and assembly digests. These are diagnostic comparisons. The repeated three-language results and all losses stay in the table above.

| Workers | Baseline CPU µs/request | Current CPU µs/request | Change | Current faster |
| --- | ---: | ---: | ---: | ---: |
| 1 | 79.045 | 78.940 | -0.13% | 21/40 |
| 4 | 102.812 | 101.931 | -0.86% | 26/40 |

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **36 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `service_dispatch`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 37, equal on 0 and higher on 4.
- Against Rust the Vela median was lower on 37, equal on 0 and higher on 4.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **37 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 38, equal on 0 and higher on 3.
- Against Rust the Vela median was lower on 40, equal on 0 and higher on 1.

Vela had the lowest median in both runs on `vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `map_str_insert`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

The table ranks up to five workloads by extra time per call relative to the faster rival in the repeat. Input sizes differ, so the list prioritizes time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `nbody` | 47.910 | Rust | 39.068 | 8.842 |
| `blake3_16mb` | 7.170 | Blood | 4.867 | 2.303 |
| `zstd_decompress` | 3.211 | Blood | 2.640 | 0.571 |
| `service_dispatch` | 6.010 | Blood | 6.001 | 0.00844 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.295 | 0.405 | 0.403 | 0.283 | 0.488 | 0.454 |
| `bytes_eq` | 0.165 | 0.163 | 0.162 | 0.148 | 0.153 | 0.149 |
| `str_split_lines` | 0.294 | 0.897 | 0.905 | 0.277 | 0.831 | 0.853 |
| `u64_to_str` | 14.060 | 23.171 | 29.864 | 11.338 | 19.478 | 26.259 |
| `str_to_u64` | 0.672 | 1.109 | 2.514 | 0.609 | 0.975 | 2.280 |
| `hex_encode` | 0.122 | 0.156 | 0.171 | 0.095 | 0.134 | 0.137 |
| `hex_decode` | 0.251 | 0.359 | 1.088 | 0.224 | 0.291 | 0.900 |
| `json_parse` | 1.343 | 2.445 | 9.393 | 1.188 | 1.888 | 6.951 |
| `blake3_16mb` | 8.331 | 5.330 | 8.361 | 7.170 | 4.867 | 7.183 |
| `arena_alloc_20k` | 0.406 | 0.348 | 0.403 | 0.316 | 0.329 | 0.346 |
| `interner_100k` | 0.824 | 1.028 | 3.421 | 0.673 | 0.819 | 2.611 |
| `bitset_and` | 0.023 | 0.062 | 0.056 | 0.022 | 0.054 | 0.047 |
| `map_u64_lookup` | 0.070 | 0.362 | 0.456 | 0.068 | 0.352 | 0.443 |
| `map_str_insert` | 2.448 | 2.619 | 4.411 | 2.281 | 2.480 | 4.206 |
| `diff_10k` | 1.042 | 2.403 | 2.119 | 1.060 | 2.343 | 2.068 |
| `str_push` | 0.072 | 0.637 | 0.398 | 0.074 | 0.575 | 0.401 |
| `map_count_words` | 6.256 | 8.143 | 9.628 | 5.784 | 7.359 | 8.784 |
| `vec_sort_str` | 0.973 | 2.274 | 2.287 | 0.919 | 2.153 | 2.131 |
| `str_join` | 13.306 | 13.898 | 17.682 | 12.347 | 12.790 | 16.029 |
| `vec_sort_u64` | 0.693 | 0.831 | 2.258 | 0.619 | 0.720 | 1.972 |
| `bytes_push` | 0.143 | 1.399 | 1.589 | 0.126 | 1.295 | 1.343 |
| `map_insert_u64` | 11.856 | 18.964 | 50.674 | 10.326 | 15.895 | 47.188 |
| `vec_index_write` | 0.00146 | 1.122 | 0.994 | 0.00152 | 1.131 | 1.004 |
| `vec_push_pop` | 0.707 | 2.717 | 4.382 | 0.694 | 2.704 | 4.524 |
| `vec_push` | 0.258 | 1.566 | 3.269 | 0.265 | 1.567 | 3.261 |
| `heapsort` | 52.243 | 58.638 | 58.519 | 50.886 | 56.987 | 55.972 |
| `nbody` | 48.398 | 68.264 | 39.359 | 47.910 | 67.536 | 39.068 |
| `particles` | 22.508 | 99.310 | 52.839 | 21.993 | 96.704 | 52.013 |
| `hashmap` | 3.174 | 3.447 | 3.598 | 2.923 | 3.299 | 3.371 |
| `ast_enum_fold` | 2.503 | 2.989 | 2.940 | 2.401 | 2.961 | 2.888 |
| `closure_hof_chain` | 0.513 | 0.762 | 0.775 | 0.496 | 0.746 | 0.746 |
| `fails_propagate` | 1.385 | 1.998 | 2.426 | 1.347 | 1.932 | 2.367 |
| `service_dispatch` | 6.164 | 6.175 | 6.198 | 6.010 | 6.001 | 6.016 |
| `alloc_churn_mixed` | 15.005 | 18.277 | 21.451 | 15.001 | 18.050 | 21.685 |
| `nested_map_vec_mut` | 4.446 | 5.089 | 5.006 | 4.290 | 4.932 | 4.914 |
| `bytes_find_any` | 8.785 | 33.656 | 9.862 | 8.902 | 33.743 | 9.805 |
| `utf8_validate_16mb` | 0.865 | 0.873 | 1.216 | 0.897 | 0.906 | 1.270 |
| `f64_parse_and_fmt` | 2.835 | 3.116 | 3.867 | 3.043 | 3.297 | 4.114 |
| `wire_varint_codec` | 7.045 | 8.490 | 9.559 | 7.260 | 8.670 | 9.872 |
| `zstd_decompress` | 2.985 | 2.492 | 2.982 | 3.211 | 2.640 | 3.214 |
| `sha256_16mb` | 5.445 | 6.444 | 6.381 | 5.681 | 6.691 | 6.660 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The hash table stores one-based indices in a zero-initialized array. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters still cover byte equality, floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.285 | 0.354 | 0.349 | 0.350 | 10.021 | win | win |
| u64_to_str | 11.406 | 19.497 | 107.200 | 73.996 | 208.569 | win | win |
| vec_index_write | 0.00141 | 1.002 | 1.003 | 1.002 | 7.029 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.297 | 0.385 | 0.377 | 0.379 | 11.245 | win | win |
| u64_to_str | 11.720 | 19.937 | 108.097 | 75.675 | 212.294 | win | win |
| vec_index_write | 0.00143 | 1.022 | 1.017 | 1.021 | 7.332 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.150 | 1.997 | 1.997 | 2.016 | 16.369 | win | win |
| lcg | 0.062 | 3.996 | 3.995 | 4.022 | 8.303 | win | win |
| remainder | 3.262 | 3.994 | 3.993 | 4.010 | 4.084 | win | win |
| hailstone | 1.587 | 2.010 | 2.007 | 2.013 | 6.633 | win | win |
| strings | 0.645 | 1.096 | 2.928 | 2.235 | 1.590 | win | win |
| structs | 2.996 | 3.742 | 3.742 | 3.770 | 28.679 | win | win |
| heap | 0.739 | 2.033 | 2.033 | 2.052 | 29.785 | win | win |
| modules | 0.022 | 0.755 | 0.744 | 0.750 | 17.902 | win | win |
| signed | 1.138 | 1.544 | 1.284 | 1.558 | 9.412 | win | win |
| smooth | 1.553 | 1.981 | 1.965 | 1.513 | 7.370 | win | win |
| window | 1.162 | 2.052 | 2.043 | 2.066 | 14.723 | win | win |
| counts | 0.636 | 1.158 | 1.894 | 2.369 | 2.174 | win | win |
| packets | 0.292 | 1.129 | 1.129 | 1.131 | 18.553 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.150 | 2.000 | 1.998 | win | win |
| lcg | 0.063 | 3.995 | 3.999 | win | win |
| remainder | 3.261 | 4.004 | 3.996 | win | win |
| hailstone | 1.587 | 2.008 | 2.008 | win | win |
| strings | 0.649 | 1.118 | 2.922 | win | win |
| structs | 2.999 | 3.754 | 3.746 | win | win |
| heap | 0.741 | 2.032 | 2.036 | win | win |
| modules | 0.022 | 0.755 | 0.743 | win | win |
| signed | 1.137 | 1.547 | 1.285 | win | win |
| smooth | 1.553 | 1.986 | 1.969 | win | win |
| window | 1.161 | 2.056 | 2.048 | win | win |
| counts | 0.638 | 1.159 | 1.896 | win | win |
| packets | 0.283 | 1.133 | 1.133 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Vela won all 26 comparisons in both runs.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 7.558 | 9.505 | 2.50 |
| cold | tokscale | 42.412 | 147.384 | 19.18 |
| warm | vela | 7.533 | 9.251 | 2.51 |
| warm | tokscale | 40.294 | 19.303 | 17.68 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.
