# Vela 0.6 worker and compiler update

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**The strict kernel gate passed.** Vela won 26 of 26 kernel comparisons and 16 of 20 application comparisons twice. All three languages matched the 41 published checksums in all four passes. Vela had the lowest elapsed time on 37 workloads in the first run, 38 in the repeat and 37 in both. The [four-pass table](#four-complete-passes) includes two more runs.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 16 | 0 | 4 |
| Apps including HTTP and TCP | 2 | 17 | 0 | 3 |
| Notebook server | 1 | 4 | 0 | 0 |
| Notebook server | 2 | 4 | 0 | 0 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 26 | 0 | 0 |
| Vela kernels | 2 | 26 | 0 | 0 |

- Four workers, pool · 100.14 µs CPU per request. Blood 115.73 µs (win), Rust 109.57 µs (win).
- Four workers, pool-repeat · 99.29 µs CPU per request. Blood 105.42 µs (win), Rust 106.69 µs (win).

The [paired server comparison](#paired-vela-notebook-servers) isolates the change between Vela builds. The application verdicts measure process CPU. Wall times can move differently, especially for concurrent downloads.

Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md). Run `python3 bench/audit.py bench/results/v0.6-workers` from the repository root to replay the paired comparisons and full workload medians.

## Reusable process workers

The [Vela-only jobs comparison](../../jobs/README.md) runs 128 short text transformations with a limit of four workers. Across 25 randomized pairs, fresh processes took **64.488 ms** and the reusable pool took **6.293 ms** in median elapsed time. The pool was faster in 24 pairs. This measures small jobs in fresh launches. It does not compare the pool with Blood or Rust. [All pairs](jobs.json).

## What changed in 0.6.0-dev

The baseline is the [previous 0.6 performance build](../v0.6-performance/README.md), including the signed division change. Both builds identify as 0.6.0-dev. Paired comparisons use a saved copy of the preceding compiler and apps. No rival program, input size or threshold changed.

- **Notebook server.** Each portable Vela Web worker offers SQLite 16 reusable page slots at startup, 72 KiB per process. Larger pages, exhaustion or an already initialized SQLite library use the normal allocator. Every request still opens the database and executes the original SQL. Tests include replacing the database while the server is running.
- **Tokens.** The new [numeric row projection](../../../packages/vela-json/README.md#read-unsigned-counters) validates the whole document, decodes unsigned counters and leaves decimal prices as exact source offsets. Invalid counters now produce a diagnostic naming the required unsigned values. The separate [large export](#30000-row-token-exports) measures the same five programs over 30,000 synthetic rows.
- **Smaller programs.** Ordinary `build` and `run` omit unreachable functions. The compiler traces direct calls and callback addresses through their runtime symbol names. The assembly and native link paths retain external entry points. A new test exercises callbacks that have to be renamed for linking.
- **Byte equality.** The [runtime operation](../../../docs/bytes.md) compares borrowed buffers. At 64 KiB and above it checks a prefix, interleaves reads from three spans on a single thread and handles the short tail. This replaces the comparison helper that lived in the benchmark. Tests exercise mismatches throughout the input, unaligned buffers and aliases.
- **ARM64.** The compiler combines adjacent eligible word stores without crossing checks. Repeated fixed traversals can hold floating-point fields in registers between steps. A failed proof or insufficient register space selects the ordinary loop. The original memory remains untouched until success, so the checked loop can reproduce the precise writes before a division error. The n-body port runs all two million steps in the original numerical order.
- **Other experiments.** Splitting shifted operands, using multiply-add or unrolling service dispatch did not give a clear gain. The BLAKE3 and Zstandard paths retain the existing libraries and single-thread workload. The four-pass results include library costs.

The bootstrap checks on macOS and Linux ARM64 reproduced the scanner, Islands, Tokens and the 41-workload program byte for byte. Each scanner passed 19,948 comparisons. All timing runs used macOS.

### Wire codec follow-up

The same 250,000 records were allocated, encoded and decoded in each invocation. The [wire test](../../upstream/full/test_wire.py) checks payload bytes independently of the official checksum.

| Run | Vela ms | Blood ms | Rust ms | Vela vs faster rival |
| --- | ---: | ---: | ---: | ---: |
| Baseline run 1 | 7.045 | 8.490 | 9.559 | -17.0% |
| Baseline run 2 | 7.260 | 8.670 | 9.872 | -16.3% |
| Current run 1 | 6.916 | 8.226 | 9.355 | -15.9% |
| Current run 2 | 6.962 | 8.189 | 9.306 | -15.0% |

The decimal formatter was **fmt 12.2.1**. Both runs used the same compiler and adapter sources.

- Lower than Blood in both elapsed-time runs on 38 of 41 workloads.
- Lower than Rust in both elapsed-time runs on 38 of 41 workloads.
- Still missing a repeated lead over both rivals on `blake3_16mb`, `nbody`, `service_dispatch`, `zstd_decompress`.

### Close elapsed-time results

These rows were within 3% of the faster rival in at least one run. A negative percentage favors Vela. The official workload table uses elapsed time, so small leads contribute to the count of lowest medians but do not establish strict CPU wins.

| Workload | First run | Repeat |
| --- | ---: | ---: |
| `bytes_eq` | -1.717% | -1.758% |
| `service_dispatch` | +0.041% | -0.001% |
| `utf8_validate_16mb` | -0.287% | -0.878% |

## What changed since the previous 0.6 build

The [previous results](../v0.6-performance/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 35 workloads previously and 37 here. Repeated application wins changed from 15 to 16 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — `arena_alloc_20k`, `bytes_eq`.
- Previous leads that did not repeat — none.
- Gained repeated application wins — `fanout` vs Blood, `tokens` vs Blood.
- Lost repeated application wins — `expenses` vs Rust.

### Previously unfinished workloads

A lead requires lower elapsed-time medians than both rivals in both sessions of the current comparison. Each difference below is relative to that run’s faster rival. Negative values favor Vela. This table includes every workload where the previous comparison lacked a repeated lead.

| Workload | First run | Repeat | Led both times |
| --- | ---: | ---: | --- |
| `bytes_eq` | -1.72% | -1.76% | yes |
| `blake3_16mb` | +48.70% | +45.31% | no |
| `arena_alloc_20k` | -5.49% | -6.35% | yes |
| `nbody` | +16.51% | +16.58% | no |
| `service_dispatch` | +0.04% | -0.00% | no |
| `zstd_decompress` | +20.99% | +21.37% | no |

Vela gained a repeated lead on 2 of the 6 previously unfinished rows. 0 of the previous 35 repeated leads did not carry over.

### Four complete passes

All four passes used identical builds with all six language orders. Each cell compares Vela’s median elapsed time with the faster rival. Negative values favor Vela. The number of leads counts even very small gaps, so a change of rank alone is weak evidence.

Vela led on **36 of 41** workloads in all four passes, compared with 35 previously. The four individual counts were 37, 38, 38, 36. The additional passes leave the original pair and the strict CPU verdicts unchanged.

- New four-pass leads — `arena_alloc_20k`, `bytes_eq`.
- Previous four-pass leads that did not repeat — `utf8_validate_16mb`.
- No lead in any pass — `blake3_16mb`, `nbody`, `zstd_decompress`.

| Workload | Leads | [First](full.json) | [Repeat](full-repeat.json) | [Third](full-3.json) | [Fourth](full-4.json) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `blake3_16mb` | 0/4 | +48.699% | +45.312% | +48.132% | +47.090% |
| `zstd_decompress` | 0/4 | +20.994% | +21.374% | +20.976% | +21.909% |
| `nbody` | 0/4 | +16.512% | +16.583% | +18.408% | +16.209% |
| `service_dispatch` | 2/4 | +0.041% | -0.001% | -0.070% | +1.674% |
| `utf8_validate_16mb` | 3/4 | -0.287% | -0.878% | -0.646% | +1.778% |
| `bytes_eq` | 4/4 | -1.717% | -1.758% | -4.571% | -1.113% |
| `str_join` | 4/4 | -4.071% | -3.741% | -3.895% | -3.336% |
| `arena_alloc_20k` | 4/4 | -5.494% | -6.350% | -5.006% | -4.491% |
| `map_str_insert` | 4/4 | -10.158% | -7.013% | -7.338% | -7.678% |
| `f64_parse_and_fmt` | 4/4 | -8.341% | -8.200% | -9.366% | -6.850% |
| `heapsort` | 4/4 | -11.595% | -6.720% | -10.067% | -7.508% |
| `bytes_find_any` | 4/4 | -10.303% | -10.034% | -9.133% | -10.444% |
| `hashmap` | 4/4 | -15.052% | -10.153% | -10.126% | -15.283% |
| `nested_map_vec_mut` | 4/4 | -13.713% | -12.586% | -12.977% | -11.384% |
| `ast_enum_fold` | 4/4 | -16.571% | -13.489% | -12.290% | -3.820% |
| `sha256_16mb` | 4/4 | -14.519% | -14.488% | -14.453% | -15.386% |
| `vec_sort_u64` | 4/4 | -13.875% | -16.212% | -16.161% | -12.655% |
| `wire_varint_codec` | 4/4 | -15.933% | -14.977% | -15.508% | -16.668% |
| `interner_100k` | 4/4 | -15.986% | -15.915% | -16.480% | -16.747% |
| `alloc_churn_mixed` | 4/4 | -16.410% | -16.871% | -18.363% | -17.302% |
| `map_count_words` | 4/4 | -22.847% | -21.145% | -21.288% | -21.966% |
| `vec_sum_i64` | 4/4 | -16.728% | -25.405% | -19.177% | -29.196% |
| `hex_decode` | 4/4 | -23.722% | -25.047% | -24.657% | -25.992% |
| `hex_encode` | 4/4 | -26.686% | -25.402% | -26.191% | -28.485% |
| `fails_propagate` | 4/4 | -30.281% | -31.092% | -29.475% | -27.623% |
| `closure_hof_chain` | 4/4 | -33.757% | -33.272% | -33.293% | -32.813% |
| `map_insert_u64` | 4/4 | -37.241% | -37.718% | -35.043% | -35.622% |
| `str_to_u64` | 4/4 | -37.161% | -37.524% | -37.440% | -36.743% |
| `json_parse` | 4/4 | -40.428% | -38.803% | -41.657% | -36.948% |
| `u64_to_str` | 4/4 | -39.309% | -41.387% | -41.659% | -41.903% |
| `diff_10k` | 4/4 | -49.679% | -50.331% | -49.665% | -48.193% |
| `bitset_and` | 4/4 | -52.358% | -54.639% | -53.310% | -53.115% |
| `vec_sort_str` | 4/4 | -56.381% | -56.329% | -56.495% | -56.773% |
| `particles` | 4/4 | -57.598% | -57.559% | -57.736% | -57.691% |
| `str_split_lines` | 4/4 | -65.930% | -64.580% | -67.842% | -65.855% |
| `vec_push_pop` | 4/4 | -76.170% | -73.672% | -75.649% | -76.501% |
| `map_u64_lookup` | 4/4 | -80.779% | -81.379% | -81.132% | -80.862% |
| `str_push` | 4/4 | -81.325% | -81.314% | -81.599% | -81.346% |
| `vec_push` | 4/4 | -82.869% | -82.785% | -82.475% | -82.605% |
| `bytes_push` | 4/4 | -88.032% | -90.884% | -90.336% | -90.532% |
| `vec_index_write` | 4/4 | -99.856% | -99.854% | -99.853% | -99.856% |

### Paired Vela builds

Both versions ran against the same input in [40 randomized pairs per app](versions.json) after one warm-up each. Each version went first in 20 pairs. The [runner](../../versions.py) verified every answer and checked the SQLite rows after every import. These verdicts compare the candidate with the baseline using the 3% margin and a two-sided sign test at 0.05 divided by ten. This is separate from the repeated comparison with Blood and Rust.

| App | Baseline CPU ms | Current CPU ms | Change | Current faster | Same binary | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 2.273 | 2.211 | -2.73% | 24/40 | yes | inconclusive |
| ledger | 2.646 | 2.662 | +0.59% | 21/40 | yes | inconclusive |
| manifest | 1.859 | 1.843 | -0.81% | 19/40 | no | inconclusive |
| balance | 8.136 | 8.142 | +0.06% | 18/40 | yes | inconclusive |
| tokens | 1.268 | 1.271 | +0.28% | 22/40 | no | inconclusive |
| expenses | 10.161 | 10.037 | -1.22% | 24/40 | no | inconclusive |
| http | 5.351 | 5.290 | -1.13% | 25/40 | yes | inconclusive |
| http-patch | 5.751 | 5.841 | +1.57% | 20/40 | no | inconclusive |
| tcp | 2.241 | 2.251 | +0.45% | 21/40 | no | inconclusive |
| fanout | 2.969 | 2.861 | -3.62% | 20/40 | no | inconclusive |

**Expense report rendering.** The extra comparison used the same 2,503 imported receipts for both builds. Every report matched the baseline HTML byte for byte and the database still matched the input at the end. Median process CPU changed from 3.142 to 3.122 ms (-0.62%). The new build was faster in 23 of 40 pairs. This supplemental measurement has no effect on the verdict for importing receipts.

### Paired Vela workloads

Each full-suite executable in the [paired comparison](../../port_versions.py) was built from its corresponding Vela sources and driver. Both assembly hashes matched the respective full-suite reports. The earlier build linked a separate byte equality adapter. The new build includes the implementation in the runtime. Object hashes are recorded for each build. For each workload, 30 pairs ran in shuffled order with each build first 15 times. Each process checked the published answer and reported the elapsed-time median of five calls. These [diagnostic samples](paired-ports.json) have no strict CPU verdict.

| Workload | Baseline ms | Current ms | Change | Current faster |
| --- | ---: | ---: | ---: | ---: |
| `bytes_eq` | 0.144 | 0.145 | +0.62% | 18/30 |
| `arena_alloc_20k` | 0.318 | 0.318 | -0.18% | 15/30 |
| `service_dispatch` | 5.991 | 5.995 | +0.08% | 15/30 |
| `nbody` | 48.217 | 45.933 | -4.74% | 30/30 |
| `blake3_16mb` | 7.155 | 7.158 | +0.04% | 12/30 |
| `zstd_decompress` | 2.973 | 2.977 | +0.14% | 11/30 |
| `wire_varint_codec` | 6.901 | 6.920 | +0.28% | 12/30 |

**UTF-8 validation.** Vela led in three of the four runs. Blood was faster on the fourth. In a separate [30-pair check](utf8-versions.json) with matching assembly for each build, Vela’s median changed from 0.8578 to 0.8610 ms (+0.38%). The new build was faster in 11 pairs. This follow-up leaves the four-pass result unchanged.

Byte equality and arena allocation gained four-pass leads against the other languages. In the paired comparison between Vela builds both median changes were under 1%. A change of rank on these workloads provides limited evidence of a speedup.


## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

| Workload | Rival | First run | Repeat |
| --- | --- | --- | --- |
| `expenses` | Blood | -1.76% · 21/30 · margin + pairs | -0.84% · 19/30 · margin + pairs |
| `expenses` | Rust | -1.60% · 23/30 · margin + pairs | -3.61% · 25/30 · win |
| `tcp` | Blood | -5.28% · 22/30 · pairs | -5.21% · 20/30 · pairs |
| `tcp` | Rust | +2.56% · 17/30 · margin + pairs | -5.12% · 22/30 · pairs |

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 2.495 | 2.522 | +1.0% | 61.767 | 58.608 | 35,272 | 35,272 |
| ledger | 3.023 | 3.160 | +4.5% | 60.954 | 60.179 | 35,352 | 35,352 |
| manifest | 2.048 | 2.171 | +6.0% | 68.829 | 64.634 | 53,832 | 52,648 |
| balance | 8.294 | 8.787 | +5.9% | 57.628 | 65.635 | 36,504 | 36,504 |
| tokens | 1.468 | 1.727 | +17.6% | 75.871 | 70.212 | 70,968 | 53,144 |
| expenses | 9.636 | 10.418 | +8.1% | 103.419 | 104.185 | 90,680 | 89,848 |
| http | 5.430 | 5.600 | +3.1% | 59.948 | 61.796 | 35,720 | 35,720 |
| http-patch | 5.709 | 5.884 | +3.1% | 61.173 | 60.990 | 73,336 | 73,336 |
| tcp | 2.284 | 2.404 | +5.2% | 57.609 | 58.118 | 53,288 | 52,888 |
| fanout | 4.413 | 4.235 | -4.0% | 58.982 | 62.361 | 71,064 | 70,664 |

The standard Tokens benchmark validates the same 1,009-row models export in all five languages. The separate offline discovery test below uses an isolated synthetic home. The HTTP transport is shared by several clients.

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `nbody` | 48.154 | 45.838 | -4.8% | no |
| `map_insert_u64` | 11.091 | 10.578 | -4.6% | yes |
| `u64_to_str` | 12.699 | 12.240 | -3.6% | yes |
| `blake3_16mb` | 7.751 | 7.332 | -5.4% | no |
| `alloc_churn_mixed` | 15.003 | 14.640 | -2.4% | yes |
| `str_join` | 12.826 | 12.591 | -1.8% | yes |
| `bytes_find_any` | 8.844 | 8.610 | -2.6% | yes |
| `nested_map_vec_mut` | 4.368 | 4.146 | -5.1% | yes |
| `wire_varint_codec` | 7.152 | 6.939 | -3.0% | yes |
| `sha256_16mb` | 5.563 | 5.445 | -2.1% | yes |
| `f64_parse_and_fmt` | 2.939 | 2.834 | -3.6% | yes |
| `zstd_decompress` | 3.098 | 2.996 | -3.3% | no |
| `service_dispatch` | 6.087 | 5.992 | -1.6% | no |
| `hashmap` | 3.049 | 3.000 | -1.6% | yes |
| `json_parse` | 1.266 | 1.223 | -3.3% | yes |
| `arena_alloc_20k` | 0.361 | 0.326 | -9.6% | yes |
| `interner_100k` | 0.748 | 0.721 | -3.7% | yes |
| `utf8_validate_16mb` | 0.881 | 0.860 | -2.3% | yes |
| `hex_decode` | 0.237 | 0.219 | -7.6% | yes |
| `str_to_u64` | 0.640 | 0.623 | -2.7% | yes |
| `particles` | 22.251 | 22.235 | -0.1% | yes |
| `fails_propagate` | 1.366 | 1.351 | -1.1% | yes |
| `vec_sort_u64` | 0.656 | 0.646 | -1.5% | yes |
| `hex_encode` | 0.109 | 0.101 | -6.6% | yes |
| `bytes_push` | 0.135 | 0.128 | -4.8% | yes |
| `closure_hof_chain` | 0.504 | 0.499 | -1.1% | yes |
| `map_str_insert` | 2.365 | 2.361 | -0.1% | yes |
| `vec_sort_str` | 0.946 | 0.946 | -0.0% | yes |
| `vec_index_write` | 0.00149 | 0.0015 | +0.7% | yes |
| `bitset_and` | 0.023 | 0.023 | +0.6% | yes |
| `map_u64_lookup` | 0.069 | 0.069 | +0.7% | yes |
| `bytes_eq` | 0.157 | 0.159 | +1.4% | yes |
| `vec_push_pop` | 0.701 | 0.703 | +0.3% | yes |
| `str_push` | 0.073 | 0.075 | +3.1% | yes |
| `vec_push` | 0.262 | 0.271 | +3.5% | yes |
| `str_split_lines` | 0.286 | 0.309 | +8.2% | yes |
| `vec_sum_i64` | 0.289 | 0.313 | +8.2% | yes |
| `ast_enum_fold` | 2.452 | 2.483 | +1.3% | yes |
| `diff_10k` | 1.051 | 1.094 | +4.0% | yes |
| `map_count_words` | 6.020 | 6.193 | +2.9% | yes |
| `heapsort` | 51.564 | 52.577 | +2.0% | yes |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects five checked counters and one price offset per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.401 | 3.861 | 6.119 | 3.973 | 52.047 | win | win | win | win |
| ledger | 2.849 | 3.372 | 3.412 | 3.272 | 72.160 | win | win | win | win |
| manifest | 1.948 | 2.397 | 2.589 | 9.295 | 45.819 | win | win | win | win |
| balance | 8.524 | 9.153 | 9.089 | 8.909 | 50.584 | win | win | win | win |
| tokens | 1.506 | 1.781 | 1.918 | 3.232 | 44.355 | win | win | win | win |
| expenses | 10.323 | 10.508 | 10.491 | 12.375 | 54.031 | inconclusive | inconclusive | win | win |
| http | 5.799 | 6.178 | 6.083 | 6.221 | 47.303 | win | win | win | win |
| http-patch | 5.981 | 6.349 | 6.508 | 6.405 | 46.794 | win | win | win | win |
| tcp | 2.307 | 2.435 | 2.249 | 2.167 | 44.694 | inconclusive | inconclusive | inconclusive | win |
| fanout | 3.946 | 5.965 | 4.768 | 4.115 | 49.827 | win | win | inconclusive | win |

Vela vs Blood and Rust · 16 won · 0 lost · 4 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.643 | 4.072 | 6.355 | 4.221 | 54.819 | win | win | win | win |
| ledger | 3.470 | 3.957 | 3.958 | 3.884 | 78.900 | win | win | win | win |
| manifest | 2.394 | 2.907 | 3.029 | 10.729 | 51.584 | win | win | win | win |
| balance | 9.050 | 9.541 | 9.477 | 9.306 | 53.248 | win | win | inconclusive | win |
| tokens | 1.949 | 2.287 | 2.279 | 3.671 | 47.190 | win | win | win | win |
| expenses | 10.514 | 10.602 | 10.908 | 12.556 | 54.648 | inconclusive | win | win | win |
| http | 5.402 | 5.947 | 5.989 | 5.876 | 45.383 | win | win | win | win |
| http-patch | 5.787 | 6.215 | 6.197 | 6.175 | 45.240 | win | win | win | win |
| tcp | 2.501 | 2.638 | 2.635 | 2.349 | 46.813 | inconclusive | inconclusive | inconclusive | win |
| fanout | 4.525 | 6.396 | 5.618 | 4.237 | 50.108 | win | win | inconclusive | win |

Vela vs Blood and Rust · 17 won · 0 lost · 3 inconclusive

Vela won 16 of 20 comparisons twice. The remaining 4 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `manifest`, `balance`, `tokens`, `http`, `http-patch`, `fanout`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `balance`, `tokens`, `http`, `http-patch`, `fanout`.

Vela had lower median CPU time than both rivals on 9 of 10 apps in both runs. The strict comparison also requires a sufficient margin and consistent paired results.

### Concurrent downloads · CPU and elapsed milliseconds

| Run | Vela CPU | Vela elapsed | Blood CPU | Blood elapsed | Rust CPU | Rust elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline run 1 | 4.654 | 16.888 | 6.648 | 13.456 | 5.540 | 13.331 |
| Baseline run 2 | 4.173 | 14.024 | 5.305 | 9.948 | 5.362 | 13.003 |
| Current run 1 | 3.946 | 13.388 | 5.965 | 10.994 | 4.768 | 10.064 |
| Current run 2 | 4.525 | 15.498 | 6.396 | 12.975 | 5.618 | 12.688 |

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 100.133 | 107.564 | 106.262 | win | win | 189.025 | 195.164 | 197.649 |
| [pool · 4 / 4](pool.json) | 100.145 | 115.728 | 109.575 | win | win | 90.187 | 94.449 | 96.038 |
| [web-repeat · 1 / 1](web-repeat.json) | 72.226 | 79.450 | 79.566 | win | win | 134.119 | 140.748 | 141.630 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 99.285 | 105.421 | 106.692 | win | win | 89.714 | 92.092 | 91.382 |

Vela won all 4 comparisons in both runs.

### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 2.131 | 3.497 | 351.249 | 164552 |
| web · 1 | Blood | 2.169 | 3.557 | 617.375 | 456120 |
| web · 1 | Rust | 2.593 | 3.985 | 390.550 | 1517336 |
| pool · 4 | Vela | 7.381 | 11.896 | 337.976 | 164552 |
| pool · 4 | Blood | 7.680 | 12.286 | 605.027 | 456120 |
| pool · 4 | Rust | 9.411 | 13.912 | 408.541 | 1517336 |
| web-repeat · 1 | Vela | 1.743 | 2.927 | 310.703 | 164552 |
| web-repeat · 1 | Blood | 1.883 | 3.053 | 575.312 | 456120 |
| web-repeat · 1 | Rust | 2.256 | 3.425 | 372.817 | 1517336 |
| pool-repeat · 4 | Vela | 6.963 | 11.508 | 314.217 | 164552 |
| pool-repeat · 4 | Blood | 7.296 | 11.594 | 598.628 | 456120 |
| pool-repeat · 4 | Rust | 8.859 | 13.238 | 389.554 | 1517336 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

### Paired Vela notebook servers

The [server runner](../../web_versions.py) alternated the baseline and current worker builds in 40 balanced pairs per configuration. Each worker warmed up on four requests. Each measured batch served 64 new connections. The [raw observations](web-versions.json) include per-process CPU readings and assembly digests. These are diagnostic comparisons. The repeated three-language results and all losses stay in the table above.

| Workers | Baseline CPU µs/request | Current CPU µs/request | CPU change | Current faster on CPU | Baseline wall µs/request | Current wall µs/request | Wall change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 91.901 | 80.735 | -12.15% | 30/40 | 160.357 | 148.450 | -7.43% |
| 4 | 123.105 | 113.931 | -7.45% | 25/40 | 81.029 | 78.044 | -3.68% |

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
| `nbody` | 46.060 | Rust | 39.508 | 6.552 |
| `blake3_16mb` | 7.244 | Blood | 4.985 | 2.259 |
| `zstd_decompress` | 2.995 | Blood | 2.468 | 0.527 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.331 | 0.398 | 0.418 | 0.294 | 0.475 | 0.395 |
| `bytes_eq` | 0.173 | 0.176 | 0.184 | 0.144 | 0.147 | 0.156 |
| `str_split_lines` | 0.324 | 0.951 | 1.004 | 0.294 | 0.831 | 0.847 |
| `u64_to_str` | 12.868 | 21.203 | 29.837 | 11.611 | 19.809 | 26.817 |
| `str_to_u64` | 0.627 | 0.999 | 2.362 | 0.619 | 0.991 | 2.329 |
| `hex_encode` | 0.102 | 0.140 | 0.141 | 0.101 | 0.135 | 0.138 |
| `hex_decode` | 0.222 | 0.291 | 0.912 | 0.217 | 0.289 | 0.902 |
| `json_parse` | 1.236 | 2.076 | 7.834 | 1.210 | 1.978 | 7.274 |
| `blake3_16mb` | 7.419 | 4.989 | 7.402 | 7.244 | 4.985 | 7.294 |
| `arena_alloc_20k` | 0.326 | 0.345 | 0.362 | 0.325 | 0.347 | 0.358 |
| `interner_100k` | 0.748 | 0.891 | 2.868 | 0.693 | 0.824 | 2.679 |
| `bitset_and` | 0.022 | 0.057 | 0.047 | 0.023 | 0.057 | 0.051 |
| `map_u64_lookup` | 0.068 | 0.354 | 0.446 | 0.071 | 0.380 | 0.492 |
| `map_str_insert` | 2.261 | 2.517 | 4.188 | 2.461 | 2.646 | 4.423 |
| `diff_10k` | 1.069 | 2.386 | 2.125 | 1.118 | 2.386 | 2.252 |
| `str_push` | 0.074 | 0.640 | 0.398 | 0.076 | 0.552 | 0.408 |
| `map_count_words` | 6.135 | 7.951 | 9.556 | 6.252 | 7.928 | 9.448 |
| `vec_sort_str` | 0.938 | 2.237 | 2.151 | 0.954 | 2.226 | 2.183 |
| `str_join` | 12.231 | 12.751 | 15.886 | 12.951 | 13.454 | 17.203 |
| `vec_sort_u64` | 0.616 | 0.715 | 1.969 | 0.676 | 0.807 | 2.223 |
| `bytes_push` | 0.125 | 1.044 | 1.332 | 0.131 | 1.580 | 1.441 |
| `map_insert_u64` | 10.685 | 17.026 | 48.262 | 10.470 | 16.810 | 48.082 |
| `vec_index_write` | 0.0015 | 1.118 | 1.041 | 0.0015 | 1.152 | 1.027 |
| `vec_push_pop` | 0.688 | 2.886 | 5.046 | 0.718 | 2.726 | 4.542 |
| `vec_push` | 0.276 | 1.609 | 3.466 | 0.266 | 1.547 | 3.515 |
| `heapsort` | 50.908 | 58.403 | 57.585 | 54.246 | 58.244 | 58.154 |
| `nbody` | 45.616 | 67.568 | 39.151 | 46.060 | 68.849 | 39.508 |
| `particles` | 22.110 | 97.184 | 52.144 | 22.360 | 97.935 | 52.685 |
| `hashmap` | 2.983 | 3.617 | 3.511 | 3.018 | 3.359 | 3.548 |
| `ast_enum_fold` | 2.443 | 3.007 | 2.928 | 2.522 | 2.970 | 2.916 |
| `closure_hof_chain` | 0.498 | 0.752 | 0.752 | 0.499 | 0.749 | 0.748 |
| `fails_propagate` | 1.352 | 1.939 | 2.367 | 1.349 | 1.958 | 2.374 |
| `service_dispatch` | 5.997 | 5.994 | 6.004 | 5.986 | 5.987 | 5.993 |
| `alloc_churn_mixed` | 14.654 | 17.531 | 21.306 | 14.626 | 17.595 | 21.106 |
| `nested_map_vec_mut` | 4.148 | 4.807 | 4.822 | 4.144 | 4.740 | 4.788 |
| `bytes_find_any` | 8.606 | 32.957 | 9.595 | 8.613 | 33.017 | 9.574 |
| `utf8_validate_16mb` | 0.863 | 0.865 | 1.206 | 0.858 | 0.866 | 1.209 |
| `f64_parse_and_fmt` | 2.839 | 3.098 | 3.831 | 2.829 | 3.081 | 3.806 |
| `wire_varint_codec` | 6.916 | 8.226 | 9.355 | 6.962 | 8.189 | 9.306 |
| `zstd_decompress` | 2.997 | 2.477 | 2.958 | 2.995 | 2.468 | 2.974 |
| `sha256_16mb` | 5.441 | 6.414 | 6.366 | 5.449 | 6.454 | 6.373 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The hash table stores one-based indices in a zero-initialized array. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters cover floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.283 | 0.354 | 0.363 | 0.360 | 10.000 | win | win |
| u64_to_str | 11.390 | 19.499 | 106.346 | 73.895 | 208.650 | win | win |
| vec_index_write | 0.00141 | 1.002 | 1.003 | 1.001 | 7.002 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.281 | 0.339 | 0.338 | 0.338 | 10.664 | win | win |
| u64_to_str | 11.461 | 19.600 | 106.532 | 74.243 | 207.746 | win | win |
| vec_index_write | 0.0014 | 1.001 | 1.007 | 1.005 | 7.056 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.154 | 2.094 | 2.092 | 2.029 | 17.498 | win | win |
| lcg | 0.065 | 4.166 | 4.165 | 4.067 | 8.289 | win | win |
| remainder | 3.396 | 4.171 | 4.147 | 4.069 | 4.098 | win | win |
| hailstone | 1.651 | 2.082 | 2.093 | 2.048 | 6.710 | win | win |
| strings | 0.628 | 1.170 | 3.306 | 2.292 | 1.630 | win | win |
| structs | 3.121 | 3.916 | 3.865 | 3.843 | 28.635 | win | win |
| heap | 0.781 | 2.107 | 2.135 | 2.088 | 30.328 | win | win |
| modules | 0.023 | 0.791 | 0.782 | 0.764 | 16.663 | win | win |
| signed | 1.185 | 1.618 | 1.341 | 1.586 | 9.192 | win | win |
| smooth | 1.628 | 2.072 | 2.077 | 1.534 | 7.558 | win | win |
| window | 1.267 | 2.149 | 2.142 | 2.089 | 15.007 | win | win |
| counts | 0.688 | 1.282 | 2.092 | 2.333 | 2.189 | win | win |
| packets | 0.309 | 1.182 | 1.167 | 1.149 | 18.715 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.152 | 2.040 | 2.034 | win | win |
| lcg | 0.064 | 4.076 | 4.092 | win | win |
| remainder | 3.324 | 4.073 | 4.063 | win | win |
| hailstone | 1.617 | 2.036 | 2.039 | win | win |
| strings | 0.630 | 1.137 | 3.004 | win | win |
| structs | 3.048 | 3.816 | 3.811 | win | win |
| heap | 0.758 | 2.076 | 2.084 | win | win |
| modules | 0.022 | 0.772 | 0.762 | win | win |
| signed | 1.155 | 1.572 | 1.303 | win | win |
| smooth | 1.581 | 2.023 | 2.024 | win | win |
| window | 1.178 | 2.075 | 2.087 | win | win |
| counts | 0.650 | 1.181 | 1.933 | win | win |
| packets | 0.290 | 1.156 | 1.157 | win | win |

Vela vs Blood and Rust · 26 won · 0 lost · 0 inconclusive

Vela won all 26 comparisons in both runs.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 6.518 | 8.188 | 2.47 |
| cold | tokscale | 43.227 | 146.448 | 19.20 |
| warm | vela | 7.503 | 9.215 | 2.49 |
| warm | tokscale | 41.349 | 19.198 | 17.77 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.

## 30,000-row token exports

This supplemental run keeps the CPU correction for all six CLI apps. The same synthetic model export and independent price oracle were used in every language. CPU medians are in milliseconds. The Vela binary hashes matched the corresponding builds in the ten-app comparison. The larger fixture does not affect the ten-app score.

[large-tokens.json](large-tokens.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| tokens-large | 4.284 | 6.197 | 7.833 | 42.254 | 67.837 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 0 inconclusive

[large-tokens-repeat.json](large-tokens-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| tokens-large | 4.411 | 6.411 | 8.011 | 43.087 | 69.763 | win | win | win | win |

Vela vs Blood and Rust · 2 won · 0 lost · 0 inconclusive

In [40 paired launches](large-versions.json), median CPU time went from 4.941 to 4.495 ms (-9.04%). The new Vela build used less CPU in 39 pairs.
