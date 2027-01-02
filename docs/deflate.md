# Compression

The `flate` module writes raw DEFLATE ([RFC 1951](https://www.rfc-editor.org/rfc/rfc1951)), zlib ([RFC 1950](https://www.rfc-editor.org/rfc/rfc1950)) and gzip ([RFC 1952](https://www.rfc-editor.org/rfc/rfc1952)). Any decoder for these formats reads the result. [Decompression and checksums](inflate.md) covers the other direction.

```vela
import flate

fn main() {
    input = readBlob(arg(1))?
    packed = flate.gzip(input, 6)?
    writeBlob(arg(1) + ".gz", packed)?
    print(text(input.len) + " bytes became " + text(packed.len))
}
```

## Functions

| Function | Result |
|---|---|
| `deflate(data, level) -> Result<Blob>` | A raw DEFLATE stream |
| `zlib(data, level) -> Result<Blob>` | The same with a zlib header and an Adler-32 |
| `gzip(data, level) -> Result<Blob>` | The same as a gzip file with a CRC-32 |
| `deflateInto(data, level, mut out, mut work) -> Result<u64>` | The same three, written to the start of a buffer that the caller can reuse. |
| `zlibInto(data, level, mut out, mut work) -> Result<u64>` | They return the number of bytes written. |
| `gzipInto(data, level, mut out, mut work) -> Result<u64>` | |
| `bound(length) -> u64` | The most bytes that any of them writes for that much input |
| `workspace() -> u64[]` | Scratch memory for the `Into` forms |

A failure is one of these messages:

- `compression level must be from 0 to 9`
- `compressed output is too small`, when `out` is full. With at least `bound(data.len)` bytes this cannot happen.
- `compression workspace is too small`, when `work` did not come from `workspace()`

After a failure the contents of `out` are unspecified.

## Levels

| Level | Method |
|---|---|
| 0 | Stored blocks, no compression |
| 1 | Greedy choice among matches at every fourth position |
| 2 to 4 | The same at every second position |
| 5 | The cheapest sequence of matches, searched at every second position |
| 6 | The same with a search at every position |
| 7 and 8 | Level 6 and a second table for long matches |
| 9 | Level 6 and two more tables |

Use 1 for speed and 6 for size. Level 9 takes about twice the instructions of level 6 and saves about one percent more. Levels that share a row give the same output.

Every block is written in whichever form is smallest: stored, fixed codes or codes of its own. Incompressible input therefore grows by at most about five bytes for each 16 KiB, and `bound` allows for that.

## Repeated compression

The `Into` forms allocate nothing. One workspace serves any number of calls, of any size and level, one after another. It takes 787 KB. Jobs that run at the same time need one each.

```vela
import flate

fn main() {
    work = flate.workspace()
    out = heap(flate.bound(1000))
    total = 0
    for k in 0..100 {
        message = heap(1000)
        for i in 0..message.len { message[i] = 97 + i * k % 7 }
        total = total + flate.zlibInto(message, 1, mut out, mut work)?
    }
    print(text(total))
}
```

Memory does not grow with the input. The compressor works through it in segments of 16 KiB with a window of 32 KiB, and one call handles whatever fits in a buffer.

Each message starts a new stream. The compressor clears only the match tables it will search. A message of at most 16 KiB fits in one segment, so there is no need to estimate where to split it. The compressor still compares the exact sizes of stored, fixed and dynamic blocks.

## Inside

`packages/vela/src/runtime/flate.vel` defines every result. On Apple silicon the hot loops also exist as kernels in `tools/darwin/native/deflate.s`, and give the same bytes. A kernel checks its arguments and the tables it reads, and leaves anything unexpected to the Vela code. Linux runs the Vela code.

`packages/vela/tests/io_compress.py` decodes streams of every level with zlib, and with libdeflate where it is installed. It also compares kernels with Vela code on forged arguments and tables, and runs them next to unmapped memory. Set `VELA_LARGE=120` to include an input of 377 MB. `bench/io/cases/compress.py` compares speed and size with other compressors.
