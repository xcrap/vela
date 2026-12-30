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

- First assignment fixes a local's type (`x = 5`). No `let`, `var`, `:=`, `+=`, `++` or local type annotations.
- Write parameter and return types: `fn area(w: u64, h: u64) -> u64`. Every path then needs an explicit `return`. A final `fail(...)` or `while true` does not count.
- Copy read-only parameters to locals to change them.
- Locals end with their declaring block. Loop variables need fresh names and are read-only.
- Write one statement per line without semicolons. Comments use `//`. Conditions must be `bool`. `&&` and `||` short-circuit, and `!` negates.
- `for i in a..b` counts up and excludes `b`. `for x in v` takes the name of a string, vector or buffer.
- `break` exits the nearest loop. `continue` skips to its next step. Return several values in a struct. Define file constants with `const limit = 10`.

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

Use `.len` and `[i]` on a plain name. `f().x`, `v[0].len` and `f()?.len` each give a `syntax_error`, and `p.name.len` a `nested_field` error. Bind the value to a local first.

```vela error=syntax_error
print(arg(1).len)
```

## Numbers

- An integer literal is `u64`, which wraps. `3 - 5` is a huge number, as is `v.len - 1` when `v` is empty, and `i >= 0` is always true.
- `-5` is an `i64`. Start a signed total with `i64(0)` and a float total with `0.0`. Types never mix, so convert with `i64(x)`, `f64(x)` or `u64(x)` and write `x * 2.0`. A literal after an `i64` adapts: `n + 1` and `n < 0` compile, `0 > n` does not.
- Integer `/` truncates. `%` rejects `f64`. Bit operators are `&`, `|`, `^`, `~`, `<<` and `>>`. There is no `**`, `abs`, `min` or `max`.

## Strings

- A string is immutable UTF-8 bytes. `s.len` counts bytes. `s[i]` and `for c in s` give a byte as `u64`, which you compare with `'a'` in single quotes. Strings use double quotes.
- `+` joins strings only. `text(n)` converts a number but not a `bool`, and `text(5.0)` is `5`. `==` and `<` compare contents.
- `print` takes one value and adds a newline. There are no format strings.
- There is no `split`, `trim` or `replace`. Walk the bytes and use `slice`, as above. `slice(s, i, i + 1)?` gives one ASCII character as text.
- To parse a number, `import scan` and bind `n = scan.integer(s, at)`. `n.value` is an `i64`, with an optional sign. `n.end` is the offset after it, or `at` if there is no number or it does not fit. To make text from bytes, fill a `heap(n)` buffer and call `scan.asText(data)?`.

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

Construct a struct in field order. Assigning a struct copies its value, so changing a local field leaves the original intact. Parameters are read-only. The standalone compiler accepts up to 32 words after counting the fields of any nested record. The inner record can contain numbers, booleans and enums. Use `box.point.x` to read or update a nested field. An outer field can own an array, `vector`, `stringVector` or `byteVector`. The constructor and field assignment save a private copy. Use `items = row.items` to get an independent buffer for editing, then `row.items = items` to replace the field. Read `row.items.len` without copying. For a list of records, keep one vector per field. To update a record in a function, return a new one. See [record ownership](nested-records.md).

Use `u32s(n)` and `f32s(n)` for zero-filled arrays of four-byte elements. Convert explicitly with `u32(x)` or `f32(x)`. In a call such as `total(view(data, 1, 2))`, the callee borrows two elements starting at index one. A numeric view keeps the element type and must go to a read-only parameter. See [packed arrays](packed.md).

An enum has plain cases without data. Write a case as `Tone.Low`, compare with `==`, and get its number with `u64(tone)`. `Tone(n)` stops the program if `n` is not below `Tone.len`. `match` is a statement that must cover every case. Arms use bare names, and a comma lets cases share one.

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

- `vector` holds `u64`, `stringVector` strings and `byteVector` bytes. `dict` maps strings to `u64` and `wordMap` maps `u64` to `u64`. Read and write all of them, and buffers, with `x[i]` and `x[i] = y`. A missing key reads as zero. Keys cannot be removed.
- `[1, 2, 3]` is a fixed `u8[]` of bytes. The standalone compiler accepts `[1, 2, 300]` at check time, but the program traps at runtime because a byte must fit in 0 through 255. For a list, use `vector()` and `push`. Store an `i64` with `u64(x)`. Keep `f64` values in `floats(n)`, or in a vector with `floatBits(x)`.
- Assign a new collection to a fresh name before you use or pass it. You cannot reassign that name or copy with `b = a`.
- A function that changes a collection declares `mut`, and the call repeats it. Reading needs no marker. Never write `mut` on a number, string or struct.
- `b = move a` transfers a collection in the block that created it and invalidates `a`.
- Return a `heap`, `array` or `floats` buffer with `return move data`. Other collections cannot be returned, so the caller passes one to fill.
- Pass `view(data, start, count)` to a shared `u8[]`, `u32[]`, `f32[]`, `u64[]` or `f64[]` parameter. Both offsets and lengths count elements. A view keeps its source alive without copying the data. An empty view at the end is valid. An invalid range stops execution before the call. A `Blob` also works as the source for a byte view. Use `snapshot` to keep an owned copy of a byte range.

```vela error=borrow_mode
v = vector()
push(v, 1)
```

```vela error=buffer_escape
fn squares() -> vector { return vector() }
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

- `Result<T>` carries a string, number, `bool`, `Blob`, enum or struct. `Result` alone means `Result<string>`. Return `success(value)` or `failure("message")`. With nothing to return, use `success("")`.
- `f()?` unwraps the value or returns the error. The caller must be `main`, which prints it to standard error and exits with status 1, or return some `Result`. To handle it, bind `r = f()` and read `r.ok`, `r.value` and `r.error`. Ignoring a result does not compile.
- `fail("message")` does the same from any function. A bad index, a byte over 255 or division by zero stops the program with status 70.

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
floats(n: u64) -> f64[]  // 0.0, see docs/float-buffers.md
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
internKey(mut d: dict, key: string) -> u64  // position; a new key has value 0, not its position
keyAt(d: dict, i: u64) -> string  // insertion order
valueAt(d: dict, i: u64) -> u64
freeze(data: u8[]) -> Blob
snapshot(data: u8[], start: u64, count: u64) -> Result<Blob>
thaw(b: Blob) -> u8[]
```

## Modules and tools

- Imports first. `import places` loads sibling `places.vel`. Call `places.describe(x)` or `places.Island("Pico", 2351)`. No `pub` needed.
- Declare `service fn now() -> u64` in `clock.vel`. Import `clock` to call `clock.now()`. The entry file imports `clock` and `fixed`, then writes `provide clock = fixed` above `main`. The compiler binds all calls to `fixed.now`. Signatures must match. See `examples/providers/{main,check}.vel`.
- Standard modules: `json` (read fields), `scan` (parsing), `hex`, `net` (sockets, workers), `http` (client, server), `sqlite` and `ui` (HTML).
- `./vela run FILE -- a b` passes two arguments. `./vela check FILE --json` gives error codes and locations. `./vela fix FILE --write` applies exact edits. `./vela brief FILE` lists declarations and imports. Add `--module http` for all HTTP signatures. `./vela explain FILE` explains missed loop optimizations.
