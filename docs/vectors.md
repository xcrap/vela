# Growable vectors

Use `vector()` for unsigned 64-bit words and `byteVector()` for bytes. Both start empty. A capacity argument reserves room for at least that many elements and leaves the length at zero.

```vela
fn record(mut heights: vector, metres: u64) {
    push(mut heights, metres)
}

fn main() {
    peaks = vector(2)
    record(mut peaks, 2351)
    record(mut peaks, 1103)
    latest = pop(mut peaks)
    peaks[0] = peaks[0] + 1
    print(latest)
    print(peaks.len)
}
```

This prints `1103` and `1`. Run `./vela run examples/vectors.vel` for a [byte and word example](../examples/vectors.vel).

## Lists of records

Create a list with `rows = vector(Row)`. Pass it to a parameter of type
`Row[]` for reading or `mut rows: Row[]` for writing. The standalone
compiler checks the record name, even if another record has identical
fields. Indexing, assignment, `push`, `pop`, `clear`, `.len` and
`for row in rows` use the element type. Indexing an empty list traps.

The list owns a snapshot of each row. To edit an entry, bind it to a
local, edit the local and assign it back. Use a local before borrowing
a vector inside the row. Mutable iteration, sorting, record lists as
fields and returning a record list are unsupported. See
[the draft example](../examples/drafts.vel).

The optional planner used by `--with-gpu` cannot parse a `Row[]`
parameter yet. A build with such a parameter can warn and fall back
to the CPU. The example keeps the list local and passes a row's
`stringVector` field directly to a helper.

## Checked operations

- `push(mut v, x)` appends one element. `pop(mut v)` removes the last element and returns it as a `u64`. Check `v.len > 0` before popping if the vector might be empty. Popping an empty vector stops a standalone program with `cannot pop an empty vector`.
- Indexes start at zero and must be less than `v.len`. Reading and writing use `v[i]` and `v[i] = x`. Byte writes and appends require values from 0 to 255. An invalid constant is diagnosed when the compiler can prove the error. A failed runtime check or allocation exits with status 70.
- A `vector()` of words doubles its room whenever it is full and ends at 4,194,304 words. One more `push` stops the program with `vector length 4194305, limit 4194304`. If you need more, pass the capacity up front, up to `vector(8388607)`.
- `for x in v` borrows the vector for reading. `for mut x in v` gives exclusive access through the current element. Both prevent resizing during iteration.
- Parameters of type `vector` and `byteVector` borrow the collection. Mark both sides of a mutable borrow with `mut`. Use `next = move v` in the declaring block to transfer ownership. The original name becomes invalid. Scope exit and early return free the current allocation once.
- Vectors are distinct from fixed-length `u64[]` and `u8[]` buffers. The standalone compiler can store a [snapshot in a record](nested-records.md) or return a vector directly. The native adapter boundary does not accept vectors.

## Code generation

A three-word header holds the data pointer, length and capacity. A returned vector keeps its header in managed storage. Passing its address takes one ABI word. The payload grows geometrically and each size calculation is checked before allocation. The [ARM64 back end](../packages/vela/src/arm/vectors.rs) emits direct loads and stores for scalar operations and calls the [runtime](../packages/vela/src/runtime/vectors.c) only when capacity runs out.

For a pure range of index appends, the [optimizer](../packages/vela/src/opt/vectors.rs) can check the combined extent once, reserve space and store every item. The same applies to a constant mask on the index when the mask proves byte values fit. A pure wrapping sum of popped values checks the count once and sums that suffix in forward order. Wrapping addition gives the same answer in either direction. A loop with other effects retains its ordinary checked operations.

Run `python3 packages/vela/tests/vectors.py` for differential tests, including nonempty destinations, incomplete SIMD blocks, reversed ranges, growth, aliases, overflow and diagnostic checks.

## Sorting and sharing text

```vela
fn main() {
    names = stringVector()
    push(mut names, "Pico")
    push(mut names, "Faial")
    ordered = stringVector(names)
    sort(mut ordered)
    print(joinText(ordered, " · "))
    clear(mut ordered)
    print(names[0])
}
```

This prints `Faial · Pico` and `Pico`. Run [labels.vel](../examples/labels.vel) for an example that includes accented text.

