# Vela 0.6 roadmap

Vela targets Apple Silicon and, experimentally, GNU/Linux ARM64. Start with the [language guide](../README.md) and [Linux setup](linux.md). The following examples exercise the compiler and runtime directly.

```sh
./vela run examples/blobs.vel
./vela run examples/closures.vel
./vela run examples/async/main.vel
./vela run examples/async/pool.vel
./vela run examples/async/providers.vel
```

The last example needs SQLite. It runs a query in a child process, resumes a waiting TCP connection and checks the HTTP response.

## HTTP and Web support

| Area | Available | Current boundary |
| --- | --- | --- |
| Binary data | [Immutable blobs](bytes.md#owned-binary-fields) in records and `Result<Blob>`, owned buffer returns and checked byte ranges | A mutable `u8[]` can be borrowed or transferred. Only immutable binary values can be stored in fields or results. |
| Handlers | [Named callbacks and scoped closures](callbacks.md), typed results and stack arguments beyond eight words | Closures can capture text, numbers and booleans during a synchronous call. Deferred callbacks require static function references. |
| Async I/O | [Nonblocking TCP and UDP](network.md), a [reactor](async.md) for sockets and timers, deadlines and cancellation | A reactor handles up to 256 registrations. A blocking callback stalls the event loop. |
| Blocking work | [Background jobs](jobs.md) with completion callbacks and parked connections | A job gets its own process by default. Opt into up to 16 reusable workers with `net.pool`. Native state may persist across jobs for one provider. |
| Native adapters | [Explicit link manifests](native.md) for C sources, objects and libraries | The adapter must implement the declared ABI and honor buffer lifetimes. |

The [HTTP package](../packages/vela-http/README.md) supports HTTP/1, HTTP/2, HTTP/3, TLS and WebSockets on Apple Silicon and Linux ARM64. Its [concurrent server](../packages/vela-http/CONCURRENT.md) links a Rust transport. The [portable notebook](../packages/vela-web/PORTABLE.md) can run with a supervised native listener or the concurrent transport. Account management and release bundles in the [full Web starter](../packages/vela-web/README.md) still need macOS.

## Changes under test

- **Compiler.** Standalone programs keep only the functions reachable from their entry point, including callback targets. The ARM64 backend can extract packed fields directly, combine scaled address calculations and pair adjacent checked stores. The [first bootstrap stage](bootstrap.md) compiles the word and trivia scanner from Vela and verifies that rebuilding it produces identical assembly.
- **I/O.** Pooled jobs keep worker processes available for later calls to the same provider. A failed or interrupted job is never automatically retried. The [worker comparison](../bench/jobs/README.md) measures the cost of both modes. The [four-stream client](../apps/vela-fanout/README.md) uses batched TCP reads. On macOS, the reactor can wait for a batch on any active stream while periodically polling all readers for smaller chunks. The [single-stream client](../apps/vela-netbench/README.md) requests larger readiness batches on macOS and keeps the same 64 KiB reads.
- **Indexed loops and floating point.** Repeated fixed traversals can reuse floating-point fields in registers until the last iteration. The compiler retains a checked path for short inputs and division errors. Checked indexed loops can compute two affine state updates from one snapshot. The ARM64 backend can fuse an exact power-of-two scale with an addition when the exponent check passes. The [benchmark notes](../bench/README.md#work-the-compiler-can-remove) describe the fallbacks.
- **HTTP clients.** Buffered text responses can transfer a validated allocation into an owned string. Body limits still apply to expanded data, including compressed responses.
- **Web workers.** The [portable server](../packages/vela-web/native/README.md) reserves 72 KiB for SQLite pages and [32 KiB for small allocations](../packages/vela-sqlite/README.md#native-web-workers) per worker. Each request still opens a fresh database connection.
- **Data processing.** [Numeric row projection](../packages/vela-json/README.md#read-unsigned-counters) validates unsigned counters while preserving source offsets for decimal prices. The JSON reader matches separators and keys together across rows. The SQLite encoder checks short fields in overlapping eight-byte groups before escaping. The [Blood ports](../bench/upstream/full/README.md) include a more compact hash table and direct evaluation of literal children in expression trees.

## Remaining work

1. **Compiler.** Extend the [bootstrap checks](bootstrap.md) to token boundaries for numbers, strings and operators. Match source positions and diagnostics on malformed input before replacing more of the Rust lexer.
2. **Applications.** Use the [CPU results](../bench/results/v0.6-parallel/README.md#which-cpu-comparisons-still-need-work) to distinguish startup, file I/O and network wakeups from actual processing. Keep a fresh connection per request for the [notebook comparison](../packages/vela-web/bench/README.md). Test connection reuse separately, with the same changes in all three languages.
3. **Linux.** Port the remaining account and deployment adapters. Recheck failure isolation and timeouts on Linux, then measure that host separately from macOS. ARM64 is the supported instruction set.
4. **Numerical code.** To close the [n-body gap](../bench/results/v0.6-parallel/README.md#largest-remaining-elapsed-time-gaps), measure the remaining time spent moving values between SIMD lanes and testing denominators. The compiler already groups independent square roots and divisions in pairs and schedules them ahead of their consumers. Preserve binary64 rounding, reduction order and all checks. Keep the ordinary loop when independence is uncertain.
5. **Native dependencies.** Track library time separately from Vela buffer and checksum costs for compression and hashing. Keep the full end-to-end inputs and checksums for both measurements of all 41 workloads.


## Language requests from HTTP and Web

- Support a checked native result carrying an owned binary blob. The existing text result ABI and borrowed byte ranges cover only part of this use case.
- Let a suspended connection own typed state and resume a cancellable controller. Current reactors use bounded buffers and worker processes. Integrate TLS and QUIC through trusted transport adapters.
- Extend records with nested values and chained field access. Explore generic types and interfaces, checked binding metadata and stack traces with source locations.
- Support native x86-64 Linux code generation, a portable adapter ABI and registry resolution with version locks. Framework adapters that use Apple APIs also need portable implementations.
