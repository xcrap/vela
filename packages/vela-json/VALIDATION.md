# What is validated, and when

This note lists every rule that Vela's JSON readers enforce with the test that covers it. It then compares Vela with the three other readers of the [stream comparison](../../bench/homepage/streams/), because they do not all check the same things at the same time.

## Rules and their tests

`parse`, `index`, `events` and the other readers of a whole document share one grammar. `json.stream` has its own reader, written once in Vela and once for Apple Silicon. Tests in the second column belong to [differential.py](tests/differential.py), tests in the third to [stream_rules.py](tests/stream_rules.py). Both run every document through the native kernels and through the portable Vela code, and take the verdict from readers written from RFC 8259 alone.

| Rule | Whole documents | `json.stream` |
| --- | --- | --- |
| Only space, tab, LF and CR separate tokens | `test_json_whitespace_and_byte_offsets` in [portable_test.py](tests/portable_test.py) | `test_whitespace` |
| Commas between items, none before a closing bracket | `test_edits_of_small_documents` | `test_commas` |
| A colon after every key | `test_edits_of_small_documents` | `test_colons` |
| Keys are strings | `test_edits_of_small_documents` | `test_keys_are_strings` |
| Brackets match and close | `test_edits_of_small_documents` | `test_brackets`, `test_unclosed` |
| Nothing but whitespace after the document | `test_edits_of_small_documents` | `test_end_of_document` |
| At most 128 open containers | `test_nesting` | `test_depth` |
| Exact `true`, `false` and `null` | `test_edits_of_small_documents` | `test_literals` |
| No raw control byte in a string | `test_escapes` | `test_control_bytes` |
| No zero byte anywhere, for `json.streamBytes` | not possible in a string | `test_zero_bytes` |
| Only the eight short escapes and `\u` | `test_escapes` | `test_escape_letters` |
| Four hexadecimal digits after `\u` | `test_escapes` | `test_hex_digits` |
| No `\u0000` | `test_escapes` | `test_escaped_nul` |
| Surrogates only as a high and low pair | `test_escapes` | `test_surrogates` |
| Number grammar | `test_edits_of_small_documents` | `test_number_grammar` |
| Numbers fit binary64 | not checked, they stay text | `test_number_range` |

Text is checked before JSON sees it. `readFile` and `scan.asText` accept only UTF-8 without NUL. [utf8_test.py](../../tools/darwin/utf8_test.py) covers the Apple Silicon validator and [utf8_reference.c](../vela/tests/utf8_reference.c) the portable one.

`json.streamBytes` takes bytes, so it checks the text itself. Tests in this table belong to [stream_bytes_test.py](tests/stream_bytes_test.py).

| Rule | Test |
| --- | --- |
| Invalid UTF-8 and a zero byte are refused where a control byte in the same place would be: at the opening quote of the string or key around it, or at the byte itself outside of strings | `test_invalid_text` |
| The place is the same for every window size, and for a cut at any offset, also inside the invalid character | `test_invalid_text`, `test_one_cut_at_every_offset` |
| A character that a window cuts is judged with the next window, and fails if there is none | `test_one_cut_at_every_offset` |
| Every result, position, state word and column is the same as over the whole text | `test_documents_of_the_other_suites`, `test_blocks` |

`readFile` and `scan.asText` refuse the same text, but they report no position. Each byte is checked in the window that first completes its character. `state[16]` carries this over full columns and into the next window. On Apple Silicon the kernel then reads the window in place. The Vela code, which reads the end of each window there and everything on other targets, copies the text in blocks with `scan.asText`, which checks it again.

### State of json.stream

A caller owns the state array and can write anything into it, so each call checks it first. Corrupt state gives 0, like invalid input, and a failed stream stays failed.

| Rule | Test |
| --- | --- |
| The state has 16 words, keys and strings have room for two and numbers for one | `test_short_arrays` |
| The state of `json.streamBytes` has 17 words, and the count of checked bytes stays inside the window | `test_state` in [stream_bytes_test.py](tests/stream_bytes_test.py) |
| The cursor lies inside the text | `test_state_cursor` |
| The position in the grammar exists, and failure and success are final | `test_state_position` |
| The position fits the innermost container | `test_state_position_against_container` |
| At most 128 containers are open | `test_state_depth` |
| No container is recorded above the current depth | `test_state_kinds_above_depth` |
| The used words of a column do not exceed its length | `test_state_used_words` |
| The window flag is 0 or 1, and a new window brings more text than the last one left | `test_windows` |
| A window that ends inside a token asks for more, and never excuses text that is already wrong | `test_windows` |
| All rules hold at every place where the kernel reads on, and nothing is left over from an earlier call | `test_refills`, `test_resumed_calls` |

To confirm that the tests notice a missing rule, single checks were removed one at a time: 42 from the Vela source of `json.stream` and the functions it shares, 44 from its kernel and 11 from the readers of whole documents. A named test failed for all but two. Those two are the check of the cursor in each form, which is redundant: no later step accepts a cursor behind the text.

