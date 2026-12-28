# Background jobs for Web and HTTP

A [reactor](async.md) can run named CPU or blocking I/O jobs in short-lived worker processes. The parent stays available to process timers and socket events. The [provider example](../examples/async/providers.vel) parks a TCP stream, queries SQLite in a worker and checks the HTTP response on the original connection.

```sh
./vela run examples/async/providers.vel
python3 packages/vela/tests/jobs.py
```

## Submit work

```vela
import net

fn render(name: string) -> Result {
    return success("Hello, " + name)
}

fn finish(mut q: Reactor, key: u64, reply: Result) {
    if reply.ok { print(reply.value) } else { print(reply.error) }
}

fn main() {
    q = net.reactor()
    net.limit(mut q, 2)?
    end = net.now() + 5000
    net.submit(mut q, 1, "Pico", end, render, finish)?
    while net.pending(q) > 0 { net.step(mut q, end)? }
}
```

`net.submit(mut q, key, payload, deadline, run, complete)?` checks the key and available memory, retains the payload and returns the registered key. Jobs begin on the next step when capacity is available. The deadline covers both queue time and execution. All deadlines use absolute monotonic milliseconds.

- `run` has type `fn(string) -> Result`. The child receives a private copy of the input. Its text result travels over a private byte channel. Input and output are each limited to 65,536 bytes of UTF-8. Use JSON for structured values or the [duplex channel API](network.md#bounded-concurrency) for binary data. Each job counts its input and 65,544 bytes of reply capacity against the 16 MiB reactor budget.
- `complete` has type `fn(mut Reactor, u64, Result)`. It runs in the parent and can submit work, cancel other jobs or resume parked tasks. The parent invokes it once on success, provider error, abnormal worker exit, startup failure or timeout. A queued job that expires gets a timeout callback without starting a child.
- Both callbacks must have static lifetimes. A [scoped closure](callbacks.md#scoped-captures) cannot be retained in this queue.
- `net.limit(mut q, count)?` sets the number of concurrent jobs for one reactor. The default is four. Values outside 1–16 and limits below the current number of running jobs are rejected. `net.running(q)` counts the reactor’s live job slots. `net.pending(q)` counts all registrations including queued jobs and the active callback. Up to 16 live or unjoined processes are shared across all reactors, `net.spawn` and `net.dispatch`.
- `net.abort(mut q, key)?` removes a queued job or terminates and reaps a running worker. Explicit cancellation and scope cleanup skip completion callbacks. Cancelling a job cannot undo external effects already committed by the worker.

## Deliver a provider reply

A socket callback can register a job under a separate key and return `net.park()`. The reactor keeps that task’s buffer, state and original deadline while ignoring socket readiness. The provider completion callback calls `net.resume(mut q, socketKey, reply)?`. A successful resume copies UTF-8 bytes into the task buffer at offset zero, writes their length into `state[7]` and returns the socket key. The next event for that task is `net.resumed()` unless the deadline has expired. Use exactly the first `state[7]` bytes. The rest of the buffer still contains its previous data. A response exceeding the registered capacity is rejected without modifying the task.

Only parked sockets can be resumed. Distinguish each live client and provider with unique keys, and avoid reusing a client key while a previous job may still reply. A parked client’s disconnect is observed after rearming for I/O. Use a finite deadline and cancel pending work when the client expires.

## Process boundary

Each job starts a separate process. Use a single-threaded parent that owns child reaping. Open database connections and other native resources inside the worker. Native handles and process privileges can be inherited. A worker cannot spawn another worker. This API provides isolation from a provider’s process exit, with no sandbox. Completion and socket callbacks still run synchronously in the parent. Keep them short and handle their errors explicitly.
