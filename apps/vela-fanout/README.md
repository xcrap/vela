# Four concurrent binary downloads

```sh
python3 apps/vela-netbench/bench.py --fanout --check
python3 apps/vela-netbench/bench.py --fanout --strict --json .build/fanout.json
```

All four connections must be established before the fixture sends anything.
Each stream has a separate connection, byte count and checksum. The clients
read to EOF and print four pairs of counts and sums. Every stream receives
the same input so completion order may vary. Each timed client processes
16 MiB plus 76 bytes in total. The recorded input digest describes one copy.

Vela uses a single [reactor](../../docs/async.md) and reads up to four
64 KiB chunks per callback. It requests a 32 KiB TCP readiness batch
and a 128 KiB kernel receive queue with [`net.readBatch`](../../docs/network.md).
On macOS, the reactor can wait for batched reads with kqueue while callbacks
continue to drain smaller chunks without waiting. A short batch falls back
to polling after at most one millisecond within the same five-second deadline.
All four Vela buffers remain 64 KiB, and every stream reads and checksums
the final partial chunk before EOF. Rust uses three scoped threads and the caller.
Blood uses three pool tasks and the caller. C uses poll and PHP uses
stream_select. Each program includes startup, connection setup, reading,
checksum, reporting and shutdown. Process CPU counts work across all threads.
The separate wall measurements include waiting for the server and other readers.
The [single-stream benchmark](../vela-netbench/README.md) describes the
13 preflight checks, 30 rounds, clocks and statistical criteria shared here.
