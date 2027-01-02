# Calling native adapters

For the bundled AppKit adapter on Apple Silicon, use `./vela build packages/vela-ui/desktop/admin.vel --package ui -o Admin`. This opts into a fixed set of signature-checked UI functions. See [Vela UI](https://xcrap.github.io/vela/docs/ui/platforms.html).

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

## Exporting a static C library

Use `vela library` to call Vela from a C or C++ program on **Linux x86-64** or **Apple Silicon macOS**. The C program supplies `main`. Save this Vela function in `math.vel`.

```vela
fn clamp(x: i64, low: i64, high: i64) -> i64 {
    if x < low { return low }
    if x > high { return high }
    return x
}
```

Choose the entry-file functions to expose. Repeat `--export NAME` for more than one function. The compiler checks their declarations and writes `libmath.a` and `libmath.h`. Linux also gets a matching `libmath.ld` linker script. Use new output paths for each build. Vela refuses to overwrite an existing artifact.

```sh
./vela library math.vel --export clamp -o libmath.a
```

The generated header uses `int64_t` for `i64` and `uint64_t` for `u64`. Each C name starts with `vela_`. Save this caller as `main.c` in the same directory.

```c
#include "libmath.h"
#include <assert.h>

int main(void) {
    assert(vela_clamp(-5, 0, 100) == 0);
    assert(vela_clamp(42, 0, 100) == 42);
    return 0;
}
```

On **Linux x86-64**, the native bridge requires Python 3 and GNU binutils. Give the linker the generated layout script to place the runtime sections.

```sh
cc main.c libmath.a -Wl,-T,libmath.ld -o demo
./demo
```

On **Apple Silicon**, use the Xcode Command Line Tools.

```sh
cc main.c libmath.a -o demo
./demo
```

The generated C signature has up to six argument slots. Each `u64` or `i64` takes one slot. A shared `u8[]` or `u64[]` takes two, a pointer and an element count. If the function takes an array or returns `Result<u64>`, reserve the final slot for an output pointer. The caller receives a status code. Only success writes the output. Functions with only integer inputs and an integer return keep their direct C signature.

Use a single Vela library per process. Calls from different threads are serialized. Recursive entry is unsupported. Return a failure for recoverable conditions. Runtime traps still stop the process. Linux ARM64 has no library adapter yet. See [C and Swift examples](library.md).

On Apple Silicon, `vela app` packages a Vela executable, bundle metadata and resources in a local `.app`. It uses ad hoc signing. Distribution signing, notarization and the app’s user interface remain separate steps. See [macOS app packaging](macos-app.md).

## SQLite

On Apple Silicon, `import sqlite` links the system SQLite library with the Xcode Command Line Tools. The standalone compiler selects the adapter automatically for `vela run` and `vela build`, including builds with `--package ui`, `--native` or both.

Save this as `items.vel`. The bound value contains an apostrophe. It stays separate from the SQL text.

```vela
import sqlite

fn main() {
    sql = "CREATE TABLE items(label TEXT); INSERT INTO items VALUES (?); SELECT label FROM items"
    print(sqlite.batch(":memory:", sql, "O'Brien")?)
}
```

Run `vela run items.vel`. The result is `[{"label":"O'Brien"}]`. All three statements use the same in-memory database for the duration of this call.

- `sqlite.exec` runs one statement without returned rows. It can create a database file.
- `sqlite.query` opens an existing database read-only and returns a JSON array. `sqlite.scan` does the same with a small page cache for sequential reads. Both collect the complete result in memory.
- `sqlite.batch` runs several statements on one connection. Only the final statement can return rows and it must be read-only. Add `BEGIN` and `COMMIT` for atomic writes. Earlier committed changes survive a later error.

Each call accepts a path, SQL text and up to four text bindings. Handle its `Result` or propagate the error with `?`. Use unique column aliases and JSON-compatible values. Each call closes its own connection. Use a file path for data that must survive between calls.

On [Linux x86-64](linux.md), install the system SQLite runtime and the native bridge prerequisites. SQLite on Linux ARM64 still needs the legacy compiler.

## Explicit linking

The [example manifest](../examples/native/vela.link) contains `input decode.c`. Each directive occupies one line. Relative paths resolve beside the manifest. Blank lines and lines beginning with `#` are ignored.

| Directive | Accepted input |
| --- | --- |
| `input decode.c` | C source, object file or static archive. Apple Silicon also accepts Objective-C (`.m`) and `.dylib` |
| `include headers` | Directory of native headers |
| `library sqlite3` | Library name for the linker |
| `framework Foundation` | Apple framework name (Apple Silicon only) |
| `macos-min 12.0` | Minimum macOS version, 11.0 or later (Apple Silicon only) |

On Apple Silicon use the Xcode Command Line Tools and either a source checkout or the `--with-native` archive. The default compiler can link a trusted adapter with the AppKit package. The two options work in either order. For example, an app that calls Objective-C code in `greeting.m` can use this `app.link` file.

```text
input greeting.m
framework Foundation
macos-min 12.0
```

```sh
./vela build app.vel --package ui --native app.link -o MyApp
./vela run app.vel --native app.link --package ui
```

Clang compiles Objective-C sources with ARC. The deployment target defaults to `MACOSX_DEPLOYMENT_TARGET` or 11.0. Choose a target supported by the linked frameworks and any prebuilt inputs. With `--package ui`, external names beginning with `ui` are reserved for the package's checked signatures. The application must dispatch any AppKit work to the main thread through the UI package.

On Linux x86-64, a self-contained object or archive can link as a static PIE. If it needs libraries, thread-local storage, dynamic relocations or constructors the bridge uses the glibc startup ABI instead. SQLite links to the installed `libsqlite3.so.0`. Only projects that call SQLite need this library. Object and archive links require no compiler-supplied C sources, headers or Rust host.

Review the manifest and its inputs before use. Native code runs with the program’s permissions. The compiler checks the Vela declarations and loans. The adapter author is responsible for matching the C signatures, respecting bounds and handling lifetimes correctly. Neither `check` nor `map` loads native libraries.

The driver supplies the matching [vela.h](../packages/vela/src/vela.h). On Linux x86-64 the standalone compiler checks declarations and emits the native call sites. The Vela manifest reader checks the directives. Python resolves their paths. GNU `as` and `ld` assemble the [native adapter](../tools/linux/adapters.s) and link objects and archives directly. A manifest containing a `.c` file explicitly selects `cc`. The [bridge](../tools/linux/bridge.py) translates calls between Vela and the system ABI. It copies owned results into Vela storage before releasing C ownership. Keep external signatures on one line and use at most twelve arguments on Linux x86-64 or 32 on Apple Silicon. Each process has one Vela runtime. C cannot call back into it concurrently or recursively. [Linux ARM64](linux.md) native links still require `VELA_DRIVER=legacy`. On Apple Silicon macOS, manual linking is also available.

```sh
VELA_DRIVER=legacy ./vela asm examples/native/main.vel -o .build/adapter.s
clang -Ipackages/vela/src .build/adapter.s examples/native/decode.c -o .build/adapter
.build/adapter
```

## ARM64 calling convention

For manual linking with the legacy compiler, a Vela file defining `main` exports other top-level functions under `vx_user.`. A function named `pipe` therefore leaves the native `pipe()` available to adapters. A native caller previously calling the Vela helper by its bare name must use the Mach-O symbol `_vx_user.pipe` or link a library unit without `main`. The app entry point remains `_main`. Module-qualified functions and explicit adapters keep their names.

The declaration `extern fn decode` requires the C symbol `vx_ext_decode`, including when imported through a module. Use C linkage for C++. Each external symbol must be unique. The first eight argument words use registers `x0` through `x7`. Remaining words occupy consecutive eight-byte slots beginning at the caller’s 16-byte-aligned stack pointer.

- `u64` and `i64` use one word each. Use `floatBits` and `fromBits` to exchange the exact bits of a floating-point number as an unsigned word.
- A `string` argument is a borrowed pointer to immutable NUL-terminated UTF-8. Read its byte length with `vx_len`.
- A `u8[]` or `u64[]` argument supplies two C parameters, a pointer followed by the element count. A zero count permits no access. Only a `mut` loan permits writes. Never free or retain a borrowed pointer.
- An enum cannot appear in an external declaration. Pass `u64(loan)` as a word. Compare a returned number with `Loan.len` before converting it with `Loan(n)`.

## Watching a native driver socket

A hosted database or messaging driver can keep ownership of a nonblocking socket and let the [reactor](async.md) wait for readiness. On Linux x86-64, both Vela compiler profiles support this through `--native`. The bridge duplicates the descriptor and checks its flags and socket type with Linux system calls. A prebuilt object or archive needs no C or Rust compiler. The adapter receives an exclusive, temporary `vx_socket *` for `mut slot: Socket`. Never save the pointer or return it. Vela rejects a shared or returned socket in an external declaration.

```vela
extern fn dbWatch(mut slot: Socket, id: u64) -> Result<u64>
```

The header defines `VX_NET_WATCH_FD` as 1. Inside `vx_ext_dbWatch`, look up the connection by ID and return `vx_net_watch_fd(slot, fd)`. This function returns a `vx_count` with value zero on success. It requires an empty, uncancelled slot and a nonblocking socket. Keep the original descriptor open and stable until registration returns. On error the slot and the original descriptor stay unchanged.

```vela
slot = net.socket()
dbWatch(mut slot, id)?
net.schedule(mut q, mut slot, id, writing, deadline, 0, onReady)?
```

The slot owns a close-on-exec duplicate. Use the ordinary named reactor callback and advance the native driver on `net.readable()` or `net.writable()`. Return its next interest or `net.done()`. Only the adapter may exchange bytes. Vela rejects `net.port`, stream reads and writes through the duplicate. When a driver replaces its underlying socket, close the old watch and attach the new descriptor.

Expiry, `net.abort(mut q, id)` and scope cleanup close only the duplicate. The adapter must cancel the underlying query and release its connection separately. A worker fork can also inherit the original socket. Open connections after starting workers or close inherited connections in the child using the driver’s own fork policy. The [integration test](../packages/vela/tests/adapter_watch.py) exercises write-to-read transitions, timeouts, exclusive access and repeated cancellation.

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
