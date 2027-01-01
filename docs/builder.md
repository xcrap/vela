# Building UTF-8 text

Use `import builder` to append strings and decimal integers to a reusable
byte vector. Each append borrows the vector with `mut`.

```vela
import builder

fn main() {
    line = byteVector(64)
    builder.append(mut line, "São Miguel, run ")
    builder.appendU64(mut line, 12)
    builder.append(mut line, " changed by ")
    builder.appendI64(mut line, -3)
    saved = builder.finish(line)?

    clear(mut line)
    builder.append(mut line, "Done")
    print(saved)
    print(builder.finish(line)?)
}
```

```text
São Miguel, run 12 changed by -3
Done
```

- `byteVector(64)` reserves space for at least 64 bytes and starts empty.
  Use `byteVector()` for an unknown size. The vector grows when needed.
  `line.len` counts UTF-8 bytes. An empty string adds no bytes.
- `builder.append` copies the string's UTF-8 bytes. `builder.appendU64`
  and `builder.appendI64` write decimal digits without allocating a
  temporary string. Zero gives `0`. Only negatives have a sign. Both operations cover
  the entire 64-bit range, including `-9223372036854775808` and
  `18446744073709551615`.
- `builder.finish(line)` returns a `Result<string>`. It copies the current
  bytes into a temporary buffer and uses `scan.asText` to validate and copy
  them into an independent string. An empty vector gives an empty string.
  If you also use `push` or indexing to write raw bytes, embedded NUL or
  malformed UTF-8 produces an error. Success and failure both leave the
  vector unchanged.
- `clear(mut line)` resets the length to zero and keeps the reserved storage.
  Earlier strings stay valid after appending, clearing or releasing the vector.

To write JSON into the same buffer, use [`json.appendString` and
`json.appendValue`](../packages/vela-json/README.md#write-json-into-a-reusable-buffer).

Like other standard modules, `import builder` takes precedence over a sibling
file or local package of the same name.