### Batches of records

`json.streamRows` accepts the same records as `json.numericRows`, with the same rows. Tests without a file name belong to [stream_rows_test.py](tests/stream_rows_test.py). It works out every call in Python: the result, the position, the number of rows and the rows.

| Rule | Test |
| --- | --- |
| Batches of any size give the same rows, and 2 only in front of another record | `test_every_batch_size`, `test_layouts_that_change_at_a_border` |
| The result is 1 only for a complete and valid array, with nothing but whitespace behind it if it is the whole document | `test_every_cut`, `test_random_damage` |
| After a 0 the position is the start of the wrong record or the wrong byte between two, for every batch size | `test_wrong_records_at_a_border`, `test_random_damage` |
| A finished state gives 0 and keeps its position | every call in `trace` |
| The state has four words, the array starts inside the text, a row fits in the buffer and `count` is at most the number of fields | `test_arguments`, `test_batches_with_any_state` in [differential.py](tests/differential.py) |
| No state, and no change of fields or `count` between two calls, makes it read or write outside of its arguments | `test_batches_with_any_state` in [differential.py](tests/differential.py) |
| A document can be larger than an array of all its rows could be | `test_a_document_above_80_megabytes` |

We also removed or changed single lines of this reader and of the loop it shares with `json.numericRows`, 60 times in all. A test failed for all but ten. Seven of those only change how soon the reader learns a layout, and three are checks that another one repeats.

## Linux subtree and number tests

The Linux complete-file driver starts a subtree at the first non-whitespace byte. The reader returns the offset after that value and leaves separator or end checks to its caller. An invalid subtree returns zero without changing the caller’s totals.

