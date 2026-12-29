# Socket I/O and worker processes

Run [the fragmented echo example](../examples/net/main.vel) and [the worker example](../examples/net/workers.vel) with the normal launcher.

```sh
./vela run examples/net/main.vel
./vela run examples/net/workers.vel
```

## One owner per socket

`import net` exposes nonblocking TCP, UDP and local byte channels. A fresh `s = net.socket()` holds no descriptor. Pass `s: Socket` for inspection or `mut s: Socket` to change state. Transfer an owner within its block with `next = move s`. Copying, escaping or borrowing the same handle twice for mutation fails at compile time. The compiler releases owned sockets on block exit, return and error propagation. A borrowed parameter remains the caller's responsibility.

```vela
import net

fn connect(mut stream: Socket, port: u64) -> Result<u64> {
    net.connect(mut stream, "127.0.0.1", port)?
    return net.wait(mut stream, true, net.now() + 2000)
}
```

Network calls below return `Result<u64>` except where noted. Use `?` to propagate failures or inspect `.ok`, `.error` and `.value`. Addresses are numeric IPv4 or IPv6. Ports must fit 16 bits. Use port zero when binding to request an available port.

| Operation | Meaning |
| --- | --- |
| `net.listen(mut s, host, port)` | Start a TCP listener. |
| `net.listenReusable(mut s, host, port)` | Start a TCP listener with `SO_REUSEADDR` set before binding. Use this for quick restarts while old connections finish closing. |
| `net.accept(mut listener, mut peer)` | Place a pending TCP connection in an empty socket. |
| `net.connect(mut s, host, port)` | Start a TCP connection. One means connected, zero means pending. Wait for write readiness to complete the connection and check its error. |
| `net.bind(mut s, host, port)` | Bind a UDP socket. |
| `net.port(s)`, `net.peerPort(s)` | Read the local or remote port. |
| `net.peerHost(s)` | Return the peer address as a text `Result`. UDP uses the most recently received datagram. |
| `net.now()` | Obtain monotonic milliseconds as a plain `u64`. |
| `net.wait(mut s, writing, deadline)` | Wait for read readiness when false, write readiness when true. Pass an absolute monotonic deadline. A ready descriptor can still return an error or EOF. |
| `net.readBatch(mut s, bytes)` | Request a TCP read batch of 1–524,288 bytes on a connected or connecting socket. Returns the requested size on success. |
| `net.read(mut s, mut buf, start, count)` | Receive up to `count` bytes. A stream requires positive capacity. Zero bytes from a stream means EOF. An empty UDP datagram is valid. |
| `net.write(mut s, buf, start, count)` | Write part or all of a byte range to a stream. Advance by the returned count. |
| `net.sendTo(mut s, buf, start, count, host, port)` | Send a single UDP datagram. |
| `net.close(mut s)` | Close and reset the handle for reuse. This returns nothing. |
| `net.cancel(mut s)` | Close the socket and terminate a live associated worker. Further I/O reports cancellation until close resets the handle. This returns nothing. |

Byte ranges use an offset and a length. The runtime verifies both against the borrowed `u8[]` before making a system call. A truncated datagram is consumed and reports `"datagram truncated"`. Discard partial data on error. Retry `"would block"` after waiting for readiness. A wait with no event by its deadline reports `"timeout"`. Keep a single deadline for the whole operation. Socket cancellation is synchronous and cooperative between calls. Use a worker to isolate an operation that needs external cancellation.

For a bulk download ending at EOF, `net.readBatch(mut peer, 65536)?` requests a 64 KiB receive low-water mark and a kernel receive queue of four batches (at least 64 KiB). Larger requests can increase the requested queue up to 2 MiB. The OS may adjust these hints. Fewer wakeups can reduce CPU time while increasing latency. A peer closing the stream makes a short final batch readable. Reads remain nonblocking and can still be partial. Keep reading until EOF. For hints above 64 KiB, an explicit `net.wait` on macOS uses a temporary kqueue filter when the actual queue has room for two batches. It waits up to one millisecond for the requested batch, then uses ordinary polling with the remaining deadline. The socket low-water mark stays capped at 64 KiB for nonblocking reads, Linux, the reactor and fallback polling. The returned size is the requested hint. A successful read can return fewer bytes.

When a batched TCP socket moves into a reactor on macOS, the reactor requests a one-byte socket low-water mark. This lets a running callback drain partial chunks. When all the tasks are batched TCP readers, a reusable kqueue waits for each requested batch up to 64 KiB. Each wait registers the current descriptors again, so a change of task or callback order cannot reuse stale positions. EOF can signal a short batch. At the next millisecond or after 16 waits, the reactor polls for a full rotation. This gives a partial batch a turn even when another reader is always ready. If a filter is unavailable, polling takes over with the remaining deadline. Mixed registrations and Linux use ordinary polling. See the [four-stream example](https://github.com/xcrap/vela-fanout/blob/main/README.md).

For request/response protocols, leave the default unchanged unless you know when the sender will flush enough data or close. A sender waiting for a response after a short message could otherwise wait until the deadline.

## Asynchronous handlers

Use a [scoped reactor](async.md) for a shared event loop over many sockets, timers and worker channels. It supports nonblocking callbacks, per-task deadlines and cancellation. The [HTTP example](../examples/async/main.vel) finishes one request while another is still arriving.

## Bounded concurrency

A named handler has type `fn(mut Socket)`. Use a standalone, single-threaded Vela parent process. Each worker uses a separate process and an independent copy of the runtime. Only bytes travel over the socket. The worker does not capture caller variables. It closes its copies of other managed sockets before invoking the callback.

- `net.spawn(mut task, handle)?` starts a child and gives the parent and child opposite ends of a nonblocking, full-duplex byte stream. The task handle must be empty.
- `net.dispatch(mut peer, handle)?` transfers a connected stream to a child. The parent's handle becomes a job. It can join or cancel the job and can no longer read or write the transferred stream.
- `code = net.join(mut task, deadline)?` waits for process exit and returns the status. A timeout leaves the job live. A signal reports an error. Read any remaining channel bytes before closing. Drain large results before joining to avoid blocking the writer.
- There are at most 16 live or unjoined workers per parent. Workers cannot start nested workers. Releasing a live job terminates and reaps its child. A forced cancellation cannot run child cleanup callbacks.

This is a process API for isolation and bounded concurrency. It assumes the parent owns child reaping. Do not fork from a threaded native host. Other native file descriptors and process privileges can be inherited. Workers provide no sandbox. For HTTPS and HTTP/3, see the [explicit libcurl adapter](../examples/transport/README.md).
