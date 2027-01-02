# Vela for coding models

Vela compiles `.vel` files. Assume only the features shown here. Fragments go inside a function.

```vela
struct Point {
    x: i64
    y: i64
}

fn name(p: Point) -> string {
    return text(p.x) + "," + text(p.y)
}

// Notes the last step at which each place was reached.
fn follow(steps: string, mut reached: dict) -> Result<Point> {
    at = Point(0, 0)
    for i in 0..steps.len {
        if steps[i] == 'E' {
            at.x = at.x + 1
        } else if steps[i] == 'N' {
            at.y = at.y + 1
        } else {
            return failure("unknown step at " + text(i))
        }
        reached[name(at)] = i + 1
    }
    return success(at)
}

fn main() {
    reached = dict()
    end = follow("ENE", mut reached)?
    for i in 0..reached.len {
        print(keyAt(reached, i) + " after " + text(valueAt(reached, i)))
    }
    print("end " + name(end))
}
```

```text
1,0 after 1
1,1 after 2
2,1 after 3
end 2,1
```

## Locals and syntax

- First assignment fixes type (`x = 5`). No `let`, `var`, `:=`, `+=`, `++` or local type annotations.
- Declare parameter and return types as in `fn area(w: u64, h: u64) -> u64`. Every path needs a `return` even after `fail(...)` or `while true`.
- Copy read-only parameters to edit them. Locals end at block exit. Loop variables need fresh names and are read-only.
- One statement per line, no semicolons. Use `//` for comments. Conditions take `bool`. `&&` and `||` short-circuit. `!` negates.
- `for i in a..b` counts up excluding `b`. Iterate strings, vectors or buffers, including `for x in draft.names` and `for x in ["a", "b"]`.
- `break` exits the nearest loop. `continue` skips one iteration. Return multiple values in a struct. File constants use `const limit = 10`.

```vela error=outside_loop
break
```

```vela
for i in 0..10 {
    if i == 1 { continue }
    if i == 3 { break }
    print(i)
}
```

```text
0
2
```

```vela error=unknown_name
if arg(1) == "" { label = "none" } else { label = arg(1) }
print(label)  // out of scope
```

```vela
label = "none"
if arg(1) != "" { label = arg(1) }
size = "1280x720"
at = 0
while at < size.len && size[at] != 'x' { at = at + 1 }
print(label + " " + slice(size, 0, at)?)
```

```text
none 1280
```

The standalone compiler accepts `f().x`, `v[0].len`, `f()?.len` and `p.name.len`. The legacy compiler reports `syntax_error` for the first three and `nested_field` for the last.

## Numbers

- Integers default to wrapping `u64`. `3 - 5` and an empty `v.len - 1` wrap to huge values. Unsigned `i >= 0` is always true.
- `-5` is `i64`. Start signed totals with `i64(0)`, floats with `0.0`. Match types with `i64(x)`, `f64(x)` or `u64(x)`. Write `x * 2.0`. Integer literals in range adapt to `i64` on either side, as in `5 * n`. `u64(flag)` converts false to 0 and true to 1.
- Integer `/` truncates. `%` rejects floats. Bit operators are `&`, `|`, `^`, `~`, `<<`, `>>`. No `**`, `abs`, `min` or `max`.

## Strings

- Double-quoted strings hold immutable UTF-8. `s.len` counts bytes. `s[i]` and `for c in s` give a `u64` byte. Compare with `'a'`.
- `+` joins strings. `text(n)` takes a number only. `text(5.0)` gives `5`. `==` and `<` compare contents.
- `print` takes one value and adds a newline. Use `scan.trim(s)`, `scan.lower(s)`, `scan.split(s, ",", mut fields)`, `scan.starts`, `scan.ends` and `scan.findText`. Case and whitespace rules cover ASCII.
- With `import scan`, `n = scan.integer(s, at)` reads a signed `i64` into `n.value`. `n.end` is the next offset or `at` on overflow or no number. To make text, fill `heap(n)` and call `scan.asText(data)?`.

```vela error=type_mismatch
s = "vela"
if s[0] == "v" { print("yes") }
```

```vela error=arity
print("n =", 3)
```

```vela
s = "vela"
if s[0] == 'v' { print("n = " + text(3)) }
```

## Structs and enums

Construct structs in field order. Assignment copies. To change a caller’s record, use `fn retitle(mut d: Draft, s: string) { d.subject = s }` and `retitle(mut draft, "New")`. For records in a list use `rows = vector(Draft)`, `push(mut rows, draft)`, `rows[0].subject` and parameter type `Draft[]`.

Standalone records fit 32 words including nested numbers, booleans and enums. Read or set `box.point.x`. Outer array and vector fields own copies. Use `push(mut row.items, x)` in place. `items = row.items` copies.

Enums have no payload. Compare `Tone.Low` with `==`. Convert with `u64(tone)`. `Tone(n)` traps if `n >= Tone.len`. A `match` statement must cover all cases. Arms use bare names, grouped with commas.

```vela error=missing_case
enum Tone { Low, Middle, High }
fn label(tone: Tone) -> string {
    match tone {
        Low { return "low" }
        High { return "high" }
    }
}
```

```vela
enum Tone { Low, Middle, High }
fn label(tone: Tone) -> string {
    match tone {
        Low { return "low" }
        Middle, High { return "not low" }
    }
}
fn main() { print(label(Tone.High)) }
```