- A `stringVector` owns its entries. Indexing and popping give you strings that survive replacement, sorting, clearing and scope exit. Copying with `stringVector(source)` gives the new list independent storage and shares immutable strings.
- Read a list with `for label in names`. Replace strings by index outside iteration. A function may borrow a `stringVector` or take `mut names: stringVector` to change it.
- `sort(mut items)` supports all three vector types, `u8[]` and `u64[]`. Numbers sort in unsigned ascending order. String comparisons and sorting use lexicographic UTF-8 byte order without locale-specific folding.
- `clear(mut items)` releases live entries and keeps vector capacity. `push(mut byteBuffer, text)` appends every UTF-8 byte of the string to a byte vector.
- `joinText(names, separator)` produces one string. An empty list gives empty text. With multiple parts the runtime checks the total size before allocating once. The compiler also combines ordinary chains of up to eight text additions when each intermediate is consumed directly by the next addition.

The runtime applies counting sort to bytes, insertion sort to small word inputs and stable radix passes to larger word inputs. Medium-sized lists can use one high-digit partition followed by insertion within the ordered groups. Skewed groups fall back to full radix passes. It skips digits shared by every word. String sorting moves references in a temporary array. For 64 to 65,536 strings, it partitions on varying bits of the first eight bytes and compares complete strings within each partition. Identical prefixes fall back to a stable merge. All methods preserve duplicate values. Sorting requires an exclusive borrow.

## Owned vector rows

Use `vectors(count)` for a fixed number of independent word vectors and `byteVectors(count)` for byte vectors. Every row starts empty and grows separately. This supports a bounded set of connection buffers or a table of groups. See [rows.vel](../examples/rows.vel).

```vela
fn receive(mut data: byteVector, chunk: string) {
    push(mut data, chunk)
}

fn main() {
    pending = byteVectors(8)
    receive(mut pending[2], "Pico")
    ready = byteVector()
    swapRow(mut pending[2], mut ready)
    print(ready.len)
}
```

- The table's `.len` is its row count. Pass `table[i]` to a matching vector parameter. Pass `mut table[i]` for a mutable borrow. Indices are checked before the call. A mutable argument reserves the whole table for that call, including other rows.
- `swapRow(mut table[i], mut v)` exchanges the row and a standalone vector of the same kind, including their lengths and capacities. No elements are copied. With an empty vector, this takes the payload and leaves an empty row.
- Pass the entire table as `vectors` or `byteVectors` or transfer it with `move`. The table owns every row and releases all remaining allocations at scope exit. Rows cannot be copied, returned or held as local aliases.
- For a zero-based loop containing a single append of a pure arithmetic expression, the compiler can reserve one suffix and store each value directly. If arithmetic might trap, a byte might exceed 255 or the loop accesses memory, it keeps the ordinary per-append checks.

## Returning vectors

The standalone compiler accepts `vector`, `stringVector` and `byteVector` as return types. Return a fresh vector directly or transfer a local with `return move`. A parameter is borrowed and cannot be moved out of the function.

```vela
fn names() -> stringVector {
    return ["Pico", "Flores"]
}

fn lengths() -> vector {
    sizes = vector()
    for name in names() { push(mut sizes, name.len) }
    return move sizes
}

fn main() {
    for size in lengths() { print(size) }
}
```

This prints `4` and `6`. A loop evaluates its source once. You can also write `for name in ["Pico", "Flores"]`. A nonempty list of strings creates a `stringVector`. A list of numbers creates a byte buffer. Use `array(n)` to hold values above 255.

A [typed result](typed-results.md) can wrap any of these three vectors. `success(v)` saves an independent copy. Extracting the vector with `.value` or `?` gives the caller its own copy. A failed result has an empty vector.

## Storage reuse and checked fills

While row tables are live, the runtime can reuse discarded vector blocks of
the same byte size. The thread-local cache holds at most 128 KiB of payload
and releases every cached allocation when its last row table leaves scope.
Capacity and length are separate. A reused vector starts empty, and no
read can observe its storage until the corresponding element is initialized.

On Linux x86-64, a counted loop that fills a new word vector can
reserve the same capacity that repeated doubling would reach. When
a local vector goes out of scope, the runtime can reclaim its large
buffer if it occupies the last block in the arena. A later fill can
write directly over that space and clear only the spare words
and padding. Ordinary allocations still return zeroed memory. If the
reservation would exceed the available space, the loop uses checked
growth as usual.

The compiler can fill a reserved suffix for ranges of the form
`seed ^ (i * scale)` and `bias + ((seed + i) & mask)`. Word arithmetic wraps.
For byte appends, the mask and bias must prove every value fits in one byte.
Both paths write all elements. Additional side effects and unproven ranges
retain the ordinary checked operations.
