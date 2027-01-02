# Vela

**Vela 0.9.0-dev** is a systems programming language that runs natively on Apple Silicon and [GNU/Linux ARM64 and x86-64](docs/linux.md). It infers local types and checks ownership, bounds and fallible calls. The [self-hosted compiler](packages/vela/bootstrap/core/compiler.vel) is [written in Vela](tools/source_stats/guide.md#vela-source-lines).

Both Linux targets are experimental. Continuous integration builds and tests Vela on each architecture. See the [Linux guide](docs/linux.md) for limits on linking SQLite and other native libraries.

<a id="run-a-project"></a>

## Install Vela and run your first program

- **macOS on Apple Silicon** — Install the Xcode Command Line Tools with `xcode-select --install` if needed.
- **Linux on ARM64 or x86-64** — Use a POSIX shell, GNU coreutils, `grep` and `flock`.

[Inspect the installer](https://xcrap.github.io/vela/install.sh) or run it in a terminal. It detects your platform and verifies the compiler archive with SHA-256. You’ll need `curl`, `sh`, `tar` with gzip and either `sha256sum` or `shasum`.

```sh
curl -fsSL https://xcrap.github.io/vela/install.sh | sh
```

The installer puts the launcher in `~/.local/bin/vela` and Vela’s files under `~/.local/share/vela/`. If your shell can’t find `vela`, run this once in the current terminal.

```sh
export PATH="$HOME/.local/bin:$PATH"
```

To keep that setting, add the same line to `~/.zshrc` for Zsh or `~/.bashrc` for interactive Bash on Linux. The installer leaves your shell files unchanged.

Save this as `hello.vel` in any writable folder, even outside a Vela checkout.

```vela
fn main() {
    print("Hello, Vela!")
}
```

```sh
vela run hello.vel
```

The first run builds the compiler, then prints `Hello, Vela!`. To build a native executable and run it directly, use these commands.

```sh
vela build hello.vel -o hello
./hello
```

### Manual download or full checkout

For a standalone compiler, download the [compiler archive](https://xcrap.github.io/vela/download/vela.tar.gz) and [SHA-256 checksum](https://xcrap.github.io/vela/download/vela.tar.gz.sha256). [Verify and extract the archive](https://xcrap.github.io/vela/docs/#source) in a writable directory.

For all packages, examples and development tools, clone the [full project](https://github.com/xcrap/vela) with its submodules. The remaining `./vela` commands in this guide run from that checkout.

```sh
git clone --recurse-submodules https://github.com/xcrap/vela.git
cd vela
./vela run examples/hello.vel
```

[Language guide](#language-guide) · [Examples](examples/) · [Packages](packages/) · [Benchmarks](bench/README.md#native-linux-x86-64) · [Roadmap](docs/roadmap.md) · [Bootstrap](docs/bootstrap.md) · [Count Vela source](tools/source_stats/guide.md)

## Try a project with modules

```sh
./vela run examples/islands/main.vel
```

[main.vel](examples/islands/main.vel) imports [places.vel](examples/islands/places.vel) from the same directory.

```vela
import places

fn main() {
    island = places.Island("Pico", 2351)
    label = places.describe(island)
    print(label)
    print("Distinct bytes: " + text(places.distinctBytes(label)))
}
```

The example prints two lines.

```text
Pico rises to 2351 m
Distinct bytes: 14
```

Use `./vela --help` for the full command list. The optional [VS Code extension](editors/vscode/README.md) adds highlighting, indentation and snippets.

## Explore Vela

Try [compile-time dependency injection](#compile-time-dependency-injection), [typed background jobs](docs/typed-jobs.md) or the [experimental WebAssembly library target](docs/wasm.md).

After a function body changes, the standalone compiler can [reuse checks for unchanged callers](docs/incremental.md). Use `./vela test --changed tests` to rerun affected source-only tests. Use `--all` when tests depend on external inputs. The [JSON generator](docs/derive.md) creates typed readers and writers from a record declaration. The [text builder](docs/builder.md) appends text and numbers to reusable byte storage.

| Feature | Example |
| --- | --- |
| [Typed results](docs/typed-results.md) | Propagate a failed lookup with `?` and return a checked record from [a catalog](examples/results/main.vel). |
| [Constants and enums](#constants-enums-and-match) | Decode a saved status code and handle every case with `match` in [a ferry timetable](examples/enums.vel). |
| [Owned bytes](docs/bytes.md) | Move a mutable buffer with `return move data` or store immutable bytes in a record using `Blob`. |
| [Collections](docs/vectors.md) | Grow [vectors](examples/vectors.vel), exchange [rows](examples/rows.vel) and intern [map keys](examples/maps.vel). |
| [Compile-time dependency injection](#compile-time-dependency-injection) | Switch between a [live clock](examples/providers/main.vel) and a [fixed test clock](examples/providers/check.vel) without changing the retry logic. |
| [Callbacks](docs/callbacks.md) | Pass a checked [named handler](examples/handlers.vel) or a scoped closure that borrows local state. |
| [Network I/O](docs/network.md) | Use nonblocking TCP and UDP sockets, partial reads, deadlines and [worker processes](examples/net/workers.vel). |
| [Model checking](docs/modelcheck.md) | Find and replay the shortest path to a [double booking](examples/double_booking.vel). |
| [Property testing](examples/properties/README.md) | Generate action sequences, shrink a failing sequence and replay it. |
| [Large files](docs/streams.md) | Edit a file line by line in constant memory, [map it](docs/map.md) or [walk a source tree](docs/walk.md). |
| [Searching](docs/search.md) | Find bytes and text, or match [regular expressions](docs/regex.md) in linear time. |
| [Compression](docs/deflate.md) | Write gzip, zlib and DEFLATE at levels 0 to 9 and [decompress](docs/inflate.md) them with a size limit. |
| [Parallel batches](docs/batch.md) | Run one function over many files in bounded worker processes, as in the [search](examples/batch/search.vel) and [checksum](examples/batch/checksums.vel) examples. |
| [Task groups](docs/taskgroup.md) | [Collect results or race tasks](examples/async/race.vel) with a shared deadline and cleanup for cancelled work. |
| [Asynchronous work](docs/async.md) | Dispatch a SQLite query to a [cancellable job](docs/jobs.md) and [resume the HTTP response](examples/async/providers.vel). |
| [Freestanding Linux](docs/freestanding.md) | Build a static ARM64 executable with [typed kernel calls](examples/freestanding/main.vel) and no libc dependency. |
| [Missed optimizations](docs/explain.md) | Compare the optimized code for a counted loop and a suggested rewrite with `vela explain`. |
| [Loops on Apple GPUs](#run-loops-on-an-apple-gpu) | Draw and filter [a picture](examples/gpu/image/main.vel) with the experimental `--with-gpu` flag and unchanged source. |
| [Native adapters](docs/native.md) | Link trusted C code or [export Vela functions to C and Swift](docs/library.md). |
| [macOS apps](docs/macos-app.md) | Package a Vela program and resources in a signed local `.app`. |

```sh
./vela run examples/results/main.vel
./vela run examples/buffers/main.vel
./vela run examples/varint.vel
./vela run examples/double_booking.vel
./vela run examples/async/race.vel
./vela run examples/async/main.vel
./vela run examples/async/providers.vel
./vela run examples/async/pool.vel
./vela run examples/native/main.vel --native examples/native/vela.link
```

## Packages and apps

The [compiler](packages/vela/), [HTTP](https://github.com/xcrap/vela-http), [Web](https://github.com/xcrap/vela-web), [JSON](packages/vela-json/), [SQLite](https://github.com/xcrap/vela-sqlite) and [UI](https://github.com/xcrap/vela-ui) packages share a workspace. Each has its own source and tests. The [applications](apps/README.md) include [Vela Tokens](https://github.com/xcrap/vela-tokens/blob/main/README.md), a local usage and cost dashboard, and a [benchmark viewer](https://github.com/xcrap/vela-dashboard).

[Vela UI](https://github.com/xcrap/vela-ui#run-the-examples) runs the same Vela application in a native Mac window, a local browser session or a Qt window. In a full checkout, use Python 3 to preview [Vela Admin](https://github.com/xcrap/vela-ui/blob/main/desktop/admin.vel). Edit a story, filter the table or undo a bulk archive. For AppKit, replace `web` with `run` on Apple Silicon macOS with Xcode Command Line Tools and Rust. The launcher selects the legacy compiler for native linking.

```sh
packages/vela-ui/ui web packages/vela-ui/desktop/admin.vel
```

The [Web CLI](https://xcrap.github.io/vela/docs/web/#install-and-run) uses Python 3.9 or later. On Apple Silicon, install the [native adapter toolchain](docs/bootstrap.md#legacy-compiler) to try a Web project with routes, templates, SQLite and a supervised native HTTP server.

```sh
./vela web --framework new .build/notes
./vela web test .build/notes
```

Web selects the legacy compiler for its native adapters. An explicit `VELA_DRIVER` setting takes precedence. For the smaller notebook on either platform, use `./vela web --portable new .build/notebook`. For the concurrent notebook, use `./vela web new .build/concurrent --concurrent` and `./vela web test .build/concurrent --workers 4`. The full Web starter runs on Apple Silicon and [Linux ARM64 with GNUstep](https://github.com/xcrap/vela-web/blob/main/LINUX.md). The [server benchmark](https://github.com/xcrap/vela-web/tree/main/bench) compares one and four workers using the same HTTP transport.

## Language guide

### Strings and structs

```vela
struct User {
    name: string
    score: u64
    active: bool
}

fn summary(user: User) -> string {
    return user.name + " scored " + text(user.score)
}

fn main() {
    player = User("Ana", 9, true)
    player.score = player.score + 1
    message = summary(player)
    print(message)
    print(contains(message, "10"))
}
```

A `string` can be a local, parameter, field or return value. Use `+` to concatenate, `text(n)` to format a `u64`, `==` and `!=` for content equality, and `contains(s, part)` for a substring test. Ordering operators compare UTF-8 bytes lexicographically. A string's `.len`, indexing and iteration operate on UTF-8 **bytes**. String literals support escaped quotes, backslashes, tabs, line feeds and carriage returns. Embedded NUL is unsupported.

Construct a struct in field order. Assigning a struct copies its value, so changing a local field leaves the original intact. A record parameter is read-only unless both its declaration and its call use `mut`. The standalone compiler accepts up to 32 words after counting the fields of any nested record. The inner record can contain numbers, booleans and enums. Use `box.point.x` to read or update a nested field.

An outer field can own an array, `vector`, `stringVector` or `byteVector`. The constructor and field assignment save a private copy. Use `push(mut row.items, x)` to append in place or `items = row.items` for an independent copy. Use `rows = vector(User)` for a typed list of records. Read `rows[0].name` or iterate with `for user in rows`. See [the draft example](examples/drafts.vel). See [record ownership](docs/nested-records.md).

Use `u32s(n)` and `f32s(n)` for zero-filled arrays of four-byte elements. Convert explicitly with `u32(x)` or `f32(x)`. In a call such as `total(view(data, 1, 2))`, the callee borrows two elements starting at index one. A numeric view keeps the element type and must go to a read-only parameter. See [32-bit numbers and buffers](docs/packed.md).

### Constants, enums and match

```vela
const pageBytes = 4 * 1024

enum Loan { None, Shared, Mutable }

fn conflicts(prior: Loan, wantsMut: bool) -> bool {
    match prior {
        None { return false }
        Shared { return wantsMut }
        Mutable { return true }
    }
}

fn main() {
    page = bytes(pageBytes)
    print(page.len)
    print(conflicts(Loan.Shared, true))
}
```

- `const` names a number, boolean, string or enum case known at compile time. Its value can combine literals and earlier constants with numeric operators, comparisons and conversions such as `u64(x)`. It compiles to the same code as the literal. After `import limits`, use `limits.maxDepth`. The standalone compiler accepts `limits.letters[0]` and `for b in limits.letters` directly.
- A constant table like `const sizes = [4, 8, 1024]` stores unsigned words. A table like `const scale = [0.5, -2.0]` stores doubles. Use one type of literal per table. Direct reads and shared arguments borrow the table. Binding it to a local makes a private array.
- An `enum` has 1 to 256 cases, numbered from zero in order. Cases carry no data. Write `Loan.Shared`, or `ownership.Loan.Shared` for an imported enum. Use `==` and `!=` to compare values of the same enum. `print` and `text` do not accept one. Use `u64(loan)` for its number.
- `Loan(n)` converts a number to an enum. An unknown number stops the program with status 70, and an unknown literal is a compile error. Test `n < Loan.len` before converting outside input.
- `match` is a statement that takes an enum and needs one arm for every case. Cases can share an arm, as in `Shared, Mutable { return true }`. A missing case is a compile error. A final `else` arm handles every remaining case. With it, a case added to the enum later is accepted without an error. Prefer listing the cases and use `else` only when any new case would belong there.

Run [the ferry timetable](examples/enums.vel) with `./vela run examples/enums.vel`.

### Compile-time dependency injection

In Vela 0.9, a module can declare the functions it needs from a provider. [clock.vel](examples/providers/clock.vel) declares `service fn now() -> u64` on one line without a body. [retry.vel](examples/providers/retry.vel) imports `clock` and calls `clock.now()`. The entry file chooses which clock the whole program uses.

```vela
import clock
import fixed
import retry

provide clock = fixed

fn main() {
    print(retry.deadline(250))
}
```

[fixed.vel](examples/providers/fixed.vel) returns 1,000 milliseconds. The deadline is always 1,250. The live version imports `live` instead of `fixed` and declares `provide clock = live` to read the system's monotonic clock.

```sh
./vela run examples/providers/main.vel
./vela run examples/providers/check.vel
./vela map examples/providers/check.vel --json
```

The map shows how `retry.deadline` reaches `fixed.now` through `clock.now`. The compiler resolves that call directly to `fixed.now` with no runtime lookup or generated wrapper.

The [save test](examples/providers/README.md) pairs a fixed clock with a simulated write failure. Use `./vela map` to trace each service call to the provider selected by the test.

Only the entry file can bind providers. Import both user modules before the binding. For several services, write `provide { clock = fixed, output = console }`. Each service module needs exactly one provider. Its ordinary functions must match every declared service function by name, argument types, `mut` markers and return type, even for unused functions. Parameter names can differ. You can check a library on its own before choosing a provider.

### Heap allocation and ownership

```vela
fn fill(mut data: u8[]) {
    for mut item in data {
        item = 42
    }
}

fn main() {
    size = 100_000
    buffer = heap(size)
    fill(mut buffer)
    result = move buffer
    print(result[99_999])
}
```

- `heap(n)` reserves a zero-filled byte buffer of runtime length. Vela frees it on scope exit or an early return. A zero-length buffer is valid. An invalid runtime size, allocation failure, invalid index or out-of-range byte write stops the program with status 70. For direct index failures, `./vela run` and `VELA_RUNTIME_LOCATIONS=1 ./vela build` [name the source line](tools/README.md#failed-runtime-checks).
- `bytes(256)` and `[5, 6, 7]` create stack-owned byte buffers. Stack buffer length must be known at compile time. The total limit is 16,384 bytes per function. Reads yield `u64` and writes must fit 0–255.
- [Binary operations](docs/bytes.md#byte-operations) include checked copies between buffers, little-endian word loads and unsigned variable-length integers.
- A buffer parameter borrows by default. Write `mut` in the signature and at the call site for exclusive mutation. A call cannot simultaneously borrow one buffer as both mutable and shared. `for mut pixel in pixels` grants exclusive access through the current byte.
- `result = move buffer` transfers ownership without copying data. The old name becomes invalid. A move requires a fresh destination in the declaring block. Use `return move buffer` to return a heap allocation as `u8[]` or `u64[]`. Stack storage and borrowed parameters stay local. See [ownership.vel](examples/ownership.vel) for an intentional diagnostic.
- String literals have static storage. Dynamic strings use automatic reference counting. The compiler can reuse stack storage when it proves a formatted string stays local. These checks cover the language features above. This prototype has no formal memory-safety proof or general lifetime system.

Pass `view(data, start, count)` to a shared `u8[]`, `u32[]`, `f32[]`, `u64[]` or `f64[]` parameter. Both offsets and lengths count elements. A view keeps its source alive without copying the data. An empty view at the end is valid. An invalid range stops execution before the call. A `Blob` also works as the source for a byte view. Use `snapshot` to keep an owned copy of a byte range. See [byte views](docs/byte-views.md).

### Arrays and dictionaries

Use `floats(n)` to allocate a zero-filled `f64[]`. Pass `mut` for writes, and use `return move data` to transfer the buffer. Values keep their exact bits, including signed zero. See [floating-point buffers](docs/float-buffers.md).

```vela
fn main() {
    bins = array(256)
    counts = dict()
    word = "vela"
    for byte in word {
        bins[byte] = bins[byte] + 1
    }
    counts[word] = bins['v']
    print(counts[word])
}
```

`array(n)` allocates a zeroed `u64[]` of runtime length. An array holds up to 8,388,607 words (2²³ − 1). A larger count stops the program with a message such as `array length 8388608, limit 8388607`. Use several arrays for more, or `heap(n)` for bytes. `dict()` maps strings to unsigned words. `wordMap()` maps unsigned words to unsigned words. Either map accepts an optional initial capacity, starts empty and grows as needed. A missing key reads as zero. Use `hasKey(counts, word)` to distinguish missing from present. Arrays and maps support `.len`, moves and checked borrows. For example, a function taking `mut counts: dict` requires `mut counts` at the call site.

For a string dictionary, `internKey(mut labels, text)` returns a zero-based insertion index. New keys get value zero and existing values stay unchanged. `keyAt(labels, i)` and `valueAt(labels, i)` read the key and value in insertion order. Invalid indices stop the program with status 70. Numeric maps have no iteration order. Try [maps.vel](examples/maps.vel) with `./vela run examples/maps.vel`.

### Files, errors and standard modules

Use [file updates](docs/streams.md#updating-files-and-removing-entries) to write at an offset, create private files, inspect or rename entries and remove a single name inside an open folder. Use [system](docs/system.md) for environment variables, standard error, exit status and launching a child with explicit arguments.

On Apple Silicon, combine `--native app.link` with `--package ui` for [C and Objective-C adapters](docs/native.md#explicit-linking). The default compiler links SQLite automatically when used.

```vela
import json

fn name(path: string) -> Result {
    doc = readFile(path)?
    return json.getString(doc, "name")
}

fn main() {
    print(name(arg(1))?)
}
```

- `arg(1)` is the first argument after `--`. An absent argument gives an empty string. `home()` reads `HOME`. `files(directory)?` lists regular files recursively in sorted traversal order, separated by newlines. `files(root, relative)?` also rejects links and dot components in the supplied relative path. The walk skips symlinks and filenames it cannot represent.
- `readFile(path)?` and `writeFile(path, text)?` handle NUL-free UTF-8. Writing replaces existing contents. `slice(text, start, stop)?` checks byte offsets and UTF-8 boundaries and excludes `stop`.
- [Binary files](docs/bytes.md#binary-files) use `readBlob(path)?` and `writeBlob(path, data)?`. They preserve every byte, including NUL. Try the [binary copy example](examples/blob_copy.vel).
- `success(value)` and `failure(message)` construct a [typed result](docs/typed-results.md). Plain `Result` means `Result<string>`. Store it, then use `.ok`, `.value` and `.error`, or propagate with `?`. An error returns early from a `Result` function. In `main` it prints to standard error and exits with status 1. The checker rejects a standalone call that discards a result.
- `import json` loads the [Vela parser](packages/vela-json/src/json.vel). `json.parse` validates a complete document. `get` reads a field, `getString` requires a string, `raw` preserves JSON encoding, `at` selects an array element and `quote` encodes a string. Single lookups validate the document on each call. Use `json.index(doc, mut fields)?` with a dictionary to validate once and store the byte offsets of its direct members. Use `json.stringAt(doc, fields["name"])?` on the same input. The nesting limit is 128. Unicode surrogate pairs work. Escaped NUL is unsupported.
- On Apple Silicon, the standalone compiler automatically links [system SQLite](docs/native.md#sqlite) for `import sqlite`. On Linux, see [platform requirements](docs/linux.md). The module provides `sqlite.exec(path, sql, ...)` for a single statement without returned rows. `sqlite.query(path, sql, ...)` returns rows as a JSON array from a read-only connection. Use [`sqlite.scan`](https://github.com/xcrap/vela-sqlite/blob/main/README.md#one-pass-reads) for a one-pass aggregate with a small page cache. Use `sqlite.batch` to execute several statements on one connection. Each call accepts up to four bound text values. Batches follow normal SQLite autocommit rules unless you include an explicit transaction. Use unique column names and JSON-compatible values. See [the expense model](https://github.com/xcrap/vela-expenses).
- [`import net`](docs/network.md) provides scoped sockets, readiness waits and process workers. The [pool example](examples/async/pool.vel) opts into [worker reuse](docs/jobs.md). The [binary TCP app](https://github.com/xcrap/vela-netbench/blob/main/README.md) reads through EOF and sums every byte.
- [`import http`](https://github.com/xcrap/vela-http/blob/main/README.md) provides GET, POST and a preview server on both targets. Both targets support structured requests, streaming, WebSockets and an optional [concurrent transport](https://github.com/xcrap/vela-http/blob/main/CONCURRENT.md) for TLS, HTTP/2 and HTTP/3. [`import ui`](https://github.com/xcrap/vela-dashboard/blob/main/README.md) provides escaped text and HTML components. Built-in modules take precedence over sibling files. The index identifies their sources with `@std/`.

### Modules, control flow and numbers

- Put `import places` on its own line before declarations. Vela looks for `places.vel` beside the entry file, then `packages/places/places.vel` below the same directory. Use `places.Island` for a type or constructor and `places.describe(...)` for a function. Imported modules must explicitly import their own dependencies. Cycles, duplicate imports and paths outside these locations are rejected.
- Use `fn main()` as the entry point. `check`, `map` and `asm` also accept libraries. The first eight argument words use registers and additional words use the stack. A signature can use up to 2,048 words subject to the frame spill limit. A buffer uses two words, a struct uses one per field, and a string or enum uses one.
- Use braces, one statement per line and `//` comments. First assignment declares a local with an inferred, fixed type. Names are case-sensitive. `if`, `else if` and `while` require a boolean. `&&` and `||` short-circuit. `for i in start..stop` evaluates its bounds once and excludes the upper bound. Use `break` to leave the innermost loop and `continue` to start its next step. Both release temporaries in the scopes they leave. See [loop control](docs/loop-control.md).
- `u64` wraps modulo 2⁶⁴. Use decimal or hexadecimal literals with optional underscores. Shifts use the low six bits of the count. Division and remainder by zero are errors. See [Fibonacci](examples/fibonacci.vel), [pixel inversion](examples/pixels.vel) and the [prime sieve](examples/sieve.vel).
- `i64` uses wrapping two’s-complement arithmetic. Signed division truncates toward zero. `i64` right shifts extend the sign. Decimal fractions and exponent literals use `f64`. Division by either sign of zero fails. Use `i64(x)`, `u64(x)` or `f64(x)` to convert explicitly. Use `floatBits(x)` and `fromBits(n)` to preserve IEEE-754 bits. Conversions between signed and unsigned 64-bit integers preserve bits. Float-to-integer conversion truncates and saturates, mapping NaN to zero.
- Single quotes denote a byte value of type `u64`. Write `'A'`, `'\n'` or `'\xFF'`. See [byte iteration](examples/bytes.vel).

## Run loops on an Apple GPU

With the experimental `--with-gpu` flag, Vela can run loops whose iterations do not depend on each other on the GPU of a Mac. The source and the results stay the same. Without the flag, a program contains no GPU code.

```sh
VELA_GPU_TRACE=1 ./vela run examples/gpu/image/main.vel --with-gpu
```

The trace shows which loops ran on the GPU and why others stayed on the CPU. You need Apple Silicon, macOS 15 or later and the Xcode Command Line Tools.

On an M4 Pro, whole programs with the flag were mostly faster than the same programs built without it, and mostly slower than Rust on all 14 cores. Against ordinary Vela they had 51 wins, 1 loss and 1 undecided as whole processes, and against Rust on all cores 13 wins, 37 losses and 3 undecided. In the clearest case, a Mandelbrot picture with 4,095 by 4,095 pixels took 64 ms as a whole process with the GPU at 338 to 826 MHz. Rust took 374 ms on all cores and ordinary Vela 7.4 seconds. Matrix programs and particle programs never beat Rust on all cores as a whole process. Read [the GPU guide](docs/gpu.md) for the rules and limits, and [the full results](bench/results/v0.9-mac-gpu-2/README.md) for every size.

## Coding agents

```sh
./vela primer
./vela brief examples/islands/places.vel
./vela check examples/islands/main.vel --json
./vela map examples/islands/main.vel --json
./vela fix examples/islands/main.vel
./vela agent --root "$PWD"
```

[The primer](docs/primer.md) summarizes Vela’s syntax and ownership rules in one page. Add it to a project's instructions with `./vela primer >> AGENTS.md`. A brief shows a file’s declarations, their callers and the signatures available from its imports.

Use `VELA_DRIVER=reference ./vela check FILE --json` to report multiple independent errors in one run. Some include one exact edit, which `./vela fix FILE` prints as a diff and `./vela fix FILE --write` applies. See [errors and fixes](tools/README.md#errors-and-fixes).

The optional `fix` and `agent` commands use Python 3.9 or later. The last command starts a local Model Context Protocol server over standard input and output. Select `VELA_DRIVER=legacy` for the full inspection interface, including `vela_explain` and exact edits. It waits for a client. Tools are read-only and never execute a Vela program.

| Tool | Purpose |
| --- | --- |
| `vela_brief` | Start here before editing a file |
| `vela_primer` | Read the language primer |
| `vela_check` | Get every independent error with a code, file, line, column and an exact fix or a hint |
| `vela_map` | Find signatures, imports, fields, enum cases, constants, calls and type dependencies |
| `vela_symbol` | Inspect a declaration and determine which callers or users of a type or constant could be affected by a change |
| `vela_explain` | See which optimizations a slow loop misses and the source change that allows each one |

See the [client configuration and examples](tools/README.md) and [project intent for agents](AGENTS.md). Connecting a client is optional. No credentials or hosted service are required.

## Verification

The compiler test suites in this checkout use Python 3. Run `./vela test` for the default compiler or `VELA_DRIVER=reference ./vela test` for the reference compiler. See the [benchmark guide](bench/README.md) for the comparison tools and [Linux x86-64 checks](bench/README.md#native-linux-x86-64).

The [Linux x86-64 results](bench/results/v0.9-linux-decimals/README.md) cover all nine native suites. Vela beat both Blood and Rust on 12 of 27 strict CPU workloads, so the performance gate failed. Vela had the lowest elapsed median on 23 of 41 workloads. [Compare all three languages](https://xcrap.github.io/vela/benchmarks/#builds) or explore [21 public comparisons](https://xcrap.github.io/vela/benchmarks/).

## Implementation and limits

The [default compiler](packages/vela/bootstrap/core/compiler.vel) and [reference driver](packages/vela/bootstrap/reference/host.vel) share Vela’s parser, type checker, optimizer and code generator. See the [bootstrap guide](docs/bootstrap.md) for rebuild instructions. To create a [standalone source archive](tools/standalone/README.md) from the current commit and pinned packages, run `python3 -B tools/standalone.py vela.tar.gz` in a recursive checkout.

Collection element types are fixed. Scoped closures cannot escape their call. The event loop is cooperative, so a blocking callback delays other work. Foreign callers must supply valid pointers and lengths.

Contributors can find the code map and verification rules in [AGENTS.md](AGENTS.md) and checkout maintenance in the [workspace guide](docs/workspace.md).

## License

Vela is available under the [MIT License](LICENSE). The [upstream benchmarks](bench/upstream/LICENSE) and [website fonts](site/assets/fonts/) retain their own copyright notices and license terms.
