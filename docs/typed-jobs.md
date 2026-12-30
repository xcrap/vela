# Typed background jobs

`net.submitWord` runs a named provider in an isolated [background job](jobs.md) and delivers a typed `Result<u64>` to a completion callback in the parent. It uses the same reactor, deadlines, concurrency limit, [reusable pool](jobs.md#reuse-workers) and cancellation as `net.submit`. Only the reply payload type changes. Success travels as one raw 8-byte word, so zero and the maximum word arrive unchanged and the parent never has to parse number text.

```vela
import net

fn measure(path: string) -> Result<u64> {
    if path == "" { return failure("empty path") }
    return success(path.len)
}

fn finish(mut q: Reactor, key: u64, reply: Result<u64>) {
    if reply.ok { print(text(key) + " = " + text(reply.value)) } else { print(reply.error) }
}

fn main() {
    q = net.reactor()
    end = net.now() + 5000
    net.submitWord(mut q, 1, "Açores", end, measure, finish)?
    while net.pending(q) > 0 { net.step(mut q, end)? }
}
```

## Contract

`net.submitWord(mut q, key, payload, deadline, run, complete)?` returns the registered key.

- `run` has type `fn(string) -> Result<u64>`. It runs in a worker process with a private copy of `payload`, limited to 65,536 bytes of UTF-8. A `failure(...)` message is limited like a text reply.
- `complete` has type `fn(mut Reactor, u64, Result<u64>)` and runs in the parent during `net.step`. It may submit work, abort other jobs or resume parked sockets. It cannot propagate errors with `?`, so check each result it gets.
- Both must be named functions with static lifetimes. A closure or a function with another signature is rejected at check time with a `type_mismatch` diagnostic that names the expected callback type.
- Text and typed jobs can share one reactor and one pool. A pooled worker only serves the provider it started with, so a text provider and a word provider never share a process.

## Read the last typed reply

On the standalone compiler, `net.lastWord(q)` returns the most recent `Result<u64>` delivered to this reactor. Before the first word completion it returns `failure("no word reply")`. The value is available to the completion callback and after the step returns. A text job leaves it unchanged. [Task groups](taskgroup.md) use a private reactor to associate the key from each step with that step’s reply.

## Completion and cancellation

Each submitted key gets **at most one** completion. It gets **exactly one** completion unless it is cancelled:

| Outcome | `reply` |
| --- | --- |
| Provider returns `success(n)` | `ok`, `value == n` |
| Provider returns `failure(msg)` | error `msg` |
| Worker calls `fail`, crashes or exits early | error `"worker ended without a reply"` |
| Deadline reached while queued or running | error `"timeout"` |
| Worker could not start | the startup error |
| Malformed frame | error `"incomplete worker reply"` |

`net.abort(mut q, key)?` removes a queued job or terminates and reaps its worker. No completion callback runs. Leaving the reactor's scope cleans up the same way. A duplicate live key is rejected at submission. Aborting cannot undo effects the worker has already committed.

## Isolation

The worker owns its input and the parent owns the reply. Only the length-framed bytes cross the private socket pair, and no memory is shared between processes. The reply is copied out of the task buffer before the worker is returned to the pool or reaped. The parent then calls `complete` and releases the error text when it returns.

## Scope

This is a callback-based step toward typed suspension, not general `async`/`await`. Only `Result<u64>` replies are available beyond the existing text `Result`. To send structured data, encode it as text with `net.submit`, or return a handle such as a row ID as a word. Providers cannot stream partial data back. For incremental binary channels, use the [duplex worker API](network.md#bounded-concurrency).

Run the focused tests with `python3 packages/vela/tests/jobs.py -k typed`. The cases live in `packages/vela/tests/typed_jobs.py`.
