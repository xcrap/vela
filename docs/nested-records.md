# Nested records

A struct field can hold another struct by value. In this example, copying the point keeps its original coordinates.

```vela
struct Point {
    x: i64
    y: i64
}

struct Box {
    id: u64
    point: Point
    name: string
}

fn main() {
    b = Box(7, Point(1, -2), "lid")
    p = b.point          // copies both words
    b.point.y = 5        // p.y is still -2
    b.point = Point(3, 4)
    print(b.point.x + p.y)
}
```

## Size and ownership

Construct a struct in field order. Assigning a struct copies its value, so changing a local field leaves the original intact. Parameters are read-only. The standalone compiler accepts up to 32 words after counting the fields of any nested record. The inner record can contain numbers, booleans and enums. Use `box.point.x` to read or update a nested field.

An outer field can own an array, `vector`, `stringVector` or `byteVector`. The constructor and field assignment save a private copy. Use `items = row.items` to get an independent buffer for editing, then `row.items = items` to replace the field. Read `row.items.len` without copying. A field can also store a string or an immutable `Blob`. A named inner record can contain only scalar values. Further nesting, dictionaries and tables of vectors are unsupported.

## A packed buffer in a record

```vela
struct Particles {
    ids: u32[]
    masses: f32[]
}

fn total(values: f32[]) -> f32 {
    sum = f32(0.0)
    for value in values { sum = sum + value }
    return sum
}

fn main() {
    ids = u32s(3)
    ids[1] = u32(42)
    masses = f32s(3)
    masses[1] = f32(1.5)
    masses[2] = f32(2.0)
    batch = Particles(ids, masses)
    masses[1] = f32(9.0)
    print(f64(total(view(batch.masses, 1, 2))))
}
```

This prints `3.5`. The `Particles` constructor snapshots both arrays. Changing the original masses leaves the snapshot intact. Passing `view(batch.masses, 1, 2)` borrows only the selected range. Pass `batch.masses` directly to a shared `f32[]` parameter to read all three elements. A view cannot be returned, bound to a local or passed as `mut`. See [packed arrays](packed.md).

To return arrays and vectors together with an error, use a record as the payload of `Result`. On failure the array and vector fields of `.value` are empty. Check `.ok` or propagate the error with `?` before using the payload.

## Layout and compatibility

An array or vector field uses one word in the record. Its elements live separately. The standalone compiler counts each field in a nested record toward the 32-word limit. For example, two four-word points and an ID use nine words. The C interface has a separate [set of supported types](library.md).

The legacy compiler uses an eight-word inline layout, requires scalar nested fields and does not support these buffer fields. The [standalone regression tests](https://github.com/xcrap/vela/blob/main/packages/vela/bootstrap/core/record_buffers_test.py) cover the 32-word boundary, independent copies, loans and invalid ranges.
