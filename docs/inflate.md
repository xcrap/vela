# Decompression and checksums

The `flate` module reads raw DEFLATE ([RFC 1951](https://www.rfc-editor.org/rfc/rfc1951)), zlib ([RFC 1950](https://www.rfc-editor.org/rfc/rfc1950)) and gzip ([RFC 1952](https://www.rfc-editor.org/rfc/rfc1952)). It also computes CRC-32 and Adler-32.

```vela
import flate

fn main() {
    packed = readBlob(arg(1))?
    body = flate.gunzip(packed, 100000000)?
    print(text(body.len) + " bytes, CRC-32 " + text(flate.crc32(body, 0)))
}
```

## Whole streams

| Function | Result |
|---|---|
| `inflate(data, limit) -> Result<Blob>` | Decodes a raw DEFLATE stream |
| `unzlib(data, limit) -> Result<Blob>` | Decodes a zlib stream and checks its Adler-32 |
| `gunzip(data, limit) -> Result<Blob>` | Decodes a gzip file and checks the CRC-32 and size of every member |
| `inflateInto(data, mut out) -> Result<u64>` | The same three, decoding into a buffer that the caller can reuse. |
| `unzlibInto(data, mut out) -> Result<u64>` | They return the number of bytes written. |
| `gunzipInto(data, mut out) -> Result<u64>` | |

`limit` is the largest output that you accept. A small input can expand about a thousand times, so choose it from what the program can use. One byte buffer holds at most 1 GiB, and a larger limit acts like 1 GiB. Stream anything larger.

Every problem is a failure with one of these messages. None of them traps, and none reads or writes outside the buffers. Bytes of `out` behind the returned size are unspecified. After a failure all of its contents are.

- `truncated stream`
- `output is larger than the limit`, or `output buffer is too small` from the `Into` forms
- `invalid block type`, `stored block length does not match its complement`, `too many length or distance codes`, `invalid code length code`, `invalid code length repeat`, `missing end-of-block code`, `invalid literal and length code`, `invalid distance code`
- `invalid symbol`, `distance reaches before the start of the output`
- `invalid zlib header`, `zlib stream needs a preset dictionary`, `invalid gzip header`, `gzip header checksum mismatch`
- `checksum mismatch`, `length mismatch`
- `data after the end of the stream`

## Differences from zlib

The tests compare acceptance and output with zlib on valid, truncated, damaged and random streams. Three choices are deliberate.

- **Several gzip members** in one input decode to one output, as `gzip -d` does. A distance cannot reach into an earlier member.
- **Other data after the end is an error**, including zero padding. zlib stops at the end and leaves the rest to its caller. After a gzip member the extra bytes are read as another member, so the message is usually `invalid gzip header`.
- **The window size in a zlib header is not enforced.** A distance may reach 32 KiB back whatever the header declares.

Preset dictionaries are not supported.

## Streams in pieces

`decoder(format)` returns the state for one stream, and `decode` takes the next piece of input. Memory use stays constant however long the stream is.

```vela
import flate

fn main() {
    packed = readBlob(arg(1))?
    state = flate.decoder(flate.Format.Gzip)
    out = heap(262144)
    at = 0
    total = 0
    done = false
    while true {
        count = packed.len - at
        if count > 65536 { count = 65536 }
        step = flate.decode(mut state, view(packed, at, count), mut out)?
        total = total + step.stop - step.start
        at = at + step.read
        done = step.done
        if at == packed.len && step.stop < out.len { break }
        if done && step.read == 0 { fail("data after the end of the stream") }
    }
    if !done { fail("truncated stream") }
    print(total)
}
```

- Pass the same `out`, of at least 64 KiB, in every call and do not change it. Later matches copy from it. A larger buffer moves less data.
- The whole of `out` belongs to the decoder until the stream ends. Each call may change any byte of it from `step.stop` to its end, and a slide moves older bytes. Keep nothing else in it.
- The new bytes lie from `step.start` up to `step.stop`. The bytes of a step are valid only until the next call.
- `step.read` bytes of the piece were consumed. Pass the rest again. When `step.stop` equals `out.len`, more output may be waiting even if all input was read.
- `step.done` reports the end of a stream with a valid checksum. For gzip, more input after that starts another member. The caller decides what an input that ends without `done` means.
- The state is a word array whose layout is private. A program that changes it gets unspecified output, a failure or a failed bounds check. The call still ends and stays inside the buffers.

## Checksums

`crc32(data, start)` and `adler32(data, start)` continue from a running value. Start a CRC-32 at 0 and an Adler-32 at 1.

```vela
sum = flate.crc32(first, 0)
sum = flate.crc32(second, sum)
```

The result for two pieces equals the result for both together. Only the low 32 bits of `start` count.

## Implementation

All of this is ordinary Vela in `packages/vela/src/runtime/inflate.vel` and `checksum.vel`, which is what runs on Linux. On Apple Silicon five functions have hand-written kernels in `tools/darwin/native/`. `crc32` folds with carry-less multiplication, `adler32` uses dot products, `inflateFast` decodes most of a stream, `inflateWhole` decodes inputs of up to 16 KiB with its state on the stack, and `inflateSlide` keeps the last 32 KiB when a streaming buffer is full. The decoding kernels never decide that a stream is wrong. `inflateFast` stops before anything unusual, and the Vela code continues from the same state. After `inflateWhole` it starts again. `packages/vela/tests/io_inflate.py` compares both with each other and with zlib.
