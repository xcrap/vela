# JSON

Use `import json` for the [Vela API](src/json.vel). The [native scanner](src/scan.c) accepts NUL-free UTF-8, validates escapes and surrogate pairs and limits nesting to 128 containers. It checks up to 16 ordinary string bytes at a time on Apple Silicon. Repeated keys keep their first position and final value. Use `?` to propagate failures. A program that also imports `http` uses equivalent [Vela code](src/portable.vel) when that lets it run without the C runtime.

On Linux x86-64, the self-hosted [linker](../vela/native/x86json.vel) uses SSE2 to check up to 16 bytes at once for string delimiters, backslashes, control bytes, decimal digits and JSON whitespace. Each load stays within the input. Short tails use byte checks. The [streaming example](../../bench/homepage/streams/stream.vel) hashes each decoded byte in order. The scanner folds ordinary runs and the eight single-byte escapes, stopping before a Unicode escape so the parser can validate it and decode any surrogate pair. The fixed-point scanner returns the coefficient, the input width and the number of fractional digits in one pass for unsigned magnitudes up to 19 digits. The caller handles the sign and delimiters. Exponents, longer inputs and invalid spellings go through the full number reader. For unescaped keys and string values, the scanner can return the end and decoded byte length together. It checks full literal spellings before accepting a boolean or null. Integer scans leave fractions and exponents to the full grammar. Other targets use the [portable scanner](src/portable.vel).

The Linux [stream driver](../../bench/homepage/streams/stream.vel) reads a complete value with a stack of at most 128 closing delimiters. It checks the end of the document before printing any results. Its [x86-64 reader](../vela/native/x86members.vel) can check two blocks of indentation together. Short input, unusual layouts and numbers that need the full converter retain the portable path.

The [portable number reader](src/portable.vel) rounds both ends of a 19-digit prefix interval. When these round to adjacent values, it can compare the remaining digits with the exact midpoint using a 64-bit fractional remainder. An exact tie selects the even significand. If the denominator does not fit, the full converter decides. The [Linux comparison](../../bench/results/v0.9-linux-json-checked/README.md) includes both spellings of long coefficients and a separate test of short documents.

The streaming reader converts short decimal coefficients directly to binary64. For coefficients above 2⁵³, it checks the exact rounding residual and delegates difficult cases to the full decimal reader. On Apple Silicon, `json.stream` reads numbers of up to 19 digits with any exponent in its kernel, from the smallest subnormal number to the largest double, in about 50 cycles for 17 digits and an exponent. Numbers of up to 63 digits take about 100 cycles. Longer ones and the rare values that 128 bits cannot decide go to the Vela reader. An earlier Apple Silicon run measured about 4,500 cycles for 60 characters near a midpoint, before the portable remainder check. Inside an array, it can read adjacent compact numeric arrays into a scratch buffer of 256 numbers. It commits only complete rows. The ordinary parser resumes at the first uncommitted row on a full buffer, whitespace, unsupported number or malformed input.

On Apple Silicon, [number kernels](src/arm64/number.s) replace both steps. They accept, refuse and return exactly what the Vela functions do. A row kernel first lists the end of every number in up to 512 bytes, then converts two numbers at a time, so the length of one number does not delay the next. Two divisions and an exact remainder round every coefficient correctly without a table of long powers. Run `python3.12 -B packages/vela-json/tests/number_test.py` after changing them. It checks about four million values against Python and places text and results against inaccessible pages.

In `json.stream`, a general path reads numbers with an exponent, and numbers of 17 to 19 digits that it cannot convert two at a time. It multiplies the digits by a power of ten from one 800-byte table. The comment next to the table bounds the error. If the result is too close to the middle between two doubles, a second step repeats the product with 128-bit factors. What is still undecided goes to a second kernel, as do numbers with more digits. It cuts them to the first 19 digits, w, and rounds the 128-bit products for w and w + 1. If both give the same double, the digits left out cannot matter. A value exactly on a middle goes to its even neighbour in either kernel. The Vela reader decides what is left. It takes the same step on every target and reads all digits only next to an exact middle. It also reads numbers of more than 63 digits and those in the last 80 bytes of a text. To measure these paths, write four files of numbers with `python3.12 bench/homepage/streams/number_corpora.py DIR`.

