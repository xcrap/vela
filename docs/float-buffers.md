# Float buffers

`floats(n)` allocates an owned `f64[]` of `n` elements, each `0.0`. It is the numeric counterpart of `array(n) -> u64[]`. The storage is the same, one 8-byte word per element, but the element type is `f64`. A program no longer needs `floatBits` and `fromBits` to keep floating-point values in a buffer.

```vela
fn total(data: f64[]) -> f64 {
    sum = 0.0
    for x in data { sum = sum + x }
    return sum
}

fn scale(mut data: f64[], k: f64) {
    for mut x in data { x = x * k }
}

fn ramp(n: u64) -> f64[] {
    data = floats(n)
    for i in 0..n { data[i] = f64(i) + 0.5 }
    return move data
}

fn main() {
    data = ramp(4)
    scale(mut data, 2.0)
    print(total(data))
    print(data[3])
}
```

```text
16
7
```

## Rules

- `data[i]` reads an `f64` and `data[i] = x` requires an `f64`. Writing `3` instead of `3.0` is a `type_mismatch`, and so is treating an element as a `u64`. Convert explicitly with `f64(n)` or `floatBits(x)`.
- Every read and write checks `i < data.len`. A bad index stops the program with status 70 and reports `array index out of bounds` at the index. `floats(0)` is valid, and any index into it fails.
- `floats(n)` rejects a count whose byte size cannot be represented (`buffer is too large`). A constant count is rejected at compile time, so the multiplication by eight never wraps.
- `f64[]` and `u64[]` are distinct types. Passing one where the other is expected is a `type_mismatch`. So is passing an `f64[]` to a byte operation such as `freeze`.
- Ownership follows [owned buffers](bytes.md). A parameter without `mut` is a shared, read-only loan. `mut data: f64[]` is an exclusive loan, and the call repeats `mut`. `b = move a` invalidates `a`, and `b = a` is a `buffer_copy` error. Return a buffer with `return move data` or by returning another call that makes a fresh `f64[]`. Each exit frees an owned buffer exactly once.
- `for x in data` binds each element as an `f64`. `for mut x in data` writes through to the buffer.
- Records, `Result<f64[]>` and native `extern` signatures do not accept `f64[]`. `sort` rejects it, because the unsigned word order is not the floating-point order.

## Code generation

An element access compiles to the same checked 8-byte load or store as `u64[]` and moves the bits unchanged. `-0.0`, infinities and every NaN payload survive a round trip. Arithmetic on the loaded value follows the ordinary `f64` rules. Loop and reduction rewrites that recognize `u64[]` do not apply to `f64[]` yet. Such loops take the ordinary checked path.
