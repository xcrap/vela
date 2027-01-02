# Packed 32-bit numbers

The standalone native compiler supports unsigned `u32` and IEEE binary32 `f32`. Their arrays store four bytes per element, so a million samples occupy 4,000,000 bytes of payload. Scalar `u32` and `f32` arguments follow Vela’s 64-bit calling convention. A record field of either type occupies one eight-byte slot. The four-byte layout applies to the array payload and does not define a C or GPU struct layout.

```vela
struct Mesh { indices: u32[], heights: f32[] }

fn double(mut heights: f32[]) {
    for mut h in heights { h = h * f32(2.0) }
}

fn total(heights: f32[]) -> f32 {
    sum = f32(0.0)
    for h in heights { sum = sum + h }
    return sum
}

fn main() {
    indices = u32s(3)
    heights = f32s(3)
    for i in 0..3 {
        indices[i] = u32(i)
        heights[i] = f32(f64(i) + 0.5)
    }
    double(mut heights)
    mesh = Mesh(indices, heights)
    print(total(view(mesh.heights, 1, 2)))
    print(mesh.indices.len)
}
```

This prints `8` and `3`. Save the example as `mesh.vel` and run `./vela run mesh.vel --self-hosted`.

## Conversions and arithmetic

- `u32(n)` checks that a `u64` fits. A literal above 4294967295 reports `integer_range`. A runtime value above that limit stops with `u32 out of range` and status 70. Use `u64(n)` to widen, including for array indices.
- Unsigned arithmetic wraps modulo 2³². Shift counts are `u64` and use their low five bits.
- `f32(x)` rounds an `f64` to binary32 with ties to even. Use `f64(x)` to widen. Arithmetic on two `f32` values and `sqrt` of an `f32` each round to binary32. Division by either sign of zero stops the program.
- `f32Bits(x)` returns a `u32`. `f32FromBits(n)` interprets a `u32` as `f32`. This round trip preserves signed zero and NaN payloads.

## Buffers and views

`u32s(n)` and `f32s(n)` allocate zero-filled fixed arrays. The `u64` count can range from zero to 16,777,215 (2²⁴ − 1), subject to available memory. A larger count stops the program with a message such as `array length 16777216, limit 16777215`. Lengths, bounds and view offsets count elements.

Pass `view(data, start, count)` directly to a shared parameter of the same element type to read a range without copying it. A view cannot outlive the call or overlap a mutable argument. Pass the original array with `mut` to update it.

A record stores its own snapshot of a buffer. A shared call such as `total(mesh.heights)` or `total(view(mesh.heights, 1, 2))` borrows that snapshot directly. This also works for `u64[]` and `f64[]` fields. For mutation, extract the field into a local variable first. Changing the original array or the extracted copy leaves the record unchanged.

## Diagnostics

- Saving a numeric view in a local variable reports `view_context`. Pass the view directly to a shared array parameter.
- Passing `mut mesh.heights` reports `read_only`. Assign `local = mesh.heights`, pass `mut local`, then assign `mesh.heights = local` if you want to replace the field.
- If a callback named `view` hides the built-in operation, the compiler reports `buffer_argument` for that call in a shared numeric argument. Rename the callback or pass a named array.
