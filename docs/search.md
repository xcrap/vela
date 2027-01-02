# Searching bytes and text

The `scan` module finds text and bytes in a buffer without copying it. Every function takes a `u8[]`, a `Blob` or a [byte view](byte-views.md) and returns plain offsets. A search that finds nothing returns `data.len`.

This program prints each matching line with its number, as `grep -n` does:

```vela
import scan

fn main() {
    data = readBlob(arg(2))?
    line = 1
    counted = 0
    at = scan.find(data, 0, arg(1))
    while at < data.len {
        start = scan.findLast(data, at, 10)
        if start == data.len { start = 0 } else { start = start + 1 }
        end = scan.findByte(data, at, 10)
        line = line + scan.count(data, counted, start, 10)
        counted = start
        print(text(line) + ":" + scan.asText(view(data, start, end - start))?)
        at = scan.find(data, end + 1, arg(1))
    }
}
```

`contains(value, needle)` answers the same question for two strings. The [byte guide](bytes.md) lists every `scan` function and what it returns for an empty or invalid range.

For a count alone, `scan.count(data, 0, data.len, '\n')` counts line feeds in one pass. The [streaming example](streams.md#counting-lines) handles files of any size, including a final line without a line feed.

## How it works

The Vela bodies in `packages/vela/src/runtime/managed.vel` define each result. They run on every platform. On Apple Silicon `tools/darwin/native/search.s` takes over at the first instruction of the same functions, and calls of `contains` go to the same search.

- One byte is compared with 64 bytes at a time.
- A longer needle is filtered by two of its bytes at once. The search starts with the first and the last byte. After a wrong candidate it picks the two rarest, and remembers them for the next call with that needle.
- A needle longer than 16 bytes that keeps almost matching moves to the Two-Way algorithm, which needs no table. The time stays proportional to the length of the data.
- `scan.lineLengths` counts the lines, allocates the array once and fills it from the same comparison.

A kernel checks each offset and byte value against the buffer before it reads. An argument that fails goes to the Vela body, so the answer is the documented one. No kernel reads outside the buffer, except within an aligned block of 16 bytes that overlaps it.

## Checks and measurements

`python3 -B packages/vela/tests/io_search.py` compares the kernels with C loops, with buffers that end at an unreadable page, and with their own Vela bodies. It also limits the instructions spent on needles that almost match.

`python3 bench/io/harness.py search` compares whole programs with the Rust `memchr` crate, the Rust standard library, Blood's `std.bytes` and the C library.
