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

Construct a struct in field order. Assigning a struct copies its value, so changing a local field leaves the original intact. Parameters are read-only by default. To change the caller's record, put `mut` on both the parameter and the argument.

The standalone compiler accepts up to 32 words including nested records. An inner record can contain numbers, booleans and enums. Use `box.point.x` to read or update a nested field. An outer field can also hold a string, an immutable `Blob`, an array, a `vector`, a `stringVector` or a `byteVector`. Further nesting, dictionaries and tables of vectors are unsupported.

## Editing a record in place

```vela
struct Draft {
    subject: string
    names: stringVector
}

fn update(mut d: Draft, title: string) {
    d.subject = title
    push(mut d.names, "Rui")
}

fn main() {
    draft = Draft("Notes", stringVector())
    old = draft
    update(mut draft, "Minutes")
    print(draft.subject)
    for name in draft.names { print(name) }
    print(old.names.len)
}
```

This prints `Minutes`, `Rui` and `0`. The call borrows `draft` exclusively. Appending through the field grows its existing vector. A constructor, assignment to a field or assignment such as `old = draft` saves an independent value. Likewise, `items = row.items` gives you a separate buffer.

Read and write elements directly with `draft.names[0]` and `draft.names[0] = "Ana"`. You can also pass a field to a matching collection parameter, as in `add(mut draft.names, "Ana")`. A mutable loan reserves the whole record for that call. A loop over a field prevents changing the record until the loop ends. For numeric elements, `for mut x in row.items` allows changes through `x` during the loop. Replace strings by index outside the loop.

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

The legacy compiler uses an eight-word inline layout, requires scalar nested fields and does not support these buffer fields or mutable record parameters. The [standalone regression tests](https://github.com/xcrap/vela/blob/main/packages/vela/bootstrap/core/record_buffers_test.py) cover the 32-word boundary, independent copies, loans and invalid ranges.
