# Owned buffers and binary data

A byte buffer can contain zeroes and arbitrary bytes. A string holds UTF-8 text without embedded NUL. Keep binary data in a buffer until you need a text representation.

```vela
import hex
import scan

fn packet() -> u8[] {
    data = heap(4)
    if !hex.decode("34320a00", mut data) { fail("bad packet") }
    return move data
}

fn main() {
    data = packet()
    stop = scan.find(data, 0, "\n")
    field = scan.unsigned(data, 0, stop)
    if field.ok { print(field.value) }
    print(hex.encode(data))
}
```

This prints `42` and `34320a00`. Try the [buffer example](../examples/buffers/main.vel) for an allocation that depends on a parameter.

## Transfer ownership

- Declare `-> u8[]` for `heap(n)` and `-> u64[]` for `array(n)`. Return a fresh allocation directly, forward another function's owned return or write `return move data` for an owned local. The caller takes the allocation and length without copying.
- Bind the result to a fresh name. The owner releases the allocation when leaving the scope, including on early return. A move invalidates the previous name.
- Pass part of a buffer or Blob without copying as `view(data, start, count)`. See [byte views](byte-views.md).
- Parameters are borrowed. A callee cannot return a borrowed parameter, a stack array or a buffer under iteration. A trusted [native adapter](native.md) can return owned bytes using the documented allocator contract.
- Store immutable bytes as a `Blob`. The standalone compiler also supports [private snapshots of arrays and vectors](nested-records.md) in records.

## Owned binary fields

```vela
struct Packet {
    status: u64
    body: Blob
}

fn decode(data: u8[], count: u64) -> Result<Packet> {
    body = snapshot(data, 0, count)?
    return success(Packet(200, body))
}
```

[Run the example](../examples/blobs.vel) with `./vela run examples/blobs.vel`. The output is `00ff41` then `2aff41`. Bytes need no UTF-8 conversion.

- `freeze(data)` copies a whole byte buffer into an owned, immutable value. The original owner may refill its storage immediately.
- `snapshot(data, start, count)` returns `Result<Blob>`. It copies only the requested bytes. An empty range at the end is valid. An invalid range returns an error before copying any bytes.
- Assigning, passing or returning a Blob shares its storage by reference count. It can be a field or the payload of a checked result. A failed result carries an empty Blob and an error string.
- Read a local with `.len`, indexing or iteration. Equality compares every byte, including embedded zeroes. A named Blob or a field can be passed directly as a shared `u8[]` argument, including to `net.write` and `hex.encode`.
- `scan.asText(packet.body)` validates NUL-free UTF-8. On success a whole immutable Blob can share storage with the returned text. The text remains valid after the Blob goes out of scope. Mutable buffers, borrowed byte views and [mapped files](map.md) still copy.
- `copy = thaw(packet.body)` allocates an independent mutable heap buffer. Vela rejects attempts to write through an immutable Blob. A standalone record can hold a private `u8[]` snapshot. To return it in a `Result`, use that record as the payload.

## Binary files

`readBlob(path: string) -> Result<Blob>` reads through EOF into an immutable value. An empty file gives a successful result with length zero. NUL and invalid UTF-8 bytes pass through unchanged. Use `readFile` when you need validated text. Standalone programs read up to 1 GiB on a Mac and 16 MiB on Linux. See [whole files and ranges](file.md) for larger files, sizes and reads at a position.

`writeBlob(path: string, body: Blob) -> Result` creates a file or truncates an existing one and writes the entire Blob. Success carries an empty string. A failed write can leave a partial file. To write a mutable buffer, use `writeBlob(path, freeze(data))?`.

```vela
fn main() {
    if arg(1) == "" || arg(2) == "" { fail("expected input and output paths") }
    data = readBlob(arg(1))?
    writeBlob(arg(2), data)?
    print(data.len)
}
```

The [copy example](../examples/blob_copy.vel) prints the number of bytes written. Run `./vela run examples/blob_copy.vel -- input.bin output.bin`. It holds the whole file in memory. Both calls also work on [freestanding Linux ARM64](freestanding.md).

## Byte operations

| Operation | Contract |
| --- | --- |
| `hex.encode(data)` | Returns two lowercase ASCII hex digits per byte. |
| `hex.decode(text, mut out)` | Accepts either case. An odd length or wrong output size returns false and leaves the destination unchanged. With the correct length, an invalid digit clears the whole destination and returns false. |
| `scan.equal(a, b)` | Borrows two byte buffers and returns true for identical lengths and contents. Empty buffers compare equal. The comparison can stop at a mismatch. |
| `scan.find(data, start, needle)` | Returns the first matching byte offset at or after start. The needle is text. An empty needle matches a valid start. A miss or invalid start returns `data.len`. |
| `scan.findByte(data, start, byte)` | Returns the offset of the first equal byte at or after start, or `data.len`. Unlike a text needle the byte can be zero or above 127. |
| `scan.findLast(data, stop, byte)` | Returns the offset of the last equal byte before stop. A miss or a stop past the end returns `data.len`. |
| `scan.count(data, start, stop, byte)` | Counts equal bytes in the half-open range. An invalid range holds none. |
| `scan.lineLengths(data)` | Returns an owned word array of lengths in bytes. LF separates lines. A trailing LF ends the last line. CR counts as data. Empty input produces zero lines. |
| `scan.unsigned(data, start, stop)` | Returns a `scan.Unsigned` with `.ok` and `.value`. Every byte in the half-open range must be a decimal digit. An empty or invalid range, a nondigit or overflow produces false and zero. |
| `scan.little64(data, at)` | Reads eight bytes as a little-endian `u64`. The start can be unaligned. An invalid range stops execution with a bounds error. |
| `copyBytes(mut dst, to, src, from, count)` | Copies between distinct buffers. A `Blob` is also valid as the source. Checks both ranges before writing and returns false on failure. A zero-byte copy is valid at either end. |

## Unsigned variable-length integers

The [varint example](../examples/varint.vel) writes 300 as two bytes, `ac 02`, then reads it back. Each byte carries seven bits, least significant group first. The high bit announces another byte.

```vela
import scan

fn main() {
    buffer = bytes(16)
    end = scan.putVarint(mut buffer, 1, 300)
    if end == 0 { fail("buffer full") }

    field = scan.varint(buffer, 1, end)
    if field.end == 0 { fail("invalid varint") }
    print(field.value)
}
```

- `scan.putVarint(mut buffer, at, value)` writes the shortest encoding and returns the offset just past it. It returns zero without modifying the buffer if the value cannot fit at that offset.
- `scan.varint(data, at, stop)` reads up to the exclusive limit `stop` and returns a `scan.Varint`. Use `.end` as the next offset and `.value` as the decoded `u64`. An invalid range, missing terminator or overflow returns zero for both fields. A valid zero has a nonzero end. Longer encodings are accepted if the value fits and the tenth byte is at most one.

Run `python3 packages/vela/tests/wire.py` for malformed inputs, aliases and unaligned reads. Use `python3 packages/vela/tests/owned_buffers.py` and `python3 packages/vela/tests/byte_ops.py` for transfer, allocation, bounds, overflow and SIMD boundary tests.