- [x86flat_test.py](../vela/native/x86flat_test.py) compares the native reader, its SSE2 path and the plain Vela body against Python. It tests every cut of nested texts, offsets, short result buffers and escaped keys. Three deliberate errors check that it notices a missing number sum, a counter written on failure and an invalid separator.
- [x86parsefloat_test.py](../vela/native/x86parsefloat_test.py) checks long coefficients, every cut through a midpoint with a negative exponent and malformed continuations. [number_test.py](tests/number_test.py) compares the portable remainder with Python and the full exact converter.
- [scan_fast_test.py](../vela/bootstrap/core/scan_fast_test.py) checks the byte and vector paths for short ASCII text, planted validation errors and reads next to inaccessible pages. The [checked Linux runs](../../bench/homepage/streams/README.md#checked-linux-comparisons) repeat UTF-8 validation on every pass in addition to the public driver’s initial file check.

## What each reader checks on every pass

The comparison parses one document 20 or 30 times from the same buffer.

### UTF-8

Vela checks UTF-8 once. A `string` holds only valid UTF-8 and cannot change afterwards, so the parser relies on its type. The other three take raw bytes and check them during every pass.

| Reader | UTF-8 on each pass | How |
| --- | --- | --- |
| Vela | none | `readFile` validates the whole file once, before the first pass |
| Blood | every string and key | The scan for the closing quote also stops at bytes from `80`. Without one, the string is ASCII and needs no second look. Other strings go through `std.json_is_valid_utf8` |
| serde_json | every string and key | `SliceRead::parse_str` passes each decoded string to `str::from_utf8`. The driver reads bytes with `from_slice`, not `from_str` |
| simdjson | the whole document | `ondemand::parser::iterate` runs stage 1, which passes each 64-byte block to `utf8_checker` |

Bytes outside strings need no separate check in Blood and serde_json, because the JSON grammar allows only ASCII there.

The evidence is the pinned source of serde_json 1.0.157 (`src/read.rs`) and simdjson 5.4.1. For Blood it is the machine code that its build produced, since its library source was not part of the checkout.

### Everything else

All four check control bytes, escapes, number grammar and range, literals, separators, matching brackets and trailing data on every pass. Nesting limits differ. Vela and Blood accept 128 containers and serde_json 127. The simdjson driver walks the document recursively, and its On Demand walk did not stop at the library's default limit of 1,024.

## What repeating the UTF-8 check would cost Vela

The Apple Silicon validator needs 0.037 cycles per byte for these documents. gsoc-2018 and canada contain only ASCII, and citm_catalog has 348 other bytes in 1.7 MB. A loop that loads the same bytes and does nothing else needs 0.037 as well, so reading memory is the whole cost.

| Document | Passes | One check | All passes | Share of Vela's run | Measured in the reader |
| --- | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018 | 20 | 122,000 cycles | 2.4M | 3% | 1.1M to 2.8M |
| canada | 20 | 81,000 cycles | 1.6M | 3% | 3.1M |
| citm_catalog | 30 | 64,000 cycles | 1.9M | 5% | 1.7M to 3.4M |

"One check" is the lowest of repeated calls in one process on an M4 Pro. The last column adds `scan.utf8(data, 0, data.len)` before each pass of the parse-only reader and gives the median difference between neighbouring runs, in two sets of 15 turns. Single runs vary by more than this. The lowest runs of a set differed by up to 4.4M on gsoc-2018, 2.3M on canada and 3.0M on citm_catalog. For a comparison in which every reader checks the encoding on each pass, add the larger of these numbers to the Vela result.

Calling `scan.asText` on each pass costs 11M to 17M cycles instead. Most of that is the new copy of the document, which no other reader makes.

## Accepted and rejected documents

Each program read each document once. "Open" marks documents that RFC 8259 leaves to the reader: it allows limits on range and depth, and calls the result of unpaired surrogates unpredictable.

| Document | RFC 8259 | Vela | Blood | serde_json | simdjson |
| --- | --- | --- | --- | --- | --- |
| Stray continuation byte `80` in a string | invalid | reject | reject | reject | reject |
| Truncated character `E4 BA` | invalid | reject | reject | reject | reject |
| Truncated character after 100 ASCII bytes | invalid | reject | reject | reject | reject |
| Overlong `C0 AF` | invalid | reject | reject | reject | reject |
| Encoded surrogate `ED A0 80` | invalid | reject | reject | reject | reject |
| Above U+10FFFF, `F4 90 80 80` | invalid | reject | reject | reject | reject |
| Invalid UTF-8 in a key | invalid | reject | reject | reject | reject |
| Invalid UTF-8 between values | invalid | reject | reject | reject | reject |
| Invalid UTF-8 after the document | invalid | reject | reject | reject | reject |
| Raw NUL in a string | invalid | reject | reject | reject | reject |
| Raw control byte `1F` in a string | invalid | reject | reject | reject | reject |
| Raw newline in a string | invalid | reject | reject | reject | reject |
| Raw DEL `7F` in a string | valid | accept | accept | accept | accept |
| Lone surrogate `\ud800` | open | reject | accept | reject | reject |
| Lone surrogate `\udc00` | open | reject | accept | reject | reject |
| Broken pair `\ud800\u0041` | open | reject | accept | reject | reject |
| Surrogate pair `\ud83d\ude00` | valid | accept | accept | accept | accept |
| Escaped NUL `\u0000` | valid | reject | accept | accept | accept |
| Unknown escape `\x41` | invalid | reject | reject | reject | reject |
| Bad hexadecimal `\u12g4` | invalid | reject | reject | reject | reject |
| `1e999` | open | reject | reject | reject | reject |
| `1e-999` | valid | accept | accept | accept | accept |
| `01` | invalid | reject | reject | reject | reject |
| `+1` | invalid | reject | reject | reject | reject |
| `1.` | invalid | reject | reject | reject | reject |
| `NaN` | invalid | reject | reject | reject | reject |
| Trailing comma in an array | invalid | reject | reject | reject | reject |
| Trailing comma in an object | invalid | reject | reject | reject | reject |
| Missing comma | invalid | reject | reject | reject | reject |
| Missing colon | invalid | reject | reject | reject | reject |
| Literal with a suffix, `truex` | invalid | reject | reject | reject | reject |
| Form feed as whitespace | invalid | reject | reject | reject | reject |
| Mismatched brackets | invalid | reject | reject | reject | reject |
| Second document after the first | invalid | reject | reject | reject | reject |
| NUL after the document | invalid | reject | reject | reject | reject |
| Empty file | invalid | reject | reject | reject | reject |
| Byte order mark | open | reject | reject | reject | accept |
| 127 nested arrays | open | accept | accept | accept | accept |
| 128 nested arrays | open | accept | accept | reject | accept |
| 129 nested arrays | open | reject | reject | reject | accept |
| 2,000 nested arrays | open | reject | reject | reject | accept |
| 200,000 nested arrays | open | reject | reject | reject | crash |

The readers differ in four places:

- **Escaped NUL.** Vela rejects `\u0000`, which is valid JSON. Its strings cannot hold NUL. This is a restriction of Vela, and the other three are right to accept it.
- **Unpaired surrogates.** Blood accepts them and returns U+FFFD in their place. The others reject the document.
- **Byte order mark.** simdjson skips one. The others reject it.
- **Depth.** See above. At 200,000 levels the simdjson program crashes, most likely because its recursive walk overflows the stack.

The same run damages random UTF-8 strings and compares every verdict with Python's strict decoder. All four readers agreed with it on 300 strings, 130 of them invalid.

To repeat this, build the programs with `bench/homepage/streams/build.py OUT` and run:

```sh
python3.12 -B packages/vela-json/tests/acceptance.py OUT
python3.12 -B packages/vela-json/tests/stream_rules.py
python3.12 -B packages/vela-json/tests/stream_bytes_test.py
python3.12 -B packages/vela-json/tests/stream_rows_test.py
python3.12 -B packages/vela-json/tests/differential.py
```
