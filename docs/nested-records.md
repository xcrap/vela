# Nested records

A struct field can hold another struct by value:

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

## Rules

- The inner struct must hold only numbers, bools and enums. It cannot hold a `string` or `Blob` or nest another struct. Otherwise the check reports `nested_record`. A struct that names itself is rejected the same way.
- An unknown field type reports `field_type`, as before, so its hints and fixes still apply.
- The outer struct still has one to eight fields. Counting each field of a nested struct as one word, the whole struct must fit in eight words. Otherwise the check reports `field_limit`.
- A chain through a field that is not a struct, as in `p.name.len`, still reports `nested_field`.
- A chain has at most two dots: `box.point.x`. To go deeper or to read a field of a call result, assign it to a local first.
- Assignment, parameters and results copy the whole value, as for any struct. A struct parameter stays read-only through its nested fields, so `b.point.x = 1` on a parameter reports `read_only`.

## Layout

A nested struct adds no indirection. Its words sit inline in field order, so `Box` above uses four consecutive words: `id`, `point.x`, `point.y` and `name`. The ABI and the cleanup mask are those of the equivalent flat struct. Only `name` is released. The seed computes the layout by flattening the fields and calling the ordinary record layout, so the stage 1 layout in `bootstrap/layout.vel` serves unchanged.

## Tests

- `python3 -B packages/vela/tests/nested_records.py` covers value semantics, cleanup around owned fields and each diagnostic.
- `packages/vela/bootstrap/layout_cases.py` compares the seed and stage 1 assembly and diagnostics for nested layouts during `./vela bootstrap`.