The streaming reader also uses its scratch buffer for flat objects. It stores a hash and byte length for each unescaped key, followed by either the binary64 bits of a nonnegative integer of up to 18 digits or a tag for an empty object or array. It checks every key and value, including duplicates. An escaped key, another value type, insufficient scratch space or insufficient nesting depth sends the object to the ordinary reader. Only a complete object contributes to the local totals, which the reader adds to the output after validating the whole document.

The event reader keeps the active container’s count in a local variable. It writes the count to the tape when a nested value needs that variable or the container closes. Empty objects and arrays still count as individual values. Invalid input clears the descriptors written by that traversal.

When validating objects with scalar values, the [scanner](src/prefix.h) remembers the first eight quoted keys and their separators within the current parent. It compares exact bytes in the original document before reusing a checked spelling. It still parses every value. More fields, nested values, unusual spacing and other unsupported layouts use the ordinary parser. Row projections can also reuse checked key separators. The event API always walks each key and value.

## Look up multiple fields

```vela
import json

fn main() {
    doc = readFile(arg(1))?
    fields = dict()
    json.index(doc, mut fields)?
    name = json.stringAt(doc, fields["name"])?
    version = json.stringAt(doc, fields["version"])?
    print(name + "@" + version)
}
```

`index` validates an entire object once, replaces the dictionary with the byte offsets of its direct members and returns the input on success. A failure empties the dictionary. Nested values are validated without building a tree. Keep the same immutable document when using its offsets. A missing key reads as zero, which `stringAt` rejects. A positive offset must point to a quoted string for `stringAt` to decode it. Use `slice(doc, start, json.next(doc, start))?` for a raw value after checking that `start` is nonzero.

## Walk an array of objects

