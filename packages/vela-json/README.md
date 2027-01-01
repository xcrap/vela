# JSON

Use `import json` for the [Vela API](src/json.vel). The [native scanner](src/scan.c) accepts NUL-free UTF-8, validates escapes and surrogate pairs and limits nesting to 128 containers. It checks up to 16 ordinary string bytes at a time on Apple Silicon. Repeated keys keep their first position and final value. Use `?` to propagate failures. A program that also imports `http` uses equivalent [Vela code](src/portable.vel) when that lets it run without the C runtime.

On Linux x86-64, the self-hosted [linker](../vela/native/x86json.vel) uses SSE2 to check up to 16 bytes at once for string delimiters, backslashes, control bytes, decimal digits and JSON whitespace. Each load stays within the input. Short tails use byte checks. The [streaming example](../../bench/homepage/streams/stream.vel) hashes each decoded byte in order. The scanner folds ordinary runs and the eight single-byte escapes, stopping before a Unicode escape so the parser can validate it and decode any surrogate pair. The fixed-point scanner returns the coefficient, the input width and the number of fractional digits in one pass for unsigned magnitudes up to 19 digits. The caller handles the sign and delimiters. Exponents, longer inputs and invalid spellings go through the full number reader. For unescaped keys and string values, the scanner can return the end and decoded byte length together. It checks full literal spellings before accepting a boolean or null. Integer scans leave fractions and exponents to the full grammar. Other targets use the [portable scanner](src/portable.vel).

The streaming reader converts short decimal coefficients directly to binary64. For coefficients above 2⁵³, it checks the exact rounding residual and delegates difficult cases to the full decimal reader. Inside an array, it can read adjacent compact numeric arrays into a scratch buffer of 256 numbers. It commits only complete rows. The ordinary parser resumes at the first uncommitted row on a full buffer, whitespace, unsupported number or malformed input.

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

## Single lookups

`parse` validates the entire input. `get` reads a field as text, `getString` requires a string, `raw` preserves a field’s JSON encoding, `at` selects an array element and `quote` encodes a string. Each single lookup validates its entire document. See the [usage app](../../examples/usage/main.vel).

Run `python3 packages/vela-json/tests/json_api.py` from the workspace root.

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

The portable scanner compares each key prefix, including whitespace and separators, against the first record. It packs prefixes of up to six bytes into one word with their width and column number. For longer prefixes it compares up to three eight-byte words per key. It discards any bytes that follow a short prefix before comparing it. A changed prefix or a value outside the fast path sends the entire current row back through the ordinary parser.

The scanner validates the entire document, including ignored fields. For repeated layouts it scans consecutive digits and decodes counters up to 19 digits directly. Longer counters return to the ordinary parser for a full unsigned 64-bit range check when the row ends. If a key repeats, the last value wins. An earlier value may have the wrong type but must still be valid JSON. Failed counter conversion clears the projected output and returns zero. See the [token export reader](https://github.com/xcrap/vela-tokens/blob/main/main.vel) for an example.

## Traverse a source-backed document

`count = json.events(doc, mut tape)` validates one complete document and emits events in preorder. Allocate `tape = array(doc.len + 1)` for the worst case or use a smaller caller-defined bound. Invalid input or insufficient space returns zero. The first `2 * count` words are meaningful after success. Each pair is a descriptor and the original source byte offset. Keep the document available for any subsequent reads.

- `descriptor & 255` gives the tag. A container uses `'['` or `'{'`, a key uses `'k'`, a string uses `'"'`, a number uses `'0'` and literals use `'n'`, `'t'` or `'f'`.
- `descriptor >> 8` gives the number of direct elements or members for a container, decoded UTF-8 byte length for a string or key, original token length for a number, and zero for a literal.
- A container precedes its children. Each object key immediately precedes its value. This traversal emits every key occurrence in source order, including duplicates. The dictionary APIs above retain the final value instead.
