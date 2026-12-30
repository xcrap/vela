# Background jobs for Web and HTTP

A [reactor](async.md) can run named CPU or blocking I/O jobs in isolated worker processes. Each job gets a fresh process by default. A [reusable pool](#reuse-workers) can handle repeated requests for the same provider. The parent stays available to process timers and socket events. The [provider example](../examples/async/providers.vel) parks a TCP stream, queries SQLite in a worker and checks the HTTP response on the original connection.

```sh
./vela run examples/async/providers.vel
./vela run examples/async/pool.vel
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
- `net.submitWord` takes the same arguments and delivers a `Result<u64>` instead of text. See [typed jobs](typed-jobs.md).

Use [task groups](taskgroup.md) for a set of workers that share a deadline. The group waits for all results or cancels losing workers in a race. Each accepted task has a cleanup callback in the parent.

## Reuse workers

Call `net.pool(mut q, count)?` before stepping the reactor. Existing submissions and completion callbacks work unchanged. The [pool example](../examples/async/pool.vel) queues two calls to the same provider. Setting the limit to one makes them run in order.

```vela
q = net.reactor()
net.pool(mut q, 1)?
end = net.now() + 5000
net.submit(mut q, 1, "Pico", end, render, finish)?
net.submit(mut q, 2, "Faial", end, render, finish)?
while net.pending(q) > 0 { net.step(mut q, end)? }
```

- A size of 1–16 sets the reactor's concurrency limit and enables reuse. Workers start on demand. A worker only accepts calls for its original reactor and provider. The parent chooses the completion callback for each call. Call `net.pool(mut q, 0)?` to release idle workers and restore fresh processes with the last concurrency limit. Changing pool mode or size this way requires no running jobs. Queued work uses the mode in effect when it starts.
- `net.limit` still adjusts concurrency while jobs run. Lowering it releases excess idle workers. Idle workers count toward the shared 16-process limit, but other providers, reactors, `net.spawn` and `net.dispatch` can reclaim idle slots. `net.running` counts busy jobs only. Leaving reactor scope terminates and reaps busy and idle processes.
- The first job receives its input at fork. Later calls send a length and UTF-8 bytes over a private socket. A partial write or reply resumes on readiness. Each child owns its input, runs one call at a time and releases the input and result before the next call. The existing per-job limits apply.
- A provider returning `failure(...)` may serve the next request. Aborting a running job, reaching its deadline or losing the worker discards that process. The next job can start a replacement. A failed or interrupted job is never replayed automatically, because it may already have written to a database or file.
- `net.workerId()` returns the process ID in a worker and zero in the parent. Use it for diagnostics only. The operating system can recycle IDs.

Use fresh workers when calls need fresh native state. A pooled process can retain native globals, caches, descriptors or other side effects across requests. Keep request data local and clean up resources inside each provider call. An idle process does not see changes to the parent's environment after fork.

See the [optional worker comparison](../bench/jobs/README.md) to measure both modes with the same executable.

## Deliver a provider reply

A socket callback can register a job under a separate key and return `net.park()`. The reactor keeps that task’s buffer, state and original deadline while ignoring socket readiness. The provider completion callback calls `net.resume(mut q, socketKey, reply)?`. A successful resume copies UTF-8 bytes into the task buffer at offset zero, writes their length into `state[7]` and returns the socket key. The next event for that task is `net.resumed()` unless the deadline has expired. Use exactly the first `state[7]` bytes. The rest of the buffer still contains its previous data. A response exceeding the registered capacity is rejected without modifying the task.

Only parked sockets can be resumed. Distinguish each live client and provider with unique keys, and avoid reusing a client key while a previous job may still reply. A parked client’s disconnect is observed after rearming for I/O. Use a finite deadline and cancel pending work when the client expires.

## Process boundary

Use a single-threaded parent that owns child reaping. Open database connections and other native resources inside the worker. Native handles and process privileges can be inherited. A worker cannot spawn another worker. This API provides isolation from a provider’s process exit, with no sandbox. Completion and socket callbacks still run synchronously in the parent. Keep them short and handle their errors explicitly.
