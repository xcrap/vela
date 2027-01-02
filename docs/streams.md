# Streaming files and output

`import fs` reads and writes streams of any size in constant space. Every call
opens its own files, reuses one buffer and closes all descriptors before it
returns. That holds when a handler fails, stops early or passes an error on
with `?`. There is no handle to leak.

```vela
import fs
import scan

fn main() {
    needle = "error"
    kept = array(1)
    fs.editLines("server.log", "errors.log", mut kept, fn[needle](line, mut kept, mut out) {
        if scan.find(line, 0, needle) < line.len {
            kept[0] = kept[0] + 1
            fs.put(mut out, line)
            push(mut out, '\n')
        }
        return success(true)
    })?
    print(kept[0])
}
```

## Reading

| Call | The handler receives | The result counts |
| --- | --- | --- |
| `fs.lines(path, mut state, each)` | one line without its LF | lines |
| `fs.blocks(path, size, mut state, each)` | up to `size` bytes of whole lines | bytes |
| `fs.chunks(path, size, mut state, each)` | exactly `size` bytes, fewer at the end | bytes |

Each handler is a `scoped fn(u8[], mut u64[]) -> Result<bool>`. Return
`success(true)` to go on, `success(false)` to stop, or an error, which the call
returns. Closures capture values read-only, so counters live in `state`, an
array of any length.

- The bytes are a loan of the reused buffer. Copy what you keep, for example
  with `scan.asText(line)?`. The compiler rejects a handler that stores the loan.
- `path` can name a regular file, a symbolic link, a named pipe, a device or
  `/dev/stdin`, which stays open.
- An empty file has no lines. An unterminated last line is delivered. Empty
  lines are delivered with length zero. CR and NUL bytes stay in the line.
- A line can be up to 64 MiB - 1 byte long. The buffer doubles from 128 KiB as
  needed, and a longer line returns `PATH: line exceeds 64 MiB`. `fs.blocks`
  treats a line that is longer than `size` in the same way.
- `size` is 1 byte to 64 MiB. Where a block ends depends only on the contents,
  never on how a pipe delivers them.

A line costs no allocation. Use `fs.blocks` if the work is a search or a sum
over bytes, because one scan then covers many lines.

### Counting lines

When only the count matters, use `fs.chunks` and [`scan.count`](search.md).
Count the line feeds in each chunk, then add one if the file ends with an
unterminated line. A line can span any number of chunks. This keeps memory
constant even when a single line is larger than 64 MiB.

```vela
import fs
import scan

fn main() {
    state = array(2)
    size = fs.chunks(arg(1), 131072, mut state, fn[](data, mut totals) {
        totals[0] = totals[0] + scan.count(data, 0, data.len, '\n')
        totals[1] = data[data.len - 1]
        return success(true)
    })?
    if size != 0 && state[1] != '\n' { state[0] = state[0] + 1 }
    print(state[0])
}
```

Every chunk is nonempty. An empty file makes no calls and prints zero.

### Without a handler

A closure captures text, numbers, booleans and enums. To search with a record
such as a compiled pattern, pull the blocks instead.

```vela
import fs

fn longest(data: u8[]) -> u64 {
    most = 0
    start = 0
    for i in 0..data.len {
        if data[i] == '\n' {
            if i - start > most { most = i - start }
            start = i + 1
        }
    }
    return most
}

fn main() {
    buffer = heap(1_048_576)
    place = array(3)
    most = 0
    while true {
        n = fs.nextBlock("server.log", mut buffer, mut place)?
        if n == 0 { break }
        found = longest(view(buffer, 0, n))
        if found > most { most = found }
    }
    print(most)
}
```

`fs.nextBlock(path, mut buffer, mut place)` puts whole lines at the front of
`buffer` and returns their length, or zero at the end. `place` starts as
`array(3)`. Leave it to the call. `place[0]` is the offset of the next block. No
file stays open in between, so there is still nothing to close, but a file that
is replaced during the loop continues in the new one. It reads regular files and
`/dev/stdin`. A named pipe needs `fs.blocks`. A line longer than `buffer` is an
error. To go on, copy the buffer to the front of a larger one and call again.

## Writing

`fs.editLines(from, to, mut state, each)` and `fs.editBlocks(from, to, size,
mut state, each)` also pass the handler an output buffer, `mut out: byteVector`.
It is written in batches of 128 KiB or more and once more at the end. After a
handler error the output holds everything added before it. The input can be
`/dev/stdin`, the output `/dev/stdout` or `/dev/stderr`. Naming one file twice is an error, and leaves it
intact.

To produce output without an input, keep a `byteVector` and drain it.

```vela
import builder
import fs

fn main() {
    out = byteVector()
    for i in 0..1_000_000 {
        builder.appendU64(mut out, i)
        push(mut out, '\n')
        fs.drain(mut out, 131072)?
    }
    fs.drain(mut out, 0)?
}
```

