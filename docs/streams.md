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

## Writing

`fs.editLines(from, to, mut state, each)` and `fs.editBlocks(from, to, size,
mut state, each)` also pass the handler an output buffer, `mut out: byteVector`.
It is written in batches of 128 KiB or more and once more at the end. After a
handler error the output holds everything added before it. The two paths can be
`/dev/stdin` and `/dev/stdout`. Naming one file twice is an error, and leaves it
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
        fs.drain(mut out, 65536)?
    }
    fs.drain(mut out, 0)?
}
```

- `fs.put(mut out, data)` appends bytes. `push` appends text or one byte.
- `fs.drain(mut out, least)` writes to standard output once `least` bytes are
  waiting, clears the buffer and keeps its storage.
- `fs.append(path, mut out, least)` does the same for a file. It opens the file
  in append mode for each batch.
- **End with a limit of zero.** The buffer is yours, so nothing writes a
  forgotten remainder. `editLines` and `editBlocks` do this themselves.

Short writes continue, interrupted writes repeat and nonblocking descriptors
wait. Any other error is returned, for example `/dev/stdout: Broken pipe` or
`PATH: No space left on device`, and `out` then holds exactly the bytes that
were not written. A program that did not ignore SIGPIPE still ends quietly when
its reader goes away. Closing a file reports no error, which matters on network
file systems. New files are private to the user, like those from `writeFile`.

`print` writes each line at once, with two system calls. Use it for messages and
a buffer for data.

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
| 16 KiB | 58.9 ms | 1.9 MB | 141.3 ms |
| 64 KiB | 50.8 ms | 1.9 MB | 79.1 ms |
| **128 KiB** | 49.4 ms | 2.0 MB | 59.6 ms |
| 256 KiB | 49.0 ms | 2.1 MB | 53.6 ms |
| **1 MiB** | 48.5 ms | 3.0 MB | 49.5 ms |
| 4 MiB | 47.2 ms | 6.1 MB | 48.4 ms |

Lines use 128 KiB and copies 1 MiB. `bench/io/cases/stream.py` has the
comparisons with Rust and Blood. On Apple Silicon the line, output and copy
loops have NEON or system kernels in `tools/darwin/native/stream.s`. Every other
target runs the Vela code in `fs_stream.vel`, and
`packages/vela/tests/io_stream.py` checks that both behave the same.
