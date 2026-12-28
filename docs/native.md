# Calling native adapters

Use an external declaration when Vela needs a trusted C implementation. The [decoder](../examples/native/main.vel) passes a byte buffer to a [C function](../examples/native/decode.c) that validates UTF-8 and returns an owned string.

```vela
extern fn decode(data: u8[]) -> Result

fn main() {
    label = ['P', 'i', 'c', 'o']
    print(decode(label)?)
}
```

Run these commands from the repository root. The program prints `Pico`.

```sh
./vela check examples/native/main.vel --json
./vela run examples/native/main.vel --native examples/native/vela.link
./vela build examples/native/main.vel --native examples/native/vela.link -o .build/decoder
```

## Explicit linking

The [example manifest](../examples/native/vela.link) contains `input decode.c`. Each directive occupies one line. Relative paths resolve beside the manifest. Blank lines and lines beginning with `#` are ignored.

| Directive | Accepted input |
| --- | --- |
| `input decode.c` | C source, object file, static archive or macOS dynamic library |
| `include headers` | Directory of native headers |
| `library sqlite3` | Library name for the linker |

Review the manifest and its inputs before use. Native code runs with the program’s permissions. The compiler checks the Vela declarations and loans. The adapter author is responsible for matching the C signatures, respecting bounds and handling lifetimes correctly. Neither `check` nor `map` loads native libraries.

The driver supplies the matching [vela.h](../packages/vela/src/vela.h). Use `--native` for `run` and `build`. See [Linux ARM64](linux.md) for cross-compilation and target dependencies. On Apple Silicon macOS, manual linking is also available.

```sh
./vela asm examples/native/main.vel -o .build/adapter.s
clang -Ipackages/vela/src .build/adapter.s examples/native/decode.c -o .build/adapter
.build/adapter
```

## ARM64 calling convention

The declaration `extern fn decode` requires the C symbol `vx_ext_decode`, including when imported through a module. Use C linkage for C++. Each external symbol must be unique. The first eight argument words use registers `x0` through `x7`. Remaining words occupy consecutive eight-byte slots beginning at the caller’s 16-byte-aligned stack pointer. The compiler accepts up to 2,048 words subject to the frame size limit.

- `u64` and `i64` use one word each. Use `floatBits` and `fromBits` to exchange the exact bits of a floating-point number as an unsigned word.
- A `string` argument is a borrowed pointer to immutable NUL-terminated UTF-8. Read its byte length with `vx_len`.
- A `u8[]` or `u64[]` argument supplies two C parameters, a pointer followed by the element count. A zero count permits no access. Only a `mut` loan permits writes. Never free or retain a borrowed pointer.
- An enum cannot appear in an external declaration. Pass `u64(loan)` as a word. Compare a returned number with `Loan.len` before converting it with `Loan(n)`.

## Return values

| Vela type | Adapter contract |
| --- | --- |
| `u64`, `i64` or no return | Use the matching integer type or `void`. |
| `string` | Transfer an independently owned Vela string with its length and reference-count header. |
| `Result` | Return a `vx_result` with two valid Vela strings. Use `vx_ok(bytes, n)` for validated text or `vx_error(message)` for an error. |
| `Result<u64>` | Return a `vx_count` containing a word and an independently owned error string. |
| `u8[]` | Transfer a [fresh allocation](#owned-bytes-in-05) in a `vx_buffer`. |

For `extern fn read(mut data: u8[]) -> Result<u64>`, check capacity before writing. Return `(vx_count){count, vx_ok("", 0).error}` on success or `(vx_count){0, vx_error("short buffer").error}` on failure. The reported count must fit the supplied buffer. The caller can propagate failures with `?`. See the [link tests](../packages/vela/tests/linked.py).

## Owned bytes in 0.5

A `vx_buffer` contains a writable, fully initialized allocation compatible with C `free` and its byte count. Allocate at least one byte for an empty buffer. A null pointer or a length above `PTRDIFF_MAX` stops execution. Returning a loan, static data, an interior pointer or a Vela string violates this contract.

Vela takes ownership immediately. Bind the buffer to a fresh local or return the call directly. The scope frees the allocation automatically. Use `return move name` to transfer an existing heap allocation. To keep immutable bytes inside records or checked results, use a [Blob](bytes.md#owned-binary-fields).