- `fs.put(mut out, data)` appends bytes. `push` appends text or one byte.
- `fs.drain(mut out, least)` writes to standard output once `least` bytes are
  waiting, clears the buffer and keeps its storage.
- `fs.append(path, mut out, least)` does the same for a file. It opens the file
  in append mode for each batch. For standard error, name `/dev/stderr`.
- **End with a limit of zero.** The buffer is yours, so nothing writes a
  forgotten remainder. `editLines` and `editBlocks` do this themselves.

Short writes continue, interrupted writes repeat and nonblocking descriptors
wait. Any other error is returned, for example `/dev/stdout: Broken pipe` or
`PATH: No space left on device`, and `out` then holds exactly the bytes that
were not written. A program that did not ignore SIGPIPE still ends quietly when
its reader goes away. Closing a file reports no error, which matters on network
file systems. New files are private to the user, like those from `writeFile`.

`print` writes each line at once, in order with standard error. On macOS a line
and its line feed go out in one system call, so lines of up to 511 bytes from
processes that share a pipe stay whole. Linux uses two calls. A full nonblocking
pipe or terminal makes `print` wait, like `fs.drain`. Print messages and buffer
data.

## Copying

`fs.copy(from, to)` copies contents and returns their length. On APFS it shares
storage if `to` does not exist and `from` has no flags or extended attributes.
Otherwise, and on Linux, it moves the bytes through a 1 MiB buffer. The result
is the same: contents only, with a new modification time. A new file ends up
with mode 0600. A shared copy has the permission bits of `from` for the moment
it takes to change them. An existing file keeps its permissions.

## Buffer sizes

Measured on an M4 Pro with a cached 256 MiB table of 7.4 million lines. CPU time
is the median of five rounds on a busy machine.

| Buffer | `fs.lines` | Peak memory | copy by moving bytes |
| --- | ---: | ---: | ---: |
| 16 KiB | 55.0 ms | 1.9 MB | 143.4 ms |
| 64 KiB | 51.2 ms | 1.9 MB | 80.9 ms |
| **128 KiB** | 45.6 ms | 2.0 MB | 63.0 ms |
| 256 KiB | 46.5 ms | 2.1 MB | 55.7 ms |
| **1 MiB** | 45.9 ms | 3.0 MB | 49.5 ms |
| 4 MiB | 45.9 ms | 6.1 MB | 48.8 ms |

Lines use 128 KiB and copies 1 MiB. `bench/io/cases/stream.py` has the
comparisons with Rust and Blood. On Apple Silicon the line, output and copy
loops have NEON or system kernels in `tools/darwin/native/stream.s`. Every other
target runs the Vela code in `fs_stream.vel`, and
`packages/vela/tests/io_stream.py` checks that both behave the same.

## Updating files and removing entries

The standalone compiler supports these operations with `import fs`. Each
returns a `Result`. Propagate errors with `?` or check `.ok` before using
the value.

| Call | What happens on success |
| --- | --- |
| `fs.makeFolder(path)` | Creates one folder with mode 0700 before the process umask. Its parent must exist. Returns zero. |
| `fs.createPrivate(path, data)` | Exclusively creates a file with mode 0600 before the umask and writes the bytes. Returns their count. |
| `fs.writeAt(path, offset, data)` | Writes bytes into an existing regular file without truncating it or following a final link. Returns the count. |
| `fs.rename(from, to)` | Renames a file or directory using the operating system's replacement rules. Returns zero. |
| `fs.info(path)` | Reports the final entry itself. `Info` has `kind`, `size`, `modified` (Unix seconds), `nanoseconds`, `device` and `inode`. Links have kind `fs.Kind.Other`. |

Both `writeAt` and `createPrivate` report errors from writing or closing
the file. A failed write may have written a prefix. A failed private write may leave
a new file. Use a temporary name and rename after success when partial
content would be a problem. These path operations can traverse intermediate
links. Use them with a trusted parent.

`fs.folder(path, use)` opens each component without following links and
rejects `..`. It closes the folder when `use` returns, including on failure.
Use its descriptor only inside that call. The following example removes
one file in a trusted cache. An absent file returns an error.

```vela
import fs

fn prune(folder: u64) -> Result<u64> {
    item = fs.infoAt(folder, "old.log")?
    if item.kind != fs.Kind.File { return failure("expected a file") }
    return fs.removeAt(folder, "old.log")
}

fn main() { print(fs.folder("cache", prune)?) }
```

`infoAt`, `removeAt` and `removeFolderAt` take a folder descriptor and a
single name. Empty names, slashes, `.` and `..` fail. `removeAt` unlinks
a file or the link itself. `removeFolderAt` removes only an empty directory.
Both return zero on success. A lookup and a removal are two operations.
Another writer can replace that name between the two calls. The open parent
stays fixed, but removal acts on the entry at the time of the call.
