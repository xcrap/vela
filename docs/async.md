# Asynchronous socket and worker handlers

`import net` gives a program a cooperative event loop. One thread can drive up to 256 registrations per reactor for sockets, timers and worker processes. At most 16 worker processes can be live or unjoined across the parent. A callback runs until it returns, so keep each invocation short. Put blocking work such as a database call in an [isolated worker](network.md#bounded-concurrency). The loop uses `poll` on macOS and Linux. When all registrations are batched TCP readers, macOS can also use [kqueue read filters](network.md). It does not create threads or preempt a callback.

```sh
./vela run examples/async/main.vel
./vela run examples/async/jobs.vel
./vela run examples/async/providers.vel
```

[The HTTP example](../examples/async/main.vel) sends two requests to a loopback listener. A client pauses after its first eight bytes. The [route](../examples/async/routes.vel) keeps its progress while the second request completes. The program validates both HTTP responses and prints `served 2` then `served 1`. Its deliberately fixed request shape demonstrates partial reads and writes for one route. Use an HTTP parser for untrusted requests.

[The jobs example](../examples/async/jobs.vel) drains two workers' binary replies and awaits each exit before checking its status. It prints `42` twice.

The [provider example](../examples/async/providers.vel) sends an HTTP response over a parked TCP connection after a background SQLite query. See [background jobs](jobs.md) for admission limits, deadlines, cancellation and resuming sockets.

## API

```vela
q = net.reactor()
net.schedule(mut q, mut listener, 0, false, deadline, 0, routes.incoming)?
while net.pending(q) > 0 { net.step(mut q, deadline)? }
```

Create a local `Reactor` with `net.reactor()`. Pass a shared or exclusive loan, or transfer ownership with `other = move q` inside the declaring block. The compiler releases all pending registrations at scope exit, including when a call propagates an error. Each key is a unique `u64` within one reactor. Both zero and the maximum word are valid. Reuse a key after the corresponding task ends.

| Call | Effect |
| --- | --- |
| `net.schedule(mut q, mut s, key, writing, deadline, bytes, handler)?` | Transfer the live descriptor and any worker to the reactor. Leave `s` empty and reusable. On error the caller keeps the original resources. Set `writing` to true for nonblocking connect or output, false for input or listeners. A dispatched worker without a channel waits for exit. |
| `net.at(mut q, key, deadline, handler)?` | Register a one-shot timer. Its callback gets an empty socket, zero bytes and eight state words. |
| `net.id(q)` | Get a nonzero process-local identity. It survives moves and stays the same in callbacks. When tracking a registration, save both the identity and the key. Check the identity before cancelling because another reactor can reuse the same key. |
| `net.pending(q)` | Get a plain count, including any running callback. |
| `net.step(mut q, until)?` | Wait until one callback can run and return its key. Ready registrations rotate in round-robin order. The step reports `"empty reactor"` with no work or `"timeout"` if no task is ready by `until`. A step timeout preserves registrations. |
| `net.abort(mut q, key)?` | Synchronously remove a pending registration, close its socket and terminate and reap any live worker. Cancellation skips its callback. An unknown key reports `"unknown task"`. |

The four checked calls return `Result<u64>` with the task key on success. Use absolute deadlines such as `net.now() + 5000` in monotonic milliseconds. `net.step(mut q, net.now())` polls without waiting. An expired task receives a final callback even if its descriptor is also ready. A step does not extend any task deadline. When consecutive TCP readers are ready together, each can use its own readiness hint once on its turn. The reactor checks the task deadline again before dispatch and discards the hint on cancellation. A batch size is a readiness hint. The callback can receive a smaller chunk or EOF, including when a peer closes mid-batch. Always honor the actual byte count and handle `"would block"`. Process exit checks use `waitid` without consuming the status, with a maximum requested sleep of one millisecond between checks while awaiting an exit.

## Handler contract

```vela
fn handle(mut q: Reactor, mut s: Socket, mut data: u8[], mut state: u64[], key: u64, event: u64) -> u64 {
    if event != net.readable() { return net.done() }
    chunk = net.read(mut s, mut data, 0, data.len)
    if chunk.error == "would block" { return net.readable() }
    if !chunk.ok || chunk.value == 0 { return net.done() }
    state[0] = state[0] + chunk.value
    return net.readable()
}
```

Register a named Vela function with the exact signature above. The example consumes stream chunks and requires a nonzero byte capacity. Each task owns a zero-initialized buffer and eight zeroed `u64` state slots. These survive across events. Each buffer is limited to 1 MiB and the reactor allows 16 MiB total. Bounds checks and exclusive borrows apply normally. No callback keeps a pointer into the registering function’s stack.

| Event | Meaning |
| --- | --- |
| `net.readable()` | Attempt to accept or read. Handle EOF and retry a would-block result. |
| `net.writable()` | A pending connection has succeeded or a socket may accept more bytes. Check the returned byte count. |
| `net.expired()` | Task deadline reached. Terminal. |
| `net.failed()` | Connect or readiness check failed. Terminal. A stream may also report an I/O error directly in a read or write. |
| `net.exited()` | Worker can be reaped with `net.join(mut s, net.now())`. Terminal. |
| `net.timer()` | Timer reached its deadline. Terminal. |
| `net.resumed()` | A parked socket received a reply. The byte count is in `state[7]`. |

Return `net.done()` to release the task. After a read or write event return `net.readable()` or `net.writable()` to wait again with the same data and deadline. To await a worker after draining its reply, return `net.exited()`. To pause the task until an explicit `net.resume` or its deadline, return `net.park()`. A resumed callback may rearm the socket normally. A terminal callback always releases the task. An invalid action on a read or write event ends the task and reports `"invalid task action"`.

A callback can schedule additional tasks or cancel other tasks. It cannot recursively step the same reactor or abort its own active registration. Return `net.done()` for the latter. A callback that blocks, loops indefinitely or calls `fail` affects the entire event-loop process. Use a separate worker for isolation.