```text
not low
```

## Collections and ownership

- `vector` stores `u64`, `stringVector` strings and `byteVector` bytes. `dict` maps strings to `u64`, `wordMap` maps `u64` to `u64`. Use `x[i]` and `x[i] = y`. Missing keys read as zero. No key removal.
- `[1, 2, 3]` is fixed `u8[]`. A byte above 255 fails at compile time if known, otherwise at runtime. `const sizes = [1, 300]` and `const rates = [1.5, -2.0]` are read-only numeric tables. Index them or text constants directly. Grow a vector with `push`. Store `i64` as `u64(x)`, floats in `floats(n)` or as `floatBits(x)`.
- Standalone `u32s(n)` and `f32s(n)` hold zeroed four-byte elements. Convert with `u32(x)` and `f32(x)`, widen with `u64(x)` and `f64(x)`.
- Bind each collection to a fresh name before use. No reassignment or copy via `b = a`. Within its block `b = move a` transfers ownership and invalidates `a`.
- Mark collection mutation with `mut` on both parameter and argument. Omit for reads, numbers and strings.
- Use `return move data` for heap arrays and vectors. Return a fresh vector directly. For maps fill a caller’s collection.
- Pass `view(data, start, count)` directly to a read-only array parameter of matching type. Offsets and lengths count elements. Empty end views work. Invalid ranges trap before the call. Views borrow without copying, including bytes from a `Blob`. Use `snapshot` for an owned byte range.

```vela error=borrow_mode
v = vector()
push(v, 1)
```

```vela error=buffer_escape
fn bad() -> dict { return dict() }
```

```vela
fn squares(n: u64, mut out: vector) {
    for i in 0..n { push(mut out, i * i) }
}
fn main() {
    v = vector()
    squares(4, mut v)
    for mut x in v { x = x + 1 }
    print(v[3])
}
```

```text
10
```

## Results

- `Result<T>` carries a string, number, `bool`, `Blob`, enum, struct or vector of words, strings or bytes. `Result` means `Result<string>`. Return `success(value)`, `success("")` or `failure("message")`.
- `f()?` unwraps or propagates errors from a Result function. In `main` errors print to stderr and exit 1. Otherwise bind `r = f()` and check `r.ok`, `r.value`, `r.error`. Never ignore results.
- `fail("message")` exits 1 anywhere. Bad indices, bytes over 255, division by zero and arrays over 8388607 words (`u32s`, `f32s`: 16777215) print one line and exit 70.

## Built-ins

```text
print(x: value)  // string, number or bool
text(n: number) -> string
fail(message: string)  // stops the program
arg(n: u64) -> string  // arg(1) is the first, "" if absent
readFile(path: string) -> Result  // "/dev/stdin" works
writeFile(path: string, body: string) -> Result
readBlob(path: string) -> Result<Blob>  // arbitrary bytes
writeBlob(path: string, body: Blob) -> Result
files(directory: string) -> Result  // one path per line
contains(s: string, part: string) -> bool
slice(s: string, start: u64, stop: u64) -> Result  // byte offsets
u64(x: number) -> u64
i64(x: number) -> i64
f64(x: number) -> f64
sqrt(x: f64) -> f64
floatBits(x: f64) -> u64
fromBits(n: u64) -> f64
heap(n: u64) -> u8[]  // zeroed
bytes(n: constant) -> u8[]
array(n: u64) -> u64[]  // zeroed
floats(n: u64) -> f64[]  // zeroed
u32s(n: u64) -> u32[]
f32s(n: u64) -> f32[]
vector() -> vector
byteVector() -> byteVector
stringVector() -> stringVector
push(mut v: vector, x: u64)  // or byteVector, stringVector
pop(mut v: vector) -> u64
sort(mut v: vector)  // vector, stringVector, byteVector, u8[] or u64[], ascending
clear(mut v: vector)
joinText(parts: stringVector, separator: string) -> string
dict() -> dict
wordMap() -> wordMap
hasKey(d: dict, key: string) -> bool  // or wordMap
internKey(mut d: dict, key: string) -> u64  // position, new keys have value 0
keyAt(d: dict, i: u64) -> string  // insertion order
valueAt(d: dict, i: u64) -> u64
freeze(data: u8[]) -> Blob
snapshot(data: u8[], start: u64, count: u64) -> Result<Blob>
thaw(b: Blob) -> u8[]
```

## Modules and tools

- Imports first. `import places` loads sibling `places.vel`. Call `places.describe(x)` or `places.Island("Pico", 2351)`. No `pub` needed.
- Declare `service fn now() -> u64` in `clock.vel`. Import `clock` and `fixed` in the entry file. Write `provide clock = fixed` above `main` to bind `clock.now()` to `fixed.now()` with the same signature.
- Standard modules: `json` (read fields), `scan` (parsing, byte search), `fs` (streams, updates, directories), `system` (environment, stderr, processes), `regex`, `flate` (gzip, zlib, CRC-32), `batch` (many files in parallel), `hex`, `net` (sockets, workers), `http` (client, server), `sqlite` and `ui` (HTML).
- `./vela run FILE -- a b` passes two arguments. `./vela check FILE --json` gives error codes and locations. `./vela fix FILE --write` applies exact edits. `./vela brief FILE` lists declarations and imports. Add `--module http` or another module for all its signatures. `./vela explain FILE` explains missed loop optimizations.
