# Vela 0.5 roadmap

Vela targets Apple Silicon and, experimentally, GNU/Linux ARM64. Start with the [language guide](../README.md) and [Linux setup](linux.md). The following examples exercise the compiler and runtime directly.

```sh
./vela run examples/blobs.vel
./vela run examples/closures.vel
./vela run examples/async/main.vel
./vela run examples/async/providers.vel
```

The last example needs SQLite. It runs a query in a child process, resumes a waiting TCP connection and checks the HTTP response.

## HTTP and Web support

| Area | Available | Current boundary |
| --- | --- | --- |
| Binary data | [Immutable blobs](bytes.md#owned-binary-fields) in records and `Result<Blob>`, owned buffer returns and checked byte ranges | A mutable `u8[]` can be borrowed or transferred. Only immutable binary values can be stored in fields or results. |
| Handlers | [Named callbacks and scoped closures](callbacks.md), typed results and stack arguments beyond eight words | Closures can capture text, numbers and booleans during a synchronous call. Deferred callbacks require static function references. |
| Async I/O | [Nonblocking TCP and UDP](network.md), a [reactor](async.md) for sockets and timers, deadlines and cancellation | A reactor handles up to 256 registrations. A blocking callback stalls the event loop. |
| Blocking work | [Background jobs](jobs.md) with completion callbacks and parked connections | Each job starts a process. A single-threaded parent can manage up to 16 live or unjoined workers. |
| Native adapters | [Explicit link manifests](native.md) for C sources, objects and libraries | The adapter must implement the declared ABI and honor buffer lifetimes. |

The [HTTP package](../packages/vela-http/README.md) supports HTTP/1, HTTP/2, HTTP/3, TLS and WebSockets on macOS. Its [concurrent server](../packages/vela-http/CONCURRENT.md) links a Rust transport. Linux supports `net`, `http.get`, `http.post` and `http.serve`. The [portable notebook](../packages/vela-web/PORTABLE.md) runs on both platforms. The [full Web starter](../packages/vela-web/README.md) targets macOS.

## Next priorities

1. Measure the cost of starting a process for each job and evaluate reusable workers. Keep failure isolation, cancellation and ownership checks in the comparison.
2. Extend Linux coverage to the full HTTP server and Web framework. Run matched application benchmarks on Linux before drawing performance conclusions there.
3. Profile SQLite preparation, row encoding and transport separately. Keep the fresh connection per request in the [notebook comparison](../packages/vela-web/bench/README.md). Test connection reuse separately across all three languages.
4. Use the [benchmark results](../bench/results/v0.5/README.md) to identify repeatable gaps. Check register spills, memory traffic and generated code against scalar implementations before enabling new optimizations.
