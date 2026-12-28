# Vela 0.6 application integration check

The [main comparison](../README.md) isolates the performance changes against `0dad4bb`. This follow-up applies the same compiler, runtime and client changes to `5313a81`, which also includes newer HTTP and Web code. Each strict comparison requires at least a 3% reduction in median CPU time and a paired sign test with correction for multiple comparisons. Elapsed times include waiting. All measurements used Apple Silicon macOS. Timings are separate from the four passes of the 41 Blood workloads. The newer toolchain produced byte-for-byte identical ARM64 assembly for that suite. All 439 Python checks and 18 Rust tests in the macOS verification run passed.

The [compiler verification](kernels.json) used all 819 preflight cases and 24 balanced rounds per kernel. Its strict CPU results were 26 wins, 0 losses and 0 inconclusive comparisons.

## Fresh processes in milliseconds

| Suite | Workload | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [apps](apps.json) | textstat | 2.360 | 3.826 | 6.013 | win | win | 3.803 | 5.247 | 7.322 |
| [apps](apps.json) | ledger | 3.270 | 3.813 | 3.757 | win | win | 4.954 | 5.394 | 5.428 |
| [apps](apps.json) | manifest | 2.179 | 2.672 | 2.859 | win | win | 4.445 | 4.687 | 4.832 |
| [apps](apps.json) | balance | 8.662 | 9.252 | 9.219 | win | win | 11.485 | 12.145 | 12.233 |
| [apps](apps.json) | tokens | 2.156 | 2.450 | 2.474 | win | win | 3.893 | 4.122 | 4.220 |
| [apps](apps.json) | expenses | 10.748 | 11.195 | 11.249 | inconclusive | win | 13.559 | 13.887 | 14.324 |
| [http](http.json) | http | 6.557 | 7.029 | 6.739 | win | inconclusive | 11.289 | 11.610 | 11.266 |
| [structured](structured.json) | http-patch | 6.681 | 7.159 | 7.137 | win | win | 11.084 | 11.728 | 11.950 |
| [tcp](tcp.json) | tcp | 3.040 | 3.821 | 3.602 | win | win | 6.065 | 7.788 | 6.884 |
| [fanout](fanout.json) | fanout | 4.724 | 6.792 | 6.264 | win | win | 9.947 | 10.876 | 11.441 |
| [apps-repeat](apps-repeat.json) | textstat | 2.974 | 4.593 | 6.976 | win | win | 4.518 | 6.201 | 8.663 |
| [apps-repeat](apps-repeat.json) | ledger | 4.165 | 4.881 | 4.937 | win | inconclusive | 6.003 | 6.847 | 6.990 |
| [apps-repeat](apps-repeat.json) | manifest | 2.549 | 3.043 | 3.192 | win | win | 4.249 | 4.759 | 4.894 |
| [apps-repeat](apps-repeat.json) | balance | 9.371 | 9.881 | 10.113 | inconclusive | win | 12.211 | 12.742 | 12.968 |
| [apps-repeat](apps-repeat.json) | tokens | 2.018 | 2.321 | 2.389 | win | win | 3.623 | 4.043 | 4.081 |
| [apps-repeat](apps-repeat.json) | expenses | 11.046 | 11.558 | 11.666 | win | inconclusive | 13.743 | 14.423 | 14.404 |
| [http-repeat](http-repeat.json) | http | 6.019 | 6.632 | 6.428 | win | win | 10.901 | 11.706 | 12.066 |
| [structured-repeat](structured-repeat.json) | http-patch | 6.877 | 7.444 | 7.471 | win | win | 11.383 | 12.250 | 12.795 |
| [tcp-repeat](tcp-repeat.json) | tcp | 2.350 | 2.921 | 2.796 | win | win | 5.053 | 5.420 | 5.340 |
| [fanout-repeat](fanout-repeat.json) | fanout | 4.631 | 6.800 | 6.037 | win | win | 11.000 | 12.139 | 12.228 |

Across both CPU runs, Vela recorded 15 repeated wins and 0 repeated losses in 20 comparisons with Blood and Rust. 0 stayed inconclusive and 5 changed verdict. Times are in milliseconds.

## Notebook server in microseconds per request

The portable notebook opens a new SQLite connection per request. Server CPU includes all workers. The wall column measures batch duration divided by 64 requests, an inverse throughput measure. The pool uses four workers. These timings do not characterize tail latency or the production Web supervisor.

| Suite | Workload | Vela CPU | Blood CPU | Rust CPU | vs Blood | vs Rust | Vela wall | Blood wall | Rust wall |
| --- | --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| [web](web.json) | web_notes | 70.119 | 85.307 | 84.053 | win | win | 132.380 | 148.678 | 149.092 |
| [pool](pool.json) | web_notes_4 | 107.591 | 124.433 | 128.353 | win | win | 92.792 | 99.903 | 101.020 |
| [web-repeat](web-repeat.json) | web_notes | 75.891 | 90.312 | 89.995 | win | win | 142.775 | 156.890 | 157.777 |
| [pool-repeat](pool-repeat.json) | web_notes_4 | 109.145 | 123.318 | 118.532 | win | win | 74.171 | 87.793 | 87.998 |

Across both CPU runs, Vela recorded 4 repeated wins and 0 repeated losses in 4 comparisons with Blood and Rust. 0 stayed inconclusive and 0 changed verdict. Times are in microseconds per request.

## Native library cost breakdown

This separate diagnostic reproduces the Vela assembly digest from the full suite. Instrumented C wrappers measure time before the native adapter, time in the adapter, and time from its return through the checksum and cleanup. Each boundary reads the monotonic clock and process minor page-fault count. The probes add overhead. These timings are wall-clock observations in microseconds, outside the CPU verdicts.

Each row ran in 12 processes with five checked calls each. First and later calls are separate populations. The fault columns give median minor faults in the corresponding stage. Each column has its own median. Stage medians need not sum to the median total.

| Workload | Calls | Setup µs | Faults | Native µs | Faults | Finish µs | Faults |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| zstd_decompress | first | 1.79 | 1 | 2940.21 | 269 | 566.96 | 0 |
| zstd_decompress | later | 23.46 | 0 | 2707.21 | 0 | 583.29 | 0 |
| blake3_16mb | first | 0.46 | 0 | 7985.42 | 1 | 0.48 | 0 |
| blake3_16mb | later | 0.25 | 0 | 7793.33 | 0 | 0.42 | 0 |

The BLAKE3 adapter uses the standard C implementation with ARM64 NEON. For Zstandard, the finish stage folds the decompressed bytes and frees the destination. The probe does not isolate a rival implementation, so it cannot attribute the gap to a particular difference in either library.

[All diagnostic samples](codec-costs.json) · [Probe instructions](../../../README.md#native-library-costs)

A [preliminary probe](initial-costs.json) instrumented temporary copies of the adapters directly. Each array groups the calls by process. The six fields are elapsed nanoseconds and minor faults, in pairs for setup, adapter and finish. The later wrapper measurement above also preserves the source and build digests.
