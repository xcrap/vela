# Byte views

`view(data, start, count)` lends `count` bytes of a buffer, starting at `start`, to a function that takes a shared `u8[]`. The callee reads the range like any other borrowed buffer. The standalone runtime allocates a small descriptor that keeps the owner alive without copying the bytes.

```vela
import hex

fn total(data: u8[]) -> u64 {
    sum = 0
    for b in data { sum = sum + b }
    return sum
}

fn main() {
    data = [1, 2, 3, 4, 5, 6]
    print(total(view(data, 1, 3)))
    print(hex.encode(view(data, 4, 2)))
}
```

This prints `9` and `0506`.

## Numeric views

Use `u32s(n)` and `f32s(n)` for zero-filled arrays of four-byte elements. Convert explicitly with `u32(x)` or `f32(x)`. In a call such as `total(view(data, 1, 2))`, the callee borrows two elements starting at index one. A numeric view keeps the element type and must go to a read-only parameter. A range is checked against its parent view. For example, a two-element view of a `u32[]` spans eight bytes. See [an example with records](nested-records.md#a-packed-buffer-in-a-record).

## Byte view rules

- The source is a named `u8[]`, a named `Blob` or a `Blob` field. `start` and `count` are `u64` expressions.
- A view is valid only as an argument for a shared `u8[]` parameter, either of a Vela function or a built-in operation such as `hex.encode`, `scan.find` or the source of `copyBytes`. Use `snapshot(data, start, count)?` to keep the bytes as an owned `Blob`.
- A view is read-only. To change part of a buffer, pass the whole buffer with `mut` and an offset.
- A view borrows its source for the whole call. Passing the same buffer with `mut` in the same call reports `borrow_conflict`, as does a view of the destination used as the source of `copyBytes`. Several shared views of one buffer can be passed together.
- The callee cannot keep or return a borrowed buffer. Use `freeze` or `snapshot` to copy the bytes into a `Blob` field.
- A user function named `view` takes precedence over the built-in form.

## Diagnostics

The standalone compiler reports these codes with `./vela check FILE --json`.

- Saving a view in a local reports `check` with `expected owned value`.
- Returning a view directly as `u8[]` reports `type_mismatch`. Returning the borrowed parameter from the callee reports `check` with `expected owned return`.
- Passing `mut view(...)` reports `buffer_argument`. Passing a view and its mutable owner together reports `borrow_conflict`.

The legacy compiler uses `view_context` for misplaced views, `buffer_escape` for returning a borrowed parameter and `read_only` for a mutable view.

## Range checks

Before the call, the program checks `start <= data.len` and `count <= data.len - start` without adding the two arguments. The standalone compiler can accept a constant range that fails at runtime. A failure stops the program with `byte view out of bounds` and status 70 before the callee runs. An empty view is valid at any position up to and including the end.

The [byte-view tests](../packages/vela/tests/byte_views.py) cover boundaries, overflow and aliasing using the legacy diagnostic codes.