`object(doc, start, mut fields)` reads a single object after optional whitespace. It replaces the dictionary with offsets of all direct members. `project(doc, start, mut fields)` reuses the existing keys and sets absent offsets to zero. Both return the byte after the closing brace, or zero on failure. A failed projection resets every offset. Neither operation checks bytes following the object. Validate the entire input once with `parse` or `index` before iterating. See the [token export reader](https://github.com/xcrap/vela-tokens/blob/main/main.vel) for an example.

## Hash strings in batches

`json.hashSpans(doc, mut spans, used, seed, factor, mut out)` hashes many strings of one document. Each string takes two words in `spans`: the source offset after its opening quote, then twice the length of its raw text, plus one if it contains escapes. `used` counts words. Every string starts from `seed` and applies `h = (h ^ byte) * factor` to its decoded bytes. The call adds the wrapping sum of all hashes to `out[0]` and the decoded size to `out[1]`. It returns no hash of a single string. Every span has to be a whole string of a document that `json.stream` accepted: with other escapes the sum is unspecified or the program stops, but the call never reads outside of the text. A span outside the document fails before `out` changes.

A hash of this kind takes several cycles per byte when strings are folded one after another. Collect up to 1,024 spans before each call, so that the [Apple Silicon kernel](src/arm64/hash.s) can work on up to 64 strings at once. It needs an odd factor and at least eight spans. Other calls and other targets fold each string in turn.

After changing it, run `python3.12 packages/vela-json/tests/hash_kernels.py` and `span_check.py` in the same folder. Run `key_kernels.py` after changing how keys are compared.

## Single lookups

`parse` validates the entire input. `get` reads a field as text, `getString` requires a string, `raw` preserves a field’s JSON encoding, `at` selects an array element and `quote` encodes a string. Each single lookup validates its entire document. See the [usage app](../../examples/usage/main.vel).

Run `python3 packages/vela-json/tests/json_api.py` from the workspace root. After changing how strings are scanned or decoded, also run `python3 packages/vela-json/tests/string_kernels.py`. It compares the [Apple Silicon kernels](src/arm64/string.s) with scalar references next to protected pages, and the compiled functions with Python on every `\uXXXX` escape.

After changing integers or repeated rows, run `arm64_numbers.py`, `arm64_rows.py`, `arm64_records.py` and `numeric_rows_test.py` in the same folder. The first three check the kernels for [integers](src/arm64/number.s), [records of one layout](src/arm64/row.s) and [records of any layout](src/arm64/record.s) against C models next to protected pages. The last compares whole projections with Python, with the kernels and without them. `stream_rows_test.py` does the same for every call of `json.streamRows`, in batches of 1 to 70 and more rows.

`json.scan`, `json.get`, `json.at`, `json.index` and the projections step over arrays and objects with one [validation kernel](src/arm64/value.s) on Apple Silicon. It walks a value directly when its brackets close within 64 bytes, and first builds an index of its tokens when they do not. Near the end of the text, flat values of up to 16 bytes stay in the Vela code. Run `python3.12 -B packages/vela-json/tests/value_test.py` after changing it. That test checks every rule of `stream_rules.py`, each depth and every truncated text, with unrelated bytes around the value.

On Apple Silicon, `python3.12 -B packages/vela-json/tests/differential.py` compares every native kernel with its portable Vela body. Expect it to take one to three minutes, and more on a busy Mac. Add names such as `test_sweep` to run only those tests. It places text and buffers against inaccessible pages, passes offsets, sizes and state words outside their contract, and checks results against two readers written from RFC 8259 alone. It also plants known defects and fails if it misses one. `beside.c` places texts next to the stack of the stream kernels and 2^32 bytes away from it, and checks that they still take their shortcut to the first number of a short text. For a new kernel, add one line to `TABLE`. Use `--long CALLS --seed N` for a longer random run and `--root CHECKOUT` to test another checkout.

After changing a function inside a kernel, run `python3 packages/vela-json/tests/live_registers.py FILE LABEL`. It lists the registers that are still needed after each call of that function, and which of them the function changes.

[What is validated, and when](VALIDATION.md) lists each rule with its test and compares the checks of other JSON readers. Run `python3.12 -B packages/vela-json/tests/stream_rules.py` after changing `json.stream` or its kernel. `stream_stretches.py` beside it covers long strings and text with many `\uXXXX`, for which the kernel has loops of its own. `unicode_masks.py` checks the masks of the second one against a byte by byte model. `stream_ends.py` covers short documents and the last 512 bytes of a text, which the kernel reads from a copy with space behind it.

## Write JSON into a reusable buffer

`appendString(mut out, value)` adds a quoted, escaped string to a byte vector. Quotes and backslashes take a backslash and every control byte becomes `\u00` with two lowercase digits, as in `quote`. `appendValue(mut out, doc, start)` validates the value at a source offset and adds it without the whitespace between its tokens. Strings and numbers keep their spelling. It returns the byte after the value, or zero for invalid JSON, which leaves the buffer unchanged.

```vela
import builder
import json

fn main() {
    doc = readFile(arg(1))?
    fields = dict()
    fields["age"] = 0
    fields["name"] = 0
    values = array(2000)
    rows = json.numericRows(doc, "people", 1, mut fields, mut values)
    if rows == 0 { fail("expected up to 1000 people") }
    out = byteVector()
    for i in 0..rows - 1 {
        if values[2 * i] >= 18 && values[2 * i + 1] != 0 {
            push(mut out, "{\"name\":")
            json.appendValue(mut out, doc, values[2 * i + 1])
            push(mut out, ",\"source\":")
            json.appendString(mut out, arg(1))
            push(mut out, "}\n")
        }
    }
    print(builder.finish(out)?)
}
```

`clear(mut out)` keeps the storage for the next document, so a buffer that has grown to its largest size causes no further allocation. Use [`builder.appendU64` and `builder.appendI64`](../../docs/builder.md) for computed integers. Offset zero is the start of the document, so check that an offset from `index` or `rows` is not zero before passing it on.

To minify a whole document, append the value at offset zero and check that nothing else follows it:

```vela
end = json.appendValue(mut out, doc, 0)
if end == 0 || json.skip(doc, end) != doc.len { fail("invalid JSON") }
```

On Linux x86-64, the self-hosted compiler checks containers with a [stack of at most 128 closing delimiters](../vela/native/x86validate.vel). It can skip 16 spaces at a time after a line break. Unicode escapes still go through the portable parser. The [writer](../vela/native/x86writer.vel) copies validated spans and batches records with a matching layout, including arrays of strings. A mismatched layout returns to the ordinary reader.

The [string writer](../vela/native/x86quote.vel) and [whitespace remover](../vela/native/x86compact.vel) check CPU and operating system support before using AVX-512 VBMI2. The writer inserts backslashes before quotes and backslashes. The compactor tracks quoted regions across block boundaries, keeping spaces inside strings. Other processors use SSE2 for ordinary string runs and a byte loop for compaction. When the destination fills, Vela grows the vector and resumes at the next unconsumed byte without splitting an escape.

On Apple Silicon the [output kernels](src/arm64/quote.s) encode and copy 16 to 64 bytes at a time. They check every store against the real end of the buffer and return to the Vela code when a vector has to grow. Run `python3 packages/vela-json/tests/quote_test.py` for their guard page tests and see the [transform comparison](../../bench/homepage/json/README.md) for measurements.

## Project rows in one pass

```vela
import json

fn main() {
    doc = readFile(arg(1))?
    fields = dict()
    fields["name"] = 0
    fields["city"] = 0
    offsets = array(200)
    result = json.rows(doc, "people", mut fields, mut offsets)
    if result == 0 { fail("expected up to 100 people") }
    for i in 0..result - 1 {
        print(json.stringAt(doc, offsets[2 * i])?)
    }
}
```

`rows` validates the complete top-level object. The last matching key must hold an array of objects. Select at least one field. The output contains one source byte offset per field in dictionary insertion order, row by row. A missing field has offset zero. The dictionary retains its keys and resets values to zero. A successful call returns the number of rows **plus one**, including one for an empty array. A malformed document, wrong shape or insufficient output space returns zero. This API lets [Tokens](https://github.com/xcrap/vela-tokens/blob/main/main.vel) avoid reparsing the whole entries array.

The [portable Vela implementation](src/portable.vel) keeps a per-call cache for the first 32 keys of a record. It reuses the column number only when the quoted key, intervening whitespace and colon match byte for byte. It checks every value and reparses changed keys, later columns and escaped spellings as needed. Event generation computes the decoded length while scanning each string. The self-hosted scanner writes scalar events directly to the output and tracks at most 128 open containers by their offsets in that output.

The [row scanner](src/layout.h) compares the opening brace or preceding separator, whitespace, key and colon together against a previously checked spelling at the same column. A different layout goes through ordinary syntax checks. The scanner can find the end of one to seven decimal digits in a single bounded eight-byte read. It uses this path only for a nonzero first digit followed by digits and a comma or closing brace. Leading zeroes, fractions, exponents, short tails and other spellings go through the ordinary JSON validator.

## Read unsigned counters

`json.numericRows(doc, key, count, mut fields, mut values)` uses the same row layout and return convention as `json.rows`. Put counters first in dictionary insertion order. Each of the first `count` fields must be present in every row and contain an unsigned integer from 0 through 18446744073709551615. A sign, fraction, exponent, nonnumeric value or overflow fails the projection. The remaining fields keep their original byte offsets so callers can handle decimals without rounding. A count of zero behaves like `json.rows`. A count greater than the number of selected fields fails.

The portable scanner compares each key prefix, including whitespace and separators, against an earlier record. It learns the layout from the first record and again after two consecutive records differ. If layouts keep changing, it tries less and less often. It packs prefixes of up to six bytes into one word with their width and column number. For longer prefixes it compares up to three eight-byte words per key. It discards any bytes that follow a short prefix before comparing it. A changed prefix or a value outside the fast path sends the entire current row back through the ordinary parser.

The scanner validates the entire document, including ignored fields. For repeated layouts it scans consecutive digits and decodes counters up to 19 digits directly. Longer counters return to the ordinary parser for a full unsigned 64-bit range check when the row ends. If a key repeats, the last value wins. An earlier value may have the wrong type but must still be valid JSON. Failed counter conversion clears the projected output and returns zero. See the [token export reader](https://github.com/xcrap/vela-tokens/blob/main/main.vel) for an example.

## Read an array of records in batches

`json.numericRows` needs room for every row. `json.streamRows` reads the same kind of records into a buffer of any size, from one row up. This program prints the ID of every record with status 500:

```vela
import json

fn main() {
    doc = readFile(arg(1))?
    fields = dict()
    fields["id"] = 0
    fields["status"] = 0
    rows = array(2 * 4096)
    state = array(4)
    found = vector()
    result = 2
    while result == 2 {
        result = json.streamRows(doc, mut state, 2, mut fields, mut rows)
        for i in 0..state[1] {
            if rows[2 * i + 1] == 500 { push(mut found, rows[2 * i]) }
        }
    }
    if result == 0 { fail("invalid record near byte " + text(state[0])) }
    for i in 0..found.len { print(text(found[i])) }
}
```

- **Result:** 2 means that the buffer is full and another record follows, 1 that the array is complete and valid, and 0 that the document or an argument is wrong. After each call `state[1]` is the number of rows in the buffer, also with a 1. It is 0 after a 0.
- **Rows are provisional until the result is 1.** The array can still turn out to be invalid at its last byte. Collect what you need, as above, and print or store it only after the 1. Beyond the document itself, memory then grows with the matches and not with the number of records.
- **Records:** fields, `count`, repeated keys and the limits of a number follow `json.numericRows`. A record that lacks one of the first `count` fields, or has no unsigned integer there, makes the document invalid. With a count of zero every column is an offset.
- **Place of the array:** the array has to be the whole document if `state[0]` starts at 0. To read an array inside a document, set `state[0]` to its offset, for example from `json.index`. `state[0]` ends up right behind that array, and nothing after it is checked.
- **Errors:** after a 0, `state[0]` is the start of the wrong record, or the wrong byte between two records. A finished state gives 0 on every further call.
- **State:** start with four zero words and leave them alone between calls. Impossible words give 0. Pass the same document, fields and `count` to every call. With others the rows mean nothing, but no call reads or writes outside of its arguments.

Each call learns the layout of the records again, so very small buffers are slow. On an M4 Pro, batches of 256 rows took the [homepage filter](../../bench/homepage/cli.vel) 2 to 6% more cycles than batches of 4,096, and batches of 1,024 up to 16,384 rows were within 3%.

## Traverse a source-backed document

`count = json.events(doc, mut tape)` validates one complete document and emits events in preorder. Allocate `tape = array(doc.len + 1)` for the worst case or use a smaller caller-defined bound. Invalid input or insufficient space returns zero. The first `2 * count` words are meaningful after success. Each pair is a descriptor and the original source byte offset. Keep the document available for any subsequent reads.

- `descriptor & 255` gives the tag. A container uses `'['` or `'{'`, a key uses `'k'`, a string uses `'"'`, a number uses `'0'` and literals use `'n'`, `'t'` or `'f'`.
- `descriptor >> 8` gives the number of direct elements or members for a container, decoded UTF-8 byte length for a string or key, original token length for a number, and zero for a literal.
- A container precedes its children. Each object key immediately precedes its value. This traversal emits every key occurrence in source order, including duplicates. The dictionary APIs above retain the final value instead.

## Stream a document of any size

`json.stream` validates a document and delivers its tokens in bounded steps. It needs no tree and no index, and its memory does not grow with the document.

```vela
state = array(16)
keys = array(2048)
strings = array(2048)
numbers = array(2048)
result = 2
while result == 2 {
    result = json.stream(doc, mut state, mut keys, mut strings, mut numbers)
    if result == 0 { fail("invalid JSON near byte " + text(state[0])) }
    // Read state[10] words of keys, state[11] of strings, state[12] of numbers.
    state[10] = 0
    state[11] = 0
    state[12] = 0
}
```

- The result is 1 for a complete valid document, 2 when a column is full and 0 for invalid input. Treat what you have read as provisional until the result is 1.
- A key or string takes two words: the offset of its first byte, then `raw length * 2`, plus 1 if it contains an escape. `json.hashSpans` folds a whole column at once.
- A number takes one word, its correctly rounded binary64 bits. A number too large for binary64 is invalid.
- `state[5]` to `state[9]` count objects, arrays, `true`, `false` and `null`.

To read a file in windows, set `state[14] = 1` while more text follows. The result 3 then means that the window ends inside a token or between two. Drain the columns first, because their offsets refer to the current window. Start the next window with the bytes from `state[0]` on, add at least one byte, set `state[0] = 0` and call again. Clear `state[14]` for the last window. A token that does not fit in the window returns 0 instead of asking forever. Some malformed tokens at the very end of a window are reported with the next one.

A window of `json.stream` is a string, so it has to end between two characters. Use `json.streamBytes` for windows that end anywhere.

[stream_test.py](tests/stream_test.py) ends a window at every byte of its documents and compares the result with Python. [columns.vel](../../bench/homepage/streams/columns.vel) is a complete program.

## Stream bytes in windows

`json.streamBytes` reads a `u8[]`, a `Blob` or a [view](../../docs/byte-views.md) with the results, columns and state words of `json.stream`. A window can end inside a token or a character.

```vela
import json

// Count the numbers of a document, size bytes at a time.
fn count(data: u8[], size: u64) -> u64 {
    state = array(17)
    keys = array(2048)
    strings = array(2048)
    numbers = array(2048)
    total = 0
    at = 0
    n = 0
    result = 3
    while result > 1 {
        if result == 3 {
            n = size
            state[14] = 1
            if n >= data.len - at {
                n = data.len - at
                state[14] = 0
            }
            state[0] = 0
        }
        result = json.streamBytes(view(data, at, n), mut state, mut keys, mut strings, mut numbers)
        if result == 0 { fail("invalid JSON near byte " + text(at + state[0])) }
        total = total + state[12]
        state[10] = 0
        state[11] = 0
        state[12] = 0
        if result == 3 { at = at + state[0] }
    }
    return total
}
```

- **The state has 17 words**, one more than for `json.stream`. A string is valid UTF-8 by its type. Bytes are not, so this function checks them, and `state[16]` counts the bytes from `state[0]` on that it has checked. A full column and the rest in the next window then need no second check. A shorter state returns 0 and stays as it is.
- **Start each window with the unread rest, unchanged.** `state[16]` is true only for those bytes, and the call relies on it. If you set it yourself or put other bytes there, invalid UTF-8 among them can be accepted.
- **A token has to fit in the window.** If `state[0]` is zero after the result 3, pass a longer window. Without more bytes the next call returns 0. Memory is therefore bounded by the longest token, not by the document.
- **Invalid UTF-8 and a zero byte return 0**, where a control byte in the same place would: `state[0]` is the opening quote of the string or key around the byte, or the byte itself outside of strings.
- **Use windows of at least 64 KiB.** Without hashing, three documents then took 1.07 to 1.21 times the cycles of `json.stream` on an M4 Pro, against 1.6 to 2.7 times in windows of 4 KiB.
- On Apple Silicon a kernel reads the window in place. Only the last bytes of a window and a few rare numbers are copied. Other targets copy each window once, in blocks of up to 64 KiB, to turn bytes into text. Only a token longer than that needs a longer block.

To read a file in constant memory, open it once and read each window into the same [buffer](../../docs/file.md):

```vela
import fs
import json

// Count the numbers of an open file, one buffer at a time.
fn countIn(file: u64, size: u64, mut buffer: u8[]) -> Result<u64> {
    state = array(17)
    keys = array(2048)
    strings = array(2048)
    numbers = array(2048)
    total = 0
    at = 0
    n = 0
    result = 3
    while result > 1 {
        if result == 3 {
            n = fs.readAt(file, at, mut buffer)?
            state[0] = 0
            state[14] = 0
            if n == buffer.len { state[14] = 1 }
        }
        result = json.streamBytes(view(buffer, 0, n), mut state, mut keys, mut strings, mut numbers)
        if result == 0 { return failure("invalid JSON near byte " + text(at + state[0])) }
        total = total + state[12]
        state[10] = 0
        state[11] = 0
        state[12] = 0
        if result == 3 {
            if state[0] + buffer.len == n { return failure("a token is longer than the buffer at byte " + text(at)) }
            at = at + state[0]
        }
    }
    return success(total)
}

fn main() {
    buffer = heap(1_048_576)
    print(fs.open(arg(1), mut buffer, countIn)?)
}
```

The unread rest is read from the file again, so nothing has to be moved. This works for regular files only, and the file must not change while it is read. A token longer than the buffer needs a larger one, and the program says so.

`json.hashSpansBytes` takes the same arguments as `json.hashSpans`, with bytes in place of the string, and returns the same sums. Pass it the window that the spans refer to.

[stream_bytes_test.py](tests/stream_bytes_test.py) reads every document of the other stream tests in windows of 1 to 64 and more bytes, and compares each result, position, state and column with one call over the whole document.
