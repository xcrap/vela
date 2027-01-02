# Returning checked values

A function that can fail declares the type of its successful value with `Result<T>`. The payload can be a struct, `u64`, `i64`, `f64`, `bool`, `string`, an [enum](../README.md#constants-enums-and-match) or an immutable [`Blob`](bytes.md). The existing `Result` spelling means `Result<string>`. Errors carry nonempty text.

```vela
import catalog

fn height(name: string) -> Result<u64> {
    island = catalog.find(name)?
    return success(island.height)
}

fn main() {
    print(height("Pico")?)
    missing = height("Atlantis")
    if !missing.ok { print(missing.error) }
}
```

Run `./vela run examples/results/main.vel` to try the [example](../examples/results/main.vel). The [catalog](../examples/results/catalog.vel) returns `Result<Island>`. Its caller can propagate an error with `?` even when its own success type is different. In `main`, an uncaught error prints its message and exits with status 1.

## Values and errors

- `success(item)` infers the payload from the item. `failure(message)` takes its result type from a function return, argument or reassignment. Without that context, a new local initialized with `failure(message)` has the original text `Result` type. An empty error message becomes `"operation failed"`.
- Use `.ok` to check a stored result before using `.value`. A successful result has an empty `.error`. On failure the inactive value contains zero numbers, false booleans, empty strings and the first case of an enum, including in struct fields. A call returning a result must be handled or explicitly propagated.
- Result strings and struct fields follow ordinary Vela value semantics. Copying a result preserves its text even after reassigning the original. Propagation releases temporaries and locals before transferring the owned error. It never converts the success payload.
- `./vela map examples/results/main.vel --json` shows imported record names in signatures and type dependencies. The index normalizes `Result<string>` to `Result`.
- The standalone compiler supports [vector payloads](vectors.md#returning-vectors) and [array and vector fields in records](nested-records.md). For `Result<vector>`, `Result<stringVector>` and `Result<byteVector>`, `success(v)` saves a snapshot and extraction gives the caller an independent vector. Failure leaves an empty vector. Direct array and dictionary payloads, nested results and result fields inside a struct are unsupported. Native adapters use the [two-string Result ABI or a checked word](native.md) for `Result` and `Result<u64>` respectively.

## Internal calling convention

The legacy compiler uses one word per payload field followed by a string containing the error. A function can return a result containing an eight-field record in nine registers. A result passed to another function uses one argument word per field plus its error word. Arguments after the first eight words use the stack. No heap box is allocated for a result.

Run `python3 packages/vela/tests/typed_results.py` and `python3 packages/vela/tests/lifetimes.py` for the native ABI, diagnostics, module indexing and guarded allocation checks.
