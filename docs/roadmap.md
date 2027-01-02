# Vela 0.9 roadmap

Vela targets Apple Silicon and, experimentally, GNU/Linux ARM64 and x86-64. Start with the [language guide](../README.md) and [Linux setup](linux.md). The following examples exercise the compiler and runtime directly.

```sh
./vela run examples/blobs.vel
./vela run examples/closures.vel
./vela run examples/async/main.vel
./vela run examples/async/pool.vel
./vela run examples/async/providers.vel
```

The last example needs SQLite. It runs a query in a child process, resumes a waiting TCP connection and checks the HTTP response.

## Self-hosted compiler

The default compiler on `main` now rebuilds from Vela on Linux ARM64, Linux x86-64 and Apple Silicon. The [bootstrap guide](bootstrap.md) describes the seeds for each host. Linux uses Vela's ELF linker. On Apple Silicon, Vela prepares the runtime assembly and uses Apple’s assembler, linker and SDK to build Mach-O executables. To test a project without any reference compiler fallback, run `VELA_DRIVER=self-hosted ./vela run FILE.vel`.

The Vela loader can now inspect SQLite calls and native declarations, validate their arguments and show project symbols. The compiler tracks loans on loop sources and rejects conflicting changes. The standalone optimizer now batches eligible integer recurrences and promotes locals to registers. The Vela loader supports paginated module maps. On Linux x86-64, an assembly bridge links objects and archives, calls SQLite and registers [native sockets](native.md#watching-a-native-driver-socket) with the reactor. SQLite still requires its system library. The reference host now rebuilds through three generations in Vela. The scalar WebAssembly backend and entry-file diagnostic recovery also run in Vela. Both Linux hosts build freestanding ARM64 programs with the Vela linker. The Vela optimization reporter compares checked loop rewrites. On Apple Silicon, the standalone tools now support [SQLite](native.md#sqlite). Remaining work includes general ARM64 native links, standalone SQLite on Linux ARM64, additional optimization reports, cross-file recovery and compatibility with the legacy external assembly ABI. `VELA_DRIVER=legacy` selects the Rust driver for compatibility and differential testing.

[Compile-time dependency injection](../README.md#compile-time-dependency-injection) lets entry files choose providers for the entire program. The loader checks service signatures and emits direct calls.

## HTTP and Web support

| Area | Available | Current boundary |
| --- | --- | --- |
| Binary data | [Immutable blobs](bytes.md#owned-binary-fields) in records and `Result<Blob>`, [binary file I/O](bytes.md#binary-files), owned buffer returns and checked byte ranges | A mutable `u8[]` can be borrowed or transferred. Standalone records can own [array and vector snapshots](nested-records.md) and travel inside a `Result`. |
| Handlers | [Named callbacks and scoped closures](callbacks.md), typed results and stack arguments beyond eight words | Closures can capture text, numbers, booleans and enums during a synchronous call. Deferred callbacks require static function references. |
| Async I/O | [Nonblocking TCP and UDP](network.md), a [reactor](async.md) for sockets and timers, deadlines and cancellation | A reactor handles up to 256 registrations. A blocking callback stalls the event loop. |
| Blocking work | [Background jobs](jobs.md) with completion callbacks and parked connections | A job gets its own process by default. Opt into up to 16 reusable workers with `net.pool`. Native state may persist across jobs for one provider. |
| Freestanding Linux | [Static ARM64 executables](freestanding.md), typed socket and process calls, and checked Vela memory helpers | The kernel boundary still uses assembly. TLS and QUIC run in Vela and have had no independent security audit. |
| Native adapters | [Explicit link manifests](native.md) for C sources, objects and libraries | The adapter must implement the declared ABI and honor buffer lifetimes. |

The [HTTP package](https://github.com/xcrap/vela-http/blob/main/README.md) supports HTTP/1, HTTP/2, HTTP/3, TLS and WebSockets on Apple Silicon, Linux ARM64 and Linux x86-64. Its client and [concurrent server](https://github.com/xcrap/vela-http/blob/main/CONCURRENT.md) share Vela implementations of TLS and QUIC. The HTTP API also supports [static Linux ARM64 builds](https://github.com/xcrap/vela-http/blob/main/FREESTANDING.md). The [portable notebook](https://github.com/xcrap/vela-web/blob/main/PORTABLE.md) can run with a supervised native listener or the concurrent transport. The [full Web starter](https://github.com/xcrap/vela-web/blob/main/README.md) also supports [Linux ARM64 with GNUstep](https://github.com/xcrap/vela-web/blob/main/LINUX.md).

## Changes under test

- **Compiler.** Standalone programs keep only the functions reachable from their entry point, including callback targets. The ARM64 backend can extract packed fields directly, combine scaled address calculations and pair adjacent checked stores. On Linux the [self-hosted toolchain](bootstrap.md#rebuild-the-small-compiler) compiles hosted ARM64 and x86-64 applications, including HTTP servers and reusable job pools, and reproduces the compiler, package loader and linker without C or Rust. The [general bootstrap](bootstrap.md) rebuilds 45 Vela modules twice. They cover command options, target and runtime selection, function reachability, network handler signatures, parsing, local and nested field assignments, allocation checks, native argument access, call arguments and byte-view loans, nested record layouts, typed returns, result propagation, mutable collection calls, counted loops, enum dispatch, periodic sums, repeated stores, buffer reductions, memory loop optimization, register allocation and ARM64 emission for scalar and paired operations. The seed and both stages must agree on assembly. After a reference bootstrap, `VELA_DRIVER=reference ./vela rebuild` reuses the checked Rust host to rebuild the modules without invoking Rust.
- **I/O.** Pooled jobs keep worker processes available for later calls to the same provider. A failed or interrupted job is never automatically retried. The [worker comparison](../bench/jobs/README.md) measures the cost of both modes. The [four-stream client](https://github.com/xcrap/vela-fanout/blob/main/README.md) uses batched TCP reads. On macOS, the reactor can wait for a batch on any active stream while periodically polling all readers for smaller chunks. The [single-stream client](https://github.com/xcrap/vela-netbench/blob/main/README.md) requests larger readiness batches on macOS and keeps the same 64 KiB reads.
- **Indexed loops and floating point.** Repeated fixed traversals can reuse floating-point fields in registers until the last iteration. The compiler retains a checked path for short inputs and division errors. On Linux x86-64, repeated independent row updates can use AVX2 or AVX-512 across rows, including conditional assignments. Checked indexed loops can compute two affine state updates from one snapshot. The ARM64 backend can fuse an exact power-of-two scale with an addition when the exponent check passes. The [benchmark notes](../bench/README.md#work-the-compiler-can-remove) describe the fallbacks.
- **HTTP clients.** Buffered text responses can transfer a validated allocation into an owned string. Body limits still apply to expanded data, including compressed responses.
- **Web workers.** The [portable server](https://github.com/xcrap/vela-web/blob/main/native/README.md) reserves 72 KiB for SQLite pages and [66 KiB for pooled allocations](https://github.com/xcrap/vela-sqlite/blob/main/README.md#native-web-workers) per worker. Each request still opens a fresh database connection.
- **Data processing.** [Numeric row projection](../packages/vela-json/README.md#read-unsigned-counters) validates unsigned counters while preserving source offsets for decimal prices. The JSON reader matches separators and keys together across rows. The SQLite encoder checks short fields in overlapping eight-byte groups before escaping. The [Blood ports](../bench/upstream/full/README.md) include a more compact hash table and direct evaluation of literal children in expression trees.

- **Language features.** [Loop exits](loop-control.md), [records with array and vector fields](nested-records.md), [packed 32-bit buffers](packed.md), [float buffers](float-buffers.md), [borrowed byte views](byte-views.md) and [typed background jobs](typed-jobs.md) are ready to try. The compiler can inline small nontrapping floating-point functions. [WebAssembly libraries](wasm.md) support scalar exports with no host imports.

## Remaining work

1. **Compiler.** Extend the Vela checker beyond the current collection updates to the remaining mutable calls, callbacks and statement bodies. Track ownership through control-flow joins. Extend the Vela cleanup call planner to emit final instructions. Move specialized ARM64 instructions and the rest of the driver into Vela. Rebuild the general compiler from a trusted binary without a cached Rust host. Expand self-hosted JSON checks and symbol maps to cover error recovery, suggested edits and inferred types. Compare diagnostics and generated instructions with the general compiler.
2. **Applications.** Use the [CPU results](../bench/results/v0.6-bootstrap/README.md#application-and-web-comparisons) to distinguish startup, file I/O and network wakeups from actual processing. Keep a fresh connection per request for the [notebook comparison](https://github.com/xcrap/vela-web/blob/main/bench/README.md). Test connection reuse separately, with the same changes in all three languages.
3. **Linux.** Port the remaining account and deployment adapters. Recheck failure isolation and timeouts on Linux, then measure that host separately from macOS. Keep hosted x86-64 and ARM64 results separate. The freestanding target requires ARM64.
4. **Numerical code.** The ARM64 backend schedules independent floating-point operations using dependencies across loop iterations. Measure the [remaining gaps](../bench/results/v0.6-bootstrap/README.md#full-blood-suite) on more processors. Keep binary64 rounding, reduction order and zero checks intact.
5. **Native dependencies.** Track library time separately from Vela buffer and checksum costs for compression and hashing. Check the [paired NEON provider](../bench/upstream/full/blake3.md) against stock C. Use the [BLAKE3 control](../bench/blake3-control/README.md) and [decoder checks](../bench/upstream/full/zstd.md) when comparing providers. Keep the full inputs and checksums for every pass of the 41 workloads.


## Next language work

Porting a larger program to Vela exposed these gaps. With the shared syntax tree in place, we can address them in this order. Constants, enums, exhaustive `match` and source locations for runtime errors are already available.

1. **Small additions.** The standalone compiler supports constant tables of `u64` and `f64` values. Next, produce the shortest decimal text that reads back as the same `f64`. Today `text(2.9)` prints `2.8999999999999999`.
2. **Data types.** Records now support `mut` parameters and direct array and vector field operations. Lists of records use `vector(Row)`. Nested fields with managed values remain open.
3. **Later.** Check disjoint mutable ranges for parallel loops. The experimental [`--with-gpu` flag](gpu.md) already runs independent loops over packed arrays on Apple GPUs.

## Language requests from HTTP and Web

- Support typed records, checked callbacks and a checked result carrying an owned binary blob in the native adapter ABI. The existing text result ABI and borrowed byte ranges cover only part of this use case.
- Let a suspended connection own typed state, resolve hostnames asynchronously and resume a cancellable controller. Check ownership across suspension and cancellation. Provide binary file handles. Current reactors use bounded buffers and worker processes.
- Provide opt-in compiler coverage points with stable source locations and per-worker line and branch counters. Keep uninstrumented builds free of probes. Support native cancellable async functions for handlers as a separate language feature.
- Explore generic types and interfaces, checked binding metadata and stack traces with source locations.
- Test the [native Linux x86-64 backend](linux.md#native-x86-64) on more processors. Extend the portable adapter ABI and support registry resolution with version locks. Framework adapters that use Apple APIs also need portable implementations.
