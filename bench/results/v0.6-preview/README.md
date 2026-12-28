# Vela 0.6 initial development measurements

**Superseded by the [corrected development build](../v0.6/README.md).** The first candidate passed the benchmark fixtures but could reject valid JSON when whitespace increased after a cached colon. These samples predate the JSON fix and the short-key dictionary changes. They are preserved for review and excluded from the corrected build’s scores.

Apple M4 Pro · macOS 27.2.1 · blood 0.0.24 (store vintage #e480e909) · rustc 1.98.1 (48a229cea 2026-09-01) · Apple clang version 21.0.0 (clang-2100.5.3.3) · PHP 8.6.0

**The strict performance gate failed.** Vela won 15 of 20 application comparisons twice. All 41 official Blood checksums matched in both runs. Vela had the lowest elapsed time on 36 workloads in the first run, 36 in the repeat and 35 in both.

| CPU comparisons with Blood and Rust | Run | Won | Lost | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| Apps including HTTP and TCP | 1 | 16 | 0 | 4 |
| Apps including HTTP and TCP | 2 | 17 | 0 | 3 |
| Notebook server | 1 | 0 | 0 | 4 |
| Notebook server | 2 | 0 | 0 | 4 |
| Three Blood workloads | 1 | 6 | 0 | 0 |
| Three Blood workloads | 2 | 6 | 0 | 0 |
| Vela kernels | 1 | 21 | 0 | 5 |
| Vela kernels | 2 | 21 | 0 | 5 |

Timings were collected on macOS, with separate correctness checks on Linux ARM64. A strict win requires at least a 3% reduction in median CPU time and a significant paired sign test after correction for multiple comparisons. Losses use the reverse rule. All other outcomes are inconclusive. The kernel run paired with the C and PHP replay is listed first. JSON files include collection times. Lower is faster. Verdicts are from Vela’s perspective. See [methodology](../../README.md). Run `python3 bench/audit.py bench/results/v0.6` from the repository root to replay the paired comparisons and full workload medians.

## Reusable process workers

The [Vela-only jobs comparison](../../jobs/README.md) runs 128 short text transformations with a limit of four workers. Across 25 randomized pairs, fresh processes took **74.496 ms** and the reusable pool took **7.616 ms** in median elapsed time. The pool was faster in 24 pairs. This measures small jobs in fresh launches. It does not compare the pool with Blood or Rust. [All pairs](jobs.json).

## What 0.6 changes

- The compiler uses ARM64 bit-field extraction and scaled addressing for eligible expressions. The AST evaluator handles literal children directly. A differential test checks the resulting tree operations against a separate scalar reference.
- The hash table stores indices into the original input. This halves its storage, while retaining full key comparisons, insertion order, hash, capacity and probe order. Every lookup is folded in the original sequence.
- The JSON reader can match an exact separator and key together for a repeated row. It checks every value. SQLite checks the first and last eight bytes of short fields with overlapping vector loads before choosing the direct copy path. Ordinary parsing and escaping remain available.
- [Fanout](../../../apps/vela-fanout/README.md) requests larger socket queues and fewer wakeups. This can trade elapsed time for less CPU work. The single-stream client uses standard settings. All payloads and checksum checks stay the same.
- [Bootstrap](../../../docs/bootstrap.md) verifies a second compiler using the Vela scanner. Measurements use the normal driver. [Linux ARM64](../../../docs/linux.md) has separate native correctness checks. The measured binaries ran on Apple Silicon.

### What the trials ruled out

The AST change removes recursive calls on literal children. The hash table still checks full keys in the original input. Issuing extra hash probes in batches cost more than keeping a single index per slot. The retained version uses sequential lookup order. All changes to the Vela ports are separate from the untouched Blood and Rust programs.

Changing the order of arithmetic in service dispatch and trying different UTF-8 batch sizes did not show a reliable improvement. Neither path received a new specialized implementation. N-body still needs a way to keep vector registers live between loop iterations without reordering checks. No hand-coded n-body path is in the compiler. Trials with different compiler flags for the existing BLAKE3 and zstd libraries failed to close the gap, so their original builds remain in place. Small changes in these medians can reflect run variability.

### Wire codec follow-up

The same 250,000 records were allocated, encoded and decoded in each invocation. The [wire test](../../upstream/full/test_wire.py) checks payload bytes independently of the official checksum.

| Run | Vela ms | Blood ms | Rust ms | Vela vs faster rival |
| --- | ---: | ---: | ---: | ---: |
| 0.5 run 1 | 6.982 | 8.327 | 9.501 | -16.2% |
| 0.5 run 2 | 6.868 | 8.198 | 9.291 | -16.2% |
| 0.6 run 1 | 7.200 | 8.729 | 9.903 | -17.5% |
| 0.6 run 2 | 7.073 | 8.571 | 9.735 | -17.5% |

The mean of the two Vela wire medians rose from 6.925 ms to 7.136 ms across the two sessions (+3.1%). Blood and Rust also took longer in the later session. Vela retained a 17.5% elapsed-time lead over the faster rival in both 0.6 runs.

The decimal formatter was **fmt 12.2.1**. Both runs used the same compiler and adapter sources.

- Lower than Blood in both elapsed-time runs on 36 of 41 workloads.
- Lower than Rust in both elapsed-time runs on 37 of 41 workloads.
- Still missing a repeated lead over both rivals on `bytes_eq`, `blake3_16mb`, `map_str_insert`, `nbody`, `utf8_validate_16mb`, `zstd_decompress`.

### Close elapsed-time results

These rows were within 3% of the faster rival in at least one run. A negative percentage favors Vela. The official workload table uses elapsed time, so small leads contribute to the count of lowest medians but do not establish strict CPU wins.

| Workload | First run | Repeat |
| --- | ---: | ---: |
| `bytes_eq` | +0.731% | -1.924% |
| `map_str_insert` | +0.485% | +0.926% |
| `hashmap` | -2.944% | -13.033% |
| `service_dispatch` | -0.140% | -0.484% |
| `utf8_validate_16mb` | -0.447% | +0.564% |

## What changed since the previous 0.5 run

The [previous results](../v0.5-wire/README.md) and this snapshot used the same 41 published checksums. Vela placed first in both runs on 34 workloads previously and 35 here. Repeated application wins changed from 13 to 15 out of 20. These are separate sessions on the same host. Before-and-after shifts are descriptive, particularly for process startup and network timings.

- New leads over both rivals — `ast_enum_fold`, `hashmap`, `service_dispatch`.
- Previous leads that did not repeat — `bytes_eq`, `map_str_insert`.
- Gained repeated application wins — `fanout` vs Blood, `fanout` vs Rust, `tcp` vs Blood.
- Lost repeated application wins — `http-patch` vs Rust.

### Previously unfinished workloads

A lead requires lower elapsed-time medians than both rivals in both sessions of the current comparison. Each difference below is relative to that run’s faster rival. Negative values favor Vela. This table includes every workload where the previous comparison lacked a repeated lead.

| Workload | First run | Repeat | Led both times |
| --- | ---: | ---: | --- |
| `blake3_16mb` | +46.84% | +46.75% | no |
| `nbody` | +21.99% | +24.73% | no |
| `hashmap` | -2.94% | -13.03% | yes |
| `ast_enum_fold` | -14.66% | -3.06% | yes |
| `service_dispatch` | -0.14% | -0.48% | yes |
| `utf8_validate_16mb` | -0.45% | +0.56% | no |
| `zstd_decompress` | +20.78% | +24.95% | no |

Vela gained a repeated lead on 3 of the 7 previously unfinished rows. 2 of the previous 34 repeated leads did not carry over.

## Which CPU comparisons still need work?

Each cell shows Vela’s median CPU difference relative to its rival, then faster pairs divided by all non-tied pairs. Negative percentages favor Vela. **Margin** means Vela fell short of the 3% reduction. **Pairs** means the corrected sign test did not establish a consistent Vela lead. One win is insufficient for a repeated win. The [gap report](../../../apps/vela-dashboard/gaps.py) uses the original thresholds and excludes descriptive wall times.

| Workload | Rival | First run | Repeat |
| --- | --- | --- | --- |
| `tokens` | Blood | -11.09% · 24/30 · win | -14.96% · 22/30 · pairs |
| `expenses` | Blood | -1.74% · 19/30 · margin + pairs | -2.28% · 19/30 · margin + pairs |
| `expenses` | Rust | -2.22% · 23/30 · margin + pairs | -3.12% · 21/30 · pairs |
| `http-patch` | Rust | -4.87% · 22/30 · pairs | -9.01% · 26/30 · win |
| `tcp` | Rust | -6.23% · 21/30 · pairs | -6.38% · 24/30 · win |
| `web_notes` | Blood | +0.51% · 9/24 · margin + pairs | +0.83% · 11/24 · margin + pairs |
| `web_notes` | Rust | -0.59% · 11/24 · margin + pairs | +0.92% · 11/24 · margin + pairs |
| `web_notes_4` | Blood | +5.01% · 8/24 · margin + pairs | +3.05% · 9/24 · margin + pairs |
| `web_notes_4` | Rust | +0.84% · 12/24 · margin + pairs | +0.04% · 13/24 · margin + pairs |
| `signed` | Rust | +2.70% · 2/24 · margin + pairs | +2.25% · 6/24 · margin + pairs |
| `smooth` | Blood | +1.09% · 2/24 · margin + pairs | +0.76% · 10/24 · margin + pairs |
| `smooth` | Rust | +1.20% · 4/24 · margin + pairs | +0.41% · 8/24 · margin + pairs |
| `window` | Blood | -0.04% · 12/24 · margin + pairs | -0.19% · 13/24 · margin + pairs |
| `window` | Rust | +0.85% · 4/24 · margin + pairs | +0.69% · 10/24 · margin + pairs |

### Application costs

Each time below is the midpoint of the two run medians for Vela, in milliseconds. Changes in CPU time include process startup. A negative change is faster. Build times are the mean of two builds using a prebuilt compiler. Runtime object generation increases cold compiler work and lets normal macOS builds discard unused runtime functions. Executable sizes come from the first run of each pair.

| App | Previous CPU | Current CPU | Change | Previous build | Current build | Previous bytes | Current bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| textstat | 2.364 | 2.749 | +16.3% | 57.282 | 77.643 | 35,272 | 35,272 |
| ledger | 2.930 | 3.208 | +9.5% | 58.187 | 70.505 | 35,352 | 35,352 |
| manifest | 2.016 | 2.296 | +13.9% | 69.047 | 74.634 | 53,832 | 53,832 |
| balance | 8.688 | 8.834 | +1.7% | 57.996 | 64.751 | 36,504 | 36,504 |
| tokens | 1.510 | 1.793 | +18.7% | 83.987 | 81.244 | 70,968 | 70,968 |
| expenses | 9.697 | 10.978 | +13.2% | 102.644 | 113.914 | 90,504 | 90,504 |
| http | 5.931 | 6.763 | +14.0% | 57.997 | 66.018 | 35,688 | 35,688 |
| http-patch | 6.207 | 7.249 | +16.8% | 60.135 | 66.668 | 73,288 | 73,288 |
| tcp | 2.331 | 2.701 | +15.8% | 60.823 | 66.832 | 53,288 | 53,288 |
| fanout | 4.681 | 4.105 | -12.3% | 60.550 | 75.512 | 70,888 | 71,064 |

The Tokens export app parses ordinary cost fields directly from validated JSON offsets. Decimal values with exponents or longer fractions still go through the general exact conversion. Tests cover half-up rounding, large inputs and malformed data. The separate offline discovery test below uses an isolated synthetic home. Competitor implementations and timed inputs are unchanged.

### Paired Vela builds

Nine of ten application medians were higher in the 0.6 session than in the earlier 0.5 session. To check for regressions, the [paired runner](../../versions.py) rebuilt both versions and interleaved them on identical fixtures. It recorded [40 pairs per app](versions.json) after warming up each build once. Each version went first in 20 pairs. The runner verified every answer and checked the SQLite rows after every import.

Eight 0.6 medians were lower in this direct comparison, and two were higher. None of the ten differences met both the 3% margin and the corrected paired sign test. Four executables were byte-for-byte identical between versions. Their timing changes illustrate the variation across launches. The repeated wins over Blood and Rust measure a different comparison.

| App | 0.5 CPU ms | 0.6 CPU ms | Change | 0.6 faster | Same binary |
| --- | ---: | ---: | ---: | ---: | --- |
| textstat | 2.820 | 2.804 | -0.57% | 21/40 | yes |
| ledger | 3.522 | 3.493 | -0.81% | 23/40 | yes |
| manifest | 2.292 | 2.195 | -4.21% | 22/40 | no |
| balance | 9.328 | 9.256 | -0.77% | 19/40 | no |
| tokens | 1.954 | 1.940 | -0.69% | 20/40 | no |
| expenses | 10.635 | 10.661 | +0.24% | 25/40 | no |
| http | 6.822 | 6.735 | -1.27% | 27/40 | yes |
| http-patch | 7.154 | 7.143 | -0.15% | 22/40 | yes |
| tcp | 2.547 | 2.592 | +1.77% | 17/40 | no |
| fanout | 3.732 | 3.596 | -3.62% | 26/40 | no |

### Changes in the 41 Blood workloads

The Vela times below average the two elapsed-time medians in each snapshot. All rows are included in order of time saved per invocation. Separate run medians and competitor timings appear below.

| Workload | Previous ms | Current ms | Change | Lowest in both now |
| --- | ---: | ---: | ---: | --- |
| `hashmap` | 3.625 | 3.277 | -9.6% | yes |
| `ast_enum_fold` | 3.016 | 2.703 | -10.4% | yes |
| `particles` | 22.316 | 22.101 | -1.0% | yes |
| `fails_propagate` | 1.380 | 1.372 | -0.6% | yes |
| `str_split_lines` | 0.285 | 0.281 | -1.4% | yes |
| `service_dispatch` | 6.075 | 6.073 | -0.0% | yes |
| `hex_decode` | 0.219 | 0.218 | -0.2% | yes |
| `bitset_and` | 0.022 | 0.022 | -0.3% | yes |
| `vec_index_write` | 0.0015 | 0.0015 | +0.0% | yes |
| `arena_alloc_20k` | 0.327 | 0.327 | +0.0% | yes |
| `map_u64_lookup` | 0.067 | 0.067 | +0.3% | yes |
| `str_push` | 0.073 | 0.073 | +0.3% | yes |
| `hex_encode` | 0.097 | 0.097 | +0.3% | yes |
| `bytes_push` | 0.127 | 0.129 | +1.0% | yes |
| `vec_sum_i64` | 0.290 | 0.291 | +0.5% | yes |
| `closure_hof_chain` | 0.503 | 0.509 | +1.1% | yes |
| `vec_push` | 0.261 | 0.267 | +2.4% | yes |
| `bytes_eq` | 0.146 | 0.153 | +4.4% | no |
| `str_to_u64` | 0.614 | 0.621 | +1.2% | yes |
| `vec_sort_u64` | 0.618 | 0.627 | +1.4% | yes |
| `vec_sort_str` | 0.913 | 0.926 | +1.5% | yes |
| `utf8_validate_16mb` | 0.870 | 0.885 | +1.7% | no |
| `interner_100k` | 0.704 | 0.728 | +3.5% | yes |
| `json_parse` | 1.213 | 1.240 | +2.2% | yes |
| `diff_10k` | 1.087 | 1.131 | +4.0% | yes |
| `alloc_churn_mixed` | 15.021 | 15.065 | +0.3% | yes |
| `vec_push_pop` | 0.695 | 0.742 | +6.8% | yes |
| `u64_to_str` | 11.646 | 11.734 | +0.8% | yes |
| `map_count_words` | 5.724 | 5.823 | +1.7% | yes |
| `nested_map_vec_mut` | 4.271 | 4.381 | +2.6% | yes |
| `map_str_insert` | 2.441 | 2.557 | +4.8% | no |
| `zstd_decompress` | 3.018 | 3.151 | +4.4% | no |
| `f64_parse_and_fmt` | 2.845 | 3.015 | +6.0% | yes |
| `blake3_16mb` | 7.266 | 7.436 | +2.3% | no |
| `sha256_16mb` | 5.439 | 5.614 | +3.2% | yes |
| `wire_varint_codec` | 6.925 | 7.136 | +3.1% | yes |
| `str_join` | 12.339 | 12.627 | +2.3% | yes |
| `map_insert_u64` | 10.407 | 10.708 | +2.9% | yes |
| `bytes_find_any` | 8.720 | 9.069 | +4.0% | yes |
| `nbody` | 49.019 | 49.558 | +1.1% | no |
| `heapsort` | 55.328 | 56.464 | +2.1% | yes |

## Applications · median process CPU in milliseconds

Each invocation starts a new process and includes startup, computation, I/O and exit. [Six CLI apps](../../../apps/README.md), [two HTTP clients](../../../apps/vela-httpbench/README.md) and [single and concurrent binary clients](../../../apps/vela-netbench/README.md) ran in separate 30-round suites. TCP connects to a loopback server and counts and sums 4,194,323 binary bytes through EOF. Tokens validates a common JSON export and projects six source offsets per record. Expenses imports and queries data through SQLite. The reports include build costs, wall time and peak memory. PHP includes script compilation at startup.

[apps.json](apps.json), [http.json](http.json), [structured.json](structured.json), [tcp.json](tcp.json), [fanout.json](fanout.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.671 | 4.029 | 6.245 | 4.176 | 54.120 | win | win | win | win |
| ledger | 3.043 | 3.602 | 3.582 | 3.449 | 74.012 | win | win | win | win |
| manifest | 2.281 | 2.728 | 2.923 | 10.036 | 49.520 | win | win | win | win |
| balance | 8.588 | 9.059 | 9.095 | 8.790 | 49.529 | win | win | inconclusive | win |
| tokens | 1.712 | 1.925 | 2.018 | 3.362 | 45.802 | win | win | win | win |
| expenses | 11.450 | 11.653 | 11.710 | 13.656 | 58.105 | inconclusive | inconclusive | win | win |
| http | 6.929 | 7.338 | 7.288 | 7.218 | 48.986 | win | win | win | win |
| http-patch | 6.795 | 7.347 | 7.144 | 7.097 | 47.958 | win | inconclusive | win | win |
| tcp | 2.582 | 2.870 | 2.753 | 2.495 | 48.426 | win | inconclusive | inconclusive | win |
| fanout | 3.606 | 5.481 | 4.865 | 3.872 | 52.775 | win | win | inconclusive | win |

Vela vs Blood and Rust · 16 won · 0 lost · 4 inconclusive


### Application repeat

[apps-repeat.json](apps-repeat.json), [http-repeat.json](http-repeat.json), [structured-repeat.json](structured-repeat.json), [tcp-repeat.json](tcp-repeat.json), [fanout-repeat.json](fanout-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust | vs C | vs PHP |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| textstat | 2.826 | 4.243 | 6.485 | 4.261 | 54.614 | win | win | win | win |
| ledger | 3.372 | 3.942 | 3.846 | 3.728 | 76.779 | win | win | win | win |
| manifest | 2.312 | 2.898 | 2.986 | 10.412 | 50.334 | win | win | win | win |
| balance | 9.080 | 9.559 | 9.463 | 9.204 | 52.809 | win | win | inconclusive | win |
| tokens | 1.873 | 2.203 | 2.252 | 3.702 | 47.862 | inconclusive | win | win | win |
| expenses | 10.505 | 10.750 | 10.843 | 12.505 | 54.709 | inconclusive | inconclusive | win | win |
| http | 6.598 | 7.123 | 7.032 | 7.256 | 48.054 | win | win | win | win |
| http-patch | 7.703 | 8.447 | 8.466 | 8.325 | 51.918 | win | win | win | win |
| tcp | 2.820 | 3.114 | 3.011 | 2.660 | 48.890 | win | win | inconclusive | win |
| fanout | 4.604 | 6.346 | 5.654 | 4.907 | 60.215 | win | win | inconclusive | win |

Vela vs Blood and Rust · 17 won · 0 lost · 3 inconclusive

Vela won 15 of 20 comparisons twice. The remaining 5 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `textstat`, `ledger`, `manifest`, `balance`, `http`, `http-patch`, `tcp`, `fanout`.
- Repeated wins against Rust on `textstat`, `ledger`, `manifest`, `balance`, `tokens`, `http`, `fanout`.

Vela had lower median CPU time than both rivals on 10 of 10 apps in both runs. The strict comparison also requires a sufficient margin and consistent paired results.

### Concurrent downloads · CPU and elapsed milliseconds

| Run | Vela CPU | Vela elapsed | Blood CPU | Blood elapsed | Rust CPU | Rust elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.5 run 1 | 5.197 | 11.853 | 5.254 | 8.699 | 5.337 | 12.861 |
| 0.5 run 2 | 4.165 | 8.364 | 5.364 | 8.024 | 5.184 | 12.597 |
| 0.6 run 1 | 3.606 | 7.232 | 5.481 | 7.806 | 4.865 | 7.890 |
| 0.6 run 2 | 4.604 | 9.422 | 6.346 | 9.266 | 5.654 | 9.225 |

## Persistent SQLite notebook server

Each request opens a fresh loopback connection, reads 20 of 1,009 synthetic notes and checks the same JSON response. Vela uses its example router, controller, model and generic row encoder. This measures the portable notebook server. Blood and Rust use dedicated handlers with the same C transport and SQLite library. All three implementations use the same nonblocking transport and open a fresh SQLite connection for each request. The [method](../../../packages/vela-web/bench/README.md) checks 12 cases per language with one worker and 20 with four workers. Each run uses 24 balanced batches of 64 timed requests.

Medians in microseconds per request. Server CPU adds the work of all worker processes. Wall time divides the client batch duration by 64. In the concurrent run this measures inverse throughput. Individual requests can take longer.

| Workers / clients | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web · 1 / 1](web.json) | 94.735 | 94.256 | 95.293 | inconclusive | inconclusive | 168.591 | 167.317 | 165.553 |
| [pool · 4 / 4](pool.json) | 127.143 | 121.072 | 126.084 | inconclusive | inconclusive | 68.795 | 68.425 | 69.218 |
| [web-repeat · 1 / 1](web-repeat.json) | 91.440 | 90.687 | 90.611 | inconclusive | inconclusive | 159.740 | 159.474 | 159.212 |
| [pool-repeat · 4 / 4](pool-repeat.json) | 123.009 | 119.368 | 122.955 | inconclusive | inconclusive | 69.385 | 77.726 | 76.157 |

Vela won 0 of 4 comparisons twice. The remaining 4 comparisons had inconclusive or changing verdicts.


### Server startup and compilation · milliseconds

| Workers | Language | Startup CPU | Startup wall | Build wall | Binary bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| web · 1 | Vela | 2.257 | 3.671 | 337.681 | 147704 |
| web · 1 | Blood | 2.263 | 3.791 | 624.869 | 456008 |
| web · 1 | Rust | 2.714 | 4.242 | 412.576 | 1517224 |
| pool · 4 | Vela | 7.813 | 12.604 | 327.672 | 147704 |
| pool · 4 | Blood | 7.975 | 12.711 | 615.718 | 456008 |
| pool · 4 | Rust | 9.704 | 14.554 | 398.052 | 1517224 |
| web-repeat · 1 | Vela | 2.155 | 3.735 | 329.069 | 147704 |
| web-repeat · 1 | Blood | 2.201 | 3.630 | 627.397 | 456008 |
| web-repeat · 1 | Rust | 2.682 | 4.214 | 412.303 | 1517224 |
| pool-repeat · 4 | Vela | 8.083 | 12.999 | 336.407 | 147704 |
| pool-repeat · 4 | Blood | 8.247 | 13.280 | 627.383 | 456008 |
| pool-repeat · 4 | Rust | 9.993 | 15.093 | 416.945 | 1517224 |

Build time is one observation with prebuilt compilers. Startup is measured per launch. Neither counts toward request CPU verdicts.

## All 41 Blood BVR workloads · median wall time in milliseconds

The [pinned Blood v0.0.24 suite and local ports](../../upstream/full/README.md) ran at their original sizes in all six language orders. Each cell is the median of six process medians, five calls per process. Fixture generation, startup and compilation are excluded. This elapsed-time comparison has no strict CPU verdict.

### First run · [samples](full.json)

Vela had the lowest elapsed-time median on **36 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `service_dispatch`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `utf8_validate_16mb`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 37, equal on 0 and higher on 4.
- Against Rust the Vela median was lower on 37, equal on 0 and higher on 4.

### Repeat · [samples](full-repeat.json)

Vela had the lowest elapsed-time median on **36 of 41** workloads, including library-assisted rows.

`vec_sum_i64`, `bytes_eq`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `service_dispatch`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

- Against Blood the Vela median was lower on 37, equal on 0 and higher on 4.
- Against Rust the Vela median was lower on 38, equal on 0 and higher on 3.

Vela had the lowest median in both runs on `vec_sum_i64`, `str_split_lines`, `u64_to_str`, `str_to_u64`, `hex_encode`, `hex_decode`, `json_parse`, `arena_alloc_20k`, `interner_100k`, `bitset_and`, `map_u64_lookup`, `diff_10k`, `str_push`, `map_count_words`, `vec_sort_str`, `str_join`, `vec_sort_u64`, `bytes_push`, `map_insert_u64`, `vec_index_write`, `vec_push_pop`, `vec_push`, `heapsort`, `particles`, `hashmap`, `ast_enum_fold`, `closure_hof_chain`, `fails_propagate`, `service_dispatch`, `alloc_churn_mixed`, `nested_map_vec_mut`, `bytes_find_any`, `f64_parse_and_fmt`, `wire_varint_codec`, `sha256_16mb`.

### Largest remaining elapsed-time gaps

These five rows cost the most extra milliseconds per call relative to the faster rival in the repeat. Input sizes differ, so the list prioritizes time spent in this suite.

| Workload | Vela ms | Faster rival | Rival ms | Gap ms |
| --- | ---: | --- | ---: | ---: |
| `nbody` | 50.826 | Rust | 40.747 | 10.079 |
| `blake3_16mb` | 7.643 | Blood | 5.208 | 2.435 |
| `zstd_decompress` | 3.214 | Blood | 2.572 | 0.642 |
| `map_str_insert` | 2.594 | Blood | 2.570 | 0.024 |
| `utf8_validate_16mb` | 0.884 | Blood | 0.879 | 0.00496 |

### All results

| Workload | Vela | Blood | Rust | Repeat Vela | Repeat Blood | Repeat Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vec_sum_i64` | 0.286 | 0.432 | 0.416 | 0.297 | 0.407 | 0.433 |
| `bytes_eq` | 0.152 | 0.151 | 0.152 | 0.153 | 0.156 | 0.162 |
| `str_split_lines` | 0.277 | 0.872 | 0.897 | 0.284 | 0.962 | 0.886 |
| `u64_to_str` | 11.648 | 19.884 | 26.934 | 11.820 | 20.453 | 27.619 |
| `str_to_u64` | 0.618 | 0.976 | 2.276 | 0.625 | 0.999 | 2.392 |
| `hex_encode` | 0.096 | 0.134 | 0.138 | 0.099 | 0.143 | 0.142 |
| `hex_decode` | 0.213 | 0.285 | 0.899 | 0.224 | 0.291 | 0.919 |
| `json_parse` | 1.221 | 1.962 | 7.369 | 1.259 | 2.003 | 7.621 |
| `blake3_16mb` | 7.229 | 4.923 | 7.221 | 7.643 | 5.208 | 7.640 |
| `arena_alloc_20k` | 0.318 | 0.337 | 0.355 | 0.336 | 0.348 | 0.367 |
| `interner_100k` | 0.676 | 0.819 | 2.620 | 0.781 | 0.864 | 2.796 |
| `bitset_and` | 0.023 | 0.054 | 0.047 | 0.022 | 0.054 | 0.047 |
| `map_u64_lookup` | 0.067 | 0.353 | 0.473 | 0.068 | 0.361 | 0.452 |
| `map_str_insert` | 2.521 | 2.509 | 4.251 | 2.594 | 2.570 | 4.389 |
| `diff_10k` | 1.119 | 2.399 | 2.101 | 1.143 | 2.403 | 2.070 |
| `str_push` | 0.072 | 0.585 | 0.395 | 0.075 | 0.642 | 0.397 |
| `map_count_words` | 5.805 | 7.415 | 8.839 | 5.841 | 7.455 | 8.856 |
| `vec_sort_str` | 0.925 | 2.230 | 2.165 | 0.928 | 2.168 | 2.125 |
| `str_join` | 12.552 | 13.057 | 15.767 | 12.703 | 13.328 | 16.349 |
| `vec_sort_u64` | 0.634 | 0.732 | 2.054 | 0.620 | 0.725 | 2.066 |
| `bytes_push` | 0.129 | 1.250 | 1.342 | 0.128 | 1.379 | 1.416 |
| `map_insert_u64` | 10.569 | 16.373 | 48.642 | 10.846 | 16.605 | 49.995 |
| `vec_index_write` | 0.0015 | 1.115 | 1.000 | 0.0015 | 1.148 | 1.022 |
| `vec_push_pop` | 0.680 | 2.659 | 4.370 | 0.804 | 2.838 | 4.684 |
| `vec_push` | 0.262 | 1.495 | 3.204 | 0.272 | 1.642 | 3.409 |
| `heapsort` | 52.880 | 58.322 | 57.925 | 60.048 | 70.822 | 66.031 |
| `nbody` | 48.289 | 67.870 | 39.583 | 50.826 | 70.678 | 40.747 |
| `particles` | 21.842 | 97.429 | 52.405 | 22.360 | 99.767 | 53.855 |
| `hashmap` | 3.171 | 3.267 | 3.390 | 3.383 | 3.891 | 4.295 |
| `ast_enum_fold` | 2.484 | 2.970 | 2.910 | 2.921 | 3.039 | 3.013 |
| `closure_hof_chain` | 0.503 | 0.765 | 0.767 | 0.515 | 0.770 | 0.779 |
| `fails_propagate` | 1.360 | 1.972 | 2.394 | 1.385 | 1.982 | 2.425 |
| `service_dispatch` | 6.014 | 6.022 | 6.028 | 6.131 | 6.188 | 6.161 |
| `alloc_churn_mixed` | 14.905 | 18.291 | 21.225 | 15.225 | 18.328 | 21.800 |
| `nested_map_vec_mut` | 4.287 | 5.020 | 5.015 | 4.474 | 5.260 | 5.206 |
| `bytes_find_any` | 9.077 | 34.317 | 9.970 | 9.060 | 34.411 | 10.162 |
| `utf8_validate_16mb` | 0.886 | 0.890 | 1.263 | 0.884 | 0.879 | 1.242 |
| `f64_parse_and_fmt` | 3.042 | 3.268 | 4.161 | 2.988 | 3.227 | 4.021 |
| `wire_varint_codec` | 7.200 | 8.729 | 9.903 | 7.073 | 8.571 | 9.735 |
| `zstd_decompress` | 3.087 | 2.556 | 3.062 | 3.214 | 2.572 | 3.191 |
| `sha256_16mb` | 5.608 | 6.633 | 6.552 | 5.620 | 6.622 | 6.590 |

The Vela ports reserve space for numeric maps and known-size key sequences. Reused immutable keys can share their storage and hash. Range lookup checks every key. Numeric sorting partitions medium arrays by their high bits and uses full radix passes for skewed buckets. Signed heapsort moves children up into the hole. String sorting operates on shared references and short nonescaping joins can reuse a stack slot. Repeated literal pushes fill every byte in batches up to each length observation. All input generation and checksums remain at their original sizes.

The compiler can process independent integer rows with paired NEON instructions. Nested floating-point loops keep their evaluation order with a checked scalar fallback. Byte codecs can inline short checked helpers. The compiler can expand up to eight levels of guarded tagged recursion and combine pure conditional reductions with selects. In service dispatch the port chooses between two specialized loops before processing the stream. The hash table stores one-based indices in a zero-initialized array. Mixed allocations and nested grouping use Vela vector rows. Every ring replacement still creates four independent payloads.

Isolated vector appends can reserve once. A wrapping sum of popped words can read the suffix in forward order. JSON uses a validated preorder stream. Fixed-stride numeric loops use checked cursors, and the backend can combine independent word operations with SIMD. The compiler fuses pairwise bit operations with population counts when the temporary cannot escape. It retains allocation and short-input handling while avoiding intermediate array traffic. The native adapters still cover byte equality, floating-point conversions, BLAKE3, CommonCrypto SHA-256 and zstd. These rows include library performance. See the [port notes](../../upstream/full/README.md).

## Three BVR workloads · median CPU in milliseconds

The [five-language suite](../../upstream/README.md) checks 48 cases per language, including original checksums, and uses 24 balanced rounds. PHP uses process CPU and native languages use thread CPU. Rust formats with `to_string` here and a stack `itoa` buffer in the full suite. All rows use four million source iterations.

[upstream.json](upstream.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.291 | 0.366 | 0.367 | 0.364 | 10.925 | win | win |
| u64_to_str | 11.729 | 20.166 | 109.557 | 75.811 | 215.638 | win | win |
| vec_index_write | 0.00143 | 1.027 | 1.047 | 1.024 | 7.296 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela reads every word in the vector sum with four streams on a single thread. Formatting materializes the digits and uses a vector suffix for eligible large unsigned numbers. For indexed writes, a general proof removes overwritten stores and only the final 4,096 execute. The published checksum checks two slots. Separate compiler tests digest every slot across different masks.

### Strict BVR repeat

[upstream-repeat.json](upstream-repeat.json)

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 0.299 | 0.402 | 0.408 | 0.394 | 11.163 | win | win |
| u64_to_str | 12.022 | 20.469 | 111.328 | 77.557 | 218.043 | win | win |
| vec_index_write | 0.00145 | 1.050 | 1.043 | 1.062 | 7.566 | win | win |

Vela vs Blood and Rust · 6 won · 0 lost · 0 inconclusive

Vela won all 6 comparisons in both runs.

## Vela kernels · median CPU in milliseconds

All 819 preflight cases and all timed outputs matched an independent C reference. Each kernel ran for 24 balanced rounds. C and PHP replayed the same 312 inputs separately. Native timings use thread CPU and PHP uses process CPU. [Optimizer details](../../README.md) explain the recurrence reductions, periodic sums and other transformations that reduce executed work. The packet kernel transfers a heap buffer and decodes each record through a typed result. Its byte generator updates sixteen lanes in parallel for complete blocks and preserves the exact final 64-bit state.

| Workload | Vela | Blood | Rust | C | PHP | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.152 | 2.028 | 2.022 | 2.109 | 17.448 | win | win |
| lcg | 0.063 | 4.055 | 4.053 | 4.164 | 9.017 | win | win |
| remainder | 3.300 | 4.057 | 4.059 | 4.199 | 4.278 | win | win |
| hailstone | 1.603 | 2.037 | 2.043 | 2.076 | 6.901 | win | win |
| strings | 0.666 | 1.151 | 3.042 | 2.385 | 1.683 | win | win |
| structs | 3.050 | 3.795 | 3.808 | 3.922 | 29.386 | win | win |
| heap | 0.750 | 2.064 | 2.086 | 2.143 | 31.438 | win | win |
| modules | 0.022 | 0.766 | 0.758 | 0.775 | 17.038 | win | win |
| signed | 1.343 | 1.569 | 1.307 | 1.633 | 9.463 | win | inconclusive |
| smooth | 2.040 | 2.018 | 2.015 | 1.571 | 7.705 | inconclusive | inconclusive |
| window | 2.091 | 2.092 | 2.073 | 2.148 | 15.166 | inconclusive | inconclusive |
| counts | 0.643 | 1.174 | 1.952 | 2.448 | 2.253 | win | win |
| packets | 0.289 | 1.147 | 1.148 | 1.179 | 19.282 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Raw measurements in [kernels.json](kernels.json), [extra.json](extra.json).

### Independent kernel run

[repeat.json](repeat.json)

| Workload | Vela | Blood | Rust | vs Blood | vs Rust |
| --- | ---: | ---: | ---: | --- | --- |
| fib | 0.154 | 2.066 | 2.068 | win | win |
| lcg | 0.065 | 4.112 | 4.150 | win | win |
| remainder | 3.384 | 4.139 | 4.149 | win | win |
| hailstone | 1.641 | 2.077 | 2.081 | win | win |
| strings | 0.613 | 1.162 | 3.115 | win | win |
| structs | 3.089 | 3.863 | 3.861 | win | win |
| heap | 0.762 | 2.088 | 2.112 | win | win |
| modules | 0.022 | 0.783 | 0.769 | win | win |
| signed | 1.359 | 1.592 | 1.329 | win | inconclusive |
| smooth | 2.064 | 2.049 | 2.056 | inconclusive | inconclusive |
| window | 2.123 | 2.127 | 2.108 | inconclusive | inconclusive |
| counts | 0.669 | 1.214 | 1.992 | win | win |
| packets | 0.299 | 1.167 | 1.174 | win | win |

Vela vs Blood and Rust · 21 won · 0 lost · 5 inconclusive

Vela won 21 of 26 comparisons twice. The remaining 5 comparisons had inconclusive or changing verdicts.

- Repeated wins against Blood on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `signed`, `counts`, `packets`.
- Repeated wins against Rust on `fib`, `lcg`, `remainder`, `hailstone`, `strings`, `structs`, `heap`, `modules`, `counts`, `packets`.

## Local token discovery

The [synthetic comparison](../../../apps/vela-tokens/BENCH.md) used tokscale 4.27.2 offline. Both commands reported 1,024 messages, 846,872 tokens and USD 1.345104 at the fixture rates. These are synthetic inputs from two clients. This comparison covers the models report only. The session cache was absent on the first invocation and available on the second. File system caches were left intact.

| Cache | Tool | CPU ms | Wall ms | Peak MiB |
| --- | --- | ---: | ---: | ---: |
| cold | vela | 6.282 | 7.855 | 2.51 |
| cold | tokscale | 46.901 | 147.155 | 19.20 |
| warm | vela | 6.472 | 8.170 | 2.50 |
| warm | tokscale | 37.244 | 17.223 | 17.80 |

[12 paired runs and fixture digests](tokens.json). No personal histories are included.
