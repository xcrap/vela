# Parallel batches

Use `import batch` to run one function over many items, usually file paths, in several worker processes. Results reach the caller one at a time and always in input order. The order of the output does not depend on the number of workers or on which one finishes first.

Run the [search](../examples/batch/search.vel) and [checksum](../examples/batch/checksums.vel) examples.

```sh
./vela run examples/batch/search.vel -- "fn socketBegin" packages/vela/src
./vela run examples/batch/checksums.vel -- docs
```

```vela
import batch

fn lines(path: string) -> Result {
    data = readBlob(path)?
    count = 0
    for b in data { if b == 10 { count = count + 1 } }
    return success(text(count) + " " + path)
}

fn main() {
    paths = stringVector()
    push(mut paths, "README.md")
    push(mut paths, "missing.md")
    push(mut paths, "docs/batch.md")
    failed = batch.mapText(paths, 0, lines, fn[](i, reply) {
        if reply.ok { print(reply.value) } else { print(reply.error) }
    })?
    print(text(failed) + " failed")
}
```

## Choose a call

All four calls take the items, a worker count and a `work` function that receives one item. They return the number of items that failed. Each item gets exactly one call to `deliver`, which runs in the caller.

- `batch.map(items, workers, work, deliver)` is for `work` functions that return a `Result<Blob>`. `deliver(i: u64, reply: Result<Blob>)` may be a [scoped closure](callbacks.md#scoped-captures).
- `batch.mapText(items, workers, work, deliver)` does the same for text results of type `Result`.
- `batch.fold(items, workers, work, mut totals, deliver)` and `batch.foldText(...)` also pass a `u64[]` that `deliver(mut totals, i, reply)` can update, such as counters or a running checksum.
- `batch.cores()` returns the number of performance cores on Apple Silicon and of online processors on Linux. It returns 4 if neither is known.

## Workers

Pass the number of worker processes, up to 16.

- `0` chooses the number of workers as the batch runs. It uses at most one per core, up to 16, and no more than there are items. A single item runs in the caller.
- `1` runs everything in the caller without starting a process.
- `2` to `16` always use separate processes. Choose this when `work` might crash on a bad input.

Worker processes start one after another and stop being added once every item is taken. Each worker takes the next item when it is free, so a large file occupies one worker while the others continue with small ones.

Starting processes has a cost. On a busy M4 Pro, hashing 100 files of about 2 KB was faster with one worker, 200 to 300 files took about the same time either way, and 600 files were a little faster with the previous default of one worker per core. As a rule of thumb, pass `1` when all the items together need less than about 15 ms. Also pass `1` when the results are about as large as the inputs and cost little to make. Copying them back takes longer than reading the files directly.

For thousands of tiny files, start with `0`. When there are more than two items per available worker, the pool starts with up to four workers. It checks how fast workers take new items over intervals of at least four milliseconds. If each item keeps a worker busy for half a millisecond or more, the pool can grow to its limit even while waiting for the first reply. For shorter tasks it adds workers in steps and checks whether throughput improves. Very fast batches stay small. The pool never drops a worker to adjust its size.

The best count depends on the machine and the files. To tune it by hand, try several explicit counts and compare both elapsed time and total CPU time. The [earlier measurements](../bench/results/v0.9-mac-io/README.md) show how adding workers can slow down a batch of small files. They used fixed counts throughout.

macOS gives worker processes much less time than threads when the program itself runs at a lower priority on a busy machine. In zsh that includes every command started with `&`. Run `setopt no_bg_nice` before you time a batch that way.

`work` runs in a copy of the program made when the worker started. It sees everything that existed then. Changes that it makes to memory are lost, and only its result returns. Changes to files and other external state persist. A `batch` call inside a worker runs its items in that worker, because workers cannot start processes. They share the limit of 16 live processes with [background jobs](jobs.md) and [task groups](taskgroup.md). If no process can be started, the caller runs the remaining items itself.

## Failures

A failed item does not affect the others.

- A `failure(...)` from `work` arrives as that item's reply.
- If a worker calls `fail`, hits a runtime check or is killed, the item it was running gets the error `worker ended without a reply`. Results that it finished earlier still arrive. A new worker takes its place and the lost item is not tried again.
- With `1` worker, or for a single item with `0`, a crash in `work` ends the program.
- A result over 1 GiB becomes an error. Invalid UTF-8 in a text result also does.

The call ends its workers and waits for them before it returns, including after an error. They also end when `deliver` calls `fail` or hits a runtime check. If another process kills the program with `SIGKILL`, each worker stops after the item it is running.

## Memory

Each worker holds at most 8 MiB of undelivered results, or one larger result, and then waits for the caller. A slow `deliver` therefore slows the workers down instead of filling memory. The results already delivered belong to the caller and are released like any other value.

On Apple Silicon the results travel through memory shared by the caller and its workers. The caller copies each result out before using it. From 1 MiB on it takes a copy-on-write snapshot of the pages instead, so later writes by a worker never reach a delivered result. Other systems use one private socket per worker with a 1 MiB buffer. Both follow the same rules.

