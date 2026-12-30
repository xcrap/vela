# Task groups

Use `import taskgroup` to run a named worker on several inputs concurrently. Each call owns a private [reactor](async.md) and waits for every worker to exit before returning. You can collect results in input order or race for the first reply.

Run the [island names example](../examples/async/race.vel).

```sh
./vela run examples/async/race.vel
```

The ordered result is always `4, 8`, the byte lengths of Pico and Terceira. Either worker can win the race. If Pico wins, cleanup reports task 1 cancelled and the result is 4.

```vela
// Each worker has its own process. Cleanup runs in the parent after
// every worker in the group has exited, including cancelled siblings.
import net
import taskgroup

fn size(payload: string) -> Result<u64> {
    return success(payload.len)
}

fn cleanup(key: u64, cancelled: bool) {
    if cancelled { print("Cancelled task " + text(key)) }
}

fn main() {
    islands = stringVector()
    push(mut islands, "Pico")
    push(mut islands, "Terceira")
    sizes = vector()
    taskgroup.allValues(islands, net.now() + 5000, size, mut sizes, cleanup)?
    print("In order: " + text(sizes[0]) + ", " + text(sizes[1]))

    winner = taskgroup.raceValue(islands, net.now() + 5000, size, cleanup)?
    print("First result: " + text(winner))
}
```

## Choose a result

Pass a `stringVector` of inputs and a named `run` function of type `fn(string) -> Result<u64>`. Each task's key is its zero-based input index. All four calls return `Result<u64>`.

- `taskgroup.allValues(inputs, deadline, run, mut out, cleanup)` appends values to a `vector` in input order and returns the count appended. The first worker error cancels unfinished work. Any failure leaves `out` unchanged.
- `taskgroup.raceValue(inputs, deadline, run, cleanup)` returns the first reply, including a failure.
- `taskgroup.all(inputs, deadline, run, complete, cleanup)` delivers replies in completion order and returns the task count. A worker error goes to `complete` and the other tasks continue.
- `taskgroup.race(inputs, deadline, run, complete, cleanup)` cancels the other tasks before calling `complete` once. It returns the winning key even when that worker failed.

An empty input produces a count of zero for both all calls. Both race calls return `failure("empty race")`. A worker that exits without replying produces a failed reply.

## Parent callbacks and cancellation

Both callbacks run synchronously in the parent and accept [scoped captures](callbacks.md#scoped-captures).

- `complete(key: u64, reply: Result<u64>)` receives each delivered reply. Check `reply.ok` before using `reply.value`.
- `cleanup(key: u64, cancelled: bool)` runs once per accepted input, in input order, after the parent has reaped every worker in the group. A failed reply counts as delivered. Only tasks without a delivered reply have `cancelled` set to true.

Cancellation removes queued tasks without starting them and terminates running workers. Put required cleanup in the parent. Worker destructors may never run, and cancellation cannot undo external writes. Keep callbacks short. Calling `fail` in the parent ends the program and can interrupt cleanup.

## Deadlines and limits

Use an absolute monotonic deadline such as `net.now() + 5000` for five seconds. Queue time counts. At expiry the group stops accepting replies, cancels remaining work and returns `failure("timeout")` after cleanup. The deadline cannot interrupt a running parent callback.

Each group runs up to four workers at once and shares the parent's [16 worker slots](jobs.md) with other jobs. A worker cannot start another worker. Each input is limited to 65,536 bytes and consumes its length plus 65,544 bytes of the reactor's 16 MiB budget. The group submits all inputs before starting workers. If submission fails, cleanup still runs for every earlier input the reactor accepted.
