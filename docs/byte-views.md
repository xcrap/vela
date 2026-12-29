# Byte views

`view(data, start, count)` lends `count` bytes of a buffer, starting at `start`, to a function that takes a shared `u8[]`. Nothing is copied. The callee receives the ordinary two-word buffer loan, an address and a length, so it reads the range like any other borrowed buffer.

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

## Rules

- The source is a named `u8[]`, a named `Blob` or a `Blob` field. `start` and `count` are `u64` expressions.
- A view is valid only as an argument for a shared `u8[]` parameter, either of a Vela function or a built-in operation such as `hex.encode`, `scan.find` or the source of `copyBytes`. Elsewhere, including an assignment, a return, a comparison, a struct field or a result payload, `check` reports `view_context`. Use `snapshot(data, start, count)?` to keep the bytes as an owned `Blob`.
- A view is read-only. `mut view(...)` and a `mut u8[]` parameter report `read_only`. To change part of a buffer, pass the whole buffer with `mut` and an offset.
- A view borrows its source for the whole call. Passing the same buffer with `mut` in the same call reports `borrow_conflict`, as does a view of the destination used as the source of `copyBytes`. Several shared views of one buffer can be passed together.
- The callee cannot keep a view. Parameters are borrowed, so returning one reports `buffer_escape` and a `Blob` field needs `freeze` or `snapshot`, which copy.
- A user function named `view` takes precedence over the built-in form.

## Range checks

Before the call, the program checks `start <= data.len` and then `count <= data.len - start`. The second check subtracts only after the first one passes, so no sum can wrap. A failure stops the program with `byte view out of bounds` at the offending argument, and the callee does not run. An empty view is valid at any position up to and including the end.

Run `python3 packages/vela/tests/byte_views.py` for the boundary, overflow, aliasing and rejection cases.
