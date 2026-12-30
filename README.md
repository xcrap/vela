# Vela

**Vela 0.9.0-dev** is a systems programming language for Apple Silicon and experimental [GNU/Linux ARM64 and x86-64](docs/linux.md) targets. It infers local types and checks ownership, bounds and fallible calls.

[Language guide](#language-guide) · [Examples](examples/) · [Packages](packages/) · [Benchmarks](bench/README.md#native-linux-x86-64) · [Roadmap](docs/roadmap.md) · [Bootstrap](docs/bootstrap.md) · [Count Vela source](tools/source_stats/guide.md)

[Vela 0.8.0](docs/0.8.md) is the stable release. It includes [typed background jobs](docs/typed-jobs.md) and an [experimental WebAssembly library target](docs/wasm.md). Development continues on `main`. Each recursive checkout uses the HTTP, Web and other package revisions recorded by the parent.

## Run a project

The default compiler builds itself from Vela source without Rust. On Apple Silicon, install the Xcode command line tools and Python 3.9 or later. On Linux ARM64 and x86-64, use the [standard shell tools](docs/linux.md#self-hosted-tools). The first command builds the compiler into `.build/`. A basic program needs no package registry.

```sh
git clone --recurse-submodules https://github.com/xcrap/vela.git
cd vela
./vela run examples/islands/main.vel
./vela brief examples/islands/main.vel
./vela check examples/islands/main.vel --json
./vela map examples/islands/main.vel
./vela asm examples/islands/main.vel -o .build/islands.s
./vela build examples/islands/main.vel -o .build/islands
.build/islands
```

The standalone checker reports the first error with a source position. The symbol map lists declarations and references. Use `VELA_DRIVER=reference` to enable additional diagnostics. The launcher never starts the Rust driver implicitly.

To make a [standalone source archive](tools/standalone/README.md), run `python3 -B tools/standalone.py vela.tar.gz` in a recursive checkout. The archive uses committed sources and pinned package revisions. The default archive includes both Vela compilers, the WebAssembly writer and starting snapshots. It contains no C or Rust sources. The default archive supports trusted native objects and SQLite on Linux x86-64. Add `--with-native` for the C example and ABI header.

To reproduce the stable release, add `--branch v0.8.0` to the clone command. This checks out the [release tag](https://github.com/xcrap/vela/tree/v0.8.0) with all 14 pinned repositories.

To update a clean checkout on `main`, run `./tools/update-main.sh`. The [workspace guide](docs/workspace.md) explains how to migrate local work and update one package at a time.

### Which compiler runs?

| Task | Toolchain |
| --- | --- |
| Ordinary `build`, `run`, `check`, `asm`, `brief` and `map` | [Standalone Vela](docs/bootstrap.md#rebuild-the-small-compiler) on Apple Silicon and Linux ARM64 and x86-64. |
| Check SQLite calls or native declarations | Vela validates the arguments and borrowing rules without loading a library. |
| Link SQLite or a trusted `--native` manifest on Linux x86-64 | Vela with a [native bridge](docs/native.md). Requires Python and GNU binutils. SQLite links the system library. Only explicit C source inputs require a C compiler. |
| Build scalar [WebAssembly libraries](docs/wasm.md) | The Vela backend emits the binary directly. |
| Check several errors or preview entry-file edits | `VELA_DRIVER=reference ./vela check FILE --json` or `./vela fix FILE`. The latter uses Python for file operations and diffs. |
| Build a [freestanding ARM64 program](docs/freestanding.md) from Linux | Add `--target aarch64-linux-freestanding -o EXE` to `build`. Both Linux hosts use Vela’s assembler and linker. |
| Inspect [loop optimizations](docs/explain.md) | `./vela explain FILE --json` compares actual optimizer output before and after a checked rewrite. |
| Use ARM64 native links, the original optimizing backend or its assembly ABI | Select `VELA_DRIVER=legacy` explicitly. The retained Rust driver and its native runtime require separate tools. |

Run `./vela bootstrap-core` to reproduce the standalone tools and `./vela test --self-hosted` to exercise them. The [Linux tools](docs/linux.md) produce ordinary static executables with Vela's own assembler and linker. Apple Silicon uses the system assembler, linker, SDK and libSystem.

The [reference bootstrap](docs/bootstrap.md#choose-a-compiler) now compiles a Vela host with all 45 reference modules. It uses the standalone code generator. Each generation builds the next one. Linux compares both assembly and executable bytes. macOS compares assembly before SDK linking. Neither compiler requires a C or Rust compiler to rebuild.

```sh
VELA_DRIVER=reference ./vela bootstrap
VELA_STAGE=2 ./vela run examples/islands/main.vel
VELA_DRIVER=reference ./vela test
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

The executable runs independently of the compiler. Use `./vela --help` for the full command list. The optional [VS Code extension](editors/vscode/README.md) adds highlighting, indentation and snippets.

## Explore Vela

The standalone compiler [reuses successful checks and selects changed project tests](docs/incremental.md). Use `./vela test --changed tests` for source-only tests. Use `--all` when tests depend on external inputs. The [JSON generator](docs/derive.md) creates typed readers and writers from a record declaration. The [text builder](docs/builder.md) appends text and numbers to reusable byte storage.

| Feature | Example |
| --- | --- |
| [Typed results](docs/typed-results.md) | Propagate a failed lookup with `?` and return a checked record from [a catalog](examples/results/main.vel). |
| [Constants and enums](#constants-enums-and-match) | Decode a saved status code and handle every case with `match` in [a ferry timetable](examples/enums.vel). |
| [Owned bytes](docs/bytes.md) | Move a mutable buffer with `return move data` or store immutable bytes in a record using `Blob`. |
| [Collections](docs/vectors.md) | Grow [vectors](examples/vectors.vel), exchange [rows](examples/rows.vel) and intern [map keys](examples/maps.vel). |
| [Compile-time dependency injection](#compile-time-dependency-injection) | Switch between a [live clock](examples/providers/main.vel) and a [fixed test clock](examples/providers/check.vel) without changing the retry logic. |
| [Callbacks](docs/callbacks.md) | Pass a checked [named handler](examples/handlers.vel) or a scoped closure that borrows local state. |
| [Network I/O](docs/network.md) | Use nonblocking TCP and UDP sockets, partial reads, deadlines and [worker processes](examples/net/workers.vel). |
| [Asynchronous work](docs/async.md) | Dispatch a SQLite query to a [cancellable job](docs/jobs.md) and [resume the HTTP response](examples/async/providers.vel). |
| [Freestanding Linux](docs/freestanding.md) | Build a static ARM64 executable with [typed kernel calls](examples/freestanding/main.vel) and no libc dependency. |
| [Missed optimizations](docs/explain.md) | Compare the optimized code for a counted loop and a suggested rewrite with `vela explain`. |
| [Native adapters](docs/native.md) | Link trusted C sources and system libraries using a local manifest. |

```sh
./vela run examples/results/main.vel
./vela run examples/buffers/main.vel
./vela run examples/varint.vel
./vela run examples/async/main.vel
./vela run examples/async/providers.vel
./vela run examples/async/pool.vel
./vela run examples/native/main.vel --native examples/native/vela.link
```

## Packages and apps

The [compiler](packages/vela/), [HTTP](https://github.com/xcrap/vela-http), [Web](https://github.com/xcrap/vela-web), [JSON](packages/vela-json/), [SQLite](https://github.com/xcrap/vela-sqlite) and [UI](https://github.com/xcrap/vela-ui) packages share a workspace. Each has its own source and tests. The [applications](apps/README.md) include [Vela Tokens](https://github.com/xcrap/vela-tokens/blob/main/README.md), a local usage and cost dashboard, and a [benchmark viewer](https://github.com/xcrap/vela-dashboard).

On Apple Silicon with the legacy toolchain, scaffold a Web project with routes, templates, SQLite and a supervised native HTTP server.

```sh
VELA_DRIVER=legacy ./vela web new .build/notes
VELA_DRIVER=legacy ./vela web test .build/notes
```

For the smaller notebook on either platform, use `./vela web --portable new .build/notebook`. For the concurrent notebook, use `./vela web new .build/concurrent --concurrent` and `./vela web test .build/concurrent --workers 4`. The full Web starter runs on Apple Silicon and [Linux ARM64 with GNUstep](https://github.com/xcrap/vela-web/blob/main/LINUX.md). The [server benchmark](https://github.com/xcrap/vela-web/tree/main/bench) compares its one- and four-worker configurations against Blood and Rust using the same HTTP transport.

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

Construct a struct in field order. Assigning a struct copies its value, so changing a local field leaves the original intact. Parameters are read-only. Each struct can have one to eight number, `bool`, `string`, `Blob` or enum fields. The name `len` is reserved for lengths. Use named locals for field and index access. A field can contain a record of numbers, booleans and enums. Read or update it with `box.point.x`. The flattened layout must fit in eight words. Deeper nesting and mutable buffer fields are unsupported. See [nested records](docs/nested-records.md).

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

- `const` names a number, boolean, string or enum case known at compile time. Its value can combine literals and earlier constants with numeric operators, comparisons and conversions such as `u64(x)`. It compiles to the same code as the literal. After `import limits`, use `limits.maxDepth`. Copy an imported string constant to a local before indexing or iterating over it.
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

- `heap(n)` reserves a zero-filled byte buffer of runtime length. Vela frees it on scope exit or an early return. A zero-length buffer is valid. An invalid runtime size, allocation failure, invalid index or out-of-range byte write stops the program with status 70. The message [names the source line](tools/README.md#failed-runtime-checks) of a failed index, byte, division or `pop`.
- `bytes(256)` and `[5, 6, 7]` create stack-owned byte buffers. Stack buffer length must be known at compile time. The total limit is 16,384 bytes per function. Reads yield `u64` and writes must fit 0–255.
- [Binary operations](docs/bytes.md#byte-operations) include checked copies between buffers, little-endian word loads and unsigned variable-length integers.
- A buffer parameter borrows by default. Write `mut` in the signature and at the call site for exclusive mutation. A call cannot simultaneously borrow one buffer as both mutable and shared. `for mut pixel in pixels` grants exclusive access through the current byte.
- `result = move buffer` transfers ownership without copying data. The old name becomes invalid. A move requires a fresh destination in the declaring block. Use `return move buffer` to return a heap allocation as `u8[]` or `u64[]`. Stack storage and borrowed parameters stay local. See [ownership.vel](examples/ownership.vel) for an intentional diagnostic.
- String literals have static storage. Dynamic strings use automatic reference counting. The compiler can reuse stack storage when it proves a formatted string stays local. These checks cover the language features above. This prototype has no formal memory-safety proof or general lifetime system.

Pass `view(data, start, count)` to a shared `u8[]` parameter to read a range of a byte buffer or Blob without copying. An empty view at the end is valid. An invalid range stops execution before the call. Use `snapshot` for an owned copy. See [byte views](docs/byte-views.md).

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

`array(n)` allocates a zeroed `u64[]` of runtime length. `dict()` maps strings to unsigned words. `wordMap()` maps unsigned words to unsigned words. Either map accepts an optional initial capacity, starts empty and grows as needed. A missing key reads as zero. Use `hasKey(counts, word)` to distinguish missing from present. Arrays and maps support `.len`, moves and checked borrows. For example, a function taking `mut counts: dict` requires `mut counts` at the call site.

For a string dictionary, `internKey(mut labels, text)` returns a zero-based insertion index. New keys get value zero and existing values stay unchanged. `keyAt(labels, i)` and `valueAt(labels, i)` read the key and value in insertion order. Invalid indices stop the program with status 70. Numeric maps have no iteration order. Try [maps.vel](examples/maps.vel) with `./vela run examples/maps.vel`.

### Files, errors and standard modules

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
- `import sqlite` provides `sqlite.exec(path, sql, ...)` for a single statement without returned rows. `sqlite.query(path, sql, ...)` returns rows as a JSON array from a read-only connection. Use [`sqlite.scan`](https://github.com/xcrap/vela-sqlite/blob/main/README.md#one-pass-reads) for a one-pass aggregate with a small page cache. Use `sqlite.batch` to execute several statements on one connection. Each call accepts up to four bound text values. Batches follow normal SQLite autocommit rules unless you include an explicit transaction. Use unique column names and JSON-compatible values. See [the expense model](https://github.com/xcrap/vela-expenses).
- [`import net`](docs/network.md) provides scoped sockets, readiness waits and process workers. The [pool example](examples/async/pool.vel) opts into [worker reuse](docs/jobs.md). The [binary TCP app](https://github.com/xcrap/vela-netbench/blob/main/README.md) reads through EOF and sums every byte.
- [`import http`](https://github.com/xcrap/vela-http/blob/main/README.md) provides GET, POST and a preview server on both targets. Both targets support structured requests, streaming, WebSockets and an optional [concurrent transport](https://github.com/xcrap/vela-http/blob/main/CONCURRENT.md) for TLS, HTTP/2 and HTTP/3. [`import ui`](https://github.com/xcrap/vela-dashboard/blob/main/README.md) provides escaped text and HTML components. Built-in modules take precedence over sibling files. The index identifies their sources with `@std/`.

### Modules, control flow and numbers

- Put `import places` on its own line before declarations. Vela looks for `places.vel` beside the entry file, then `packages/places/places.vel` below the same directory. Use `places.Island` for a type or constructor and `places.describe(...)` for a function. Imported modules must explicitly import their own dependencies. Cycles, duplicate imports and paths outside these locations are rejected.
- Use `fn main()` as the entry point. `check`, `map` and `asm` also accept libraries. The first eight argument words use registers and additional words use the stack. A signature can use up to 2,048 words subject to the frame spill limit. A buffer uses two words, a struct uses one per field, and a string or enum uses one.
- Use braces, one statement per line and `//` comments. First assignment declares a local with an inferred, fixed type. Names are case-sensitive. `if`, `else if` and `while` require a boolean. `&&` and `||` short-circuit. `for i in start..stop` evaluates its bounds once and excludes the upper bound. Use `break` to leave the innermost loop and `continue` to start its next step. Both release temporaries in the scopes they leave. See [loop control](docs/loop-control.md).
- `u64` wraps modulo 2⁶⁴. Use decimal or hexadecimal literals with optional underscores. Shifts use the low six bits of the count. Division and remainder by zero are errors. See [Fibonacci](examples/fibonacci.vel), [pixel inversion](examples/pixels.vel) and the [prime sieve](examples/sieve.vel).
- `i64` uses wrapping two’s-complement arithmetic. Signed division truncates toward zero. `i64` right shifts extend the sign. Decimal fractions and exponent literals use `f64`. Division by either sign of zero fails. Use `i64(x)`, `u64(x)` or `f64(x)` to convert explicitly. Use `floatBits(x)` and `fromBits(n)` to preserve IEEE-754 bits. Integer-to-integer conversions preserve bits. Float-to-integer conversion truncates and saturates, mapping NaN to zero.
- Single quotes denote a byte value of type `u64`. Write `'A'`, `'\n'` or `'\xFF'`. See [byte iteration](examples/bytes.vel).

## Coding agents

```sh
./vela primer
./vela brief examples/islands/places.vel
./vela check examples/islands/main.vel --json
./vela map examples/islands/main.vel --json
./vela fix examples/islands/main.vel
./vela agent --root "$PWD"
```

[The primer](docs/primer.md) is one page on writing Vela for a model that knows Rust, Go or Python. Add it to a project's instructions with `./vela primer >> AGENTS.md`. A brief is the smallest context for editing one file: its declarations, their callers and the signatures available from its imports.

Use `VELA_DRIVER=reference ./vela check FILE --json` to report multiple independent errors in one run. Some include one exact edit, which `./vela fix FILE` prints as a diff and `./vela fix FILE --write` applies. See [errors and fixes](tools/README.md#errors-and-fixes).

The last command starts a local Model Context Protocol server over standard input and output. Select `VELA_DRIVER=legacy` for the full inspection interface, including `vela_explain` and exact edits. It waits for a client. Tools are read-only and never execute a Vela program.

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

For Linux x86-64 use the [three-language checks and comparisons](bench/README.md#native-linux-x86-64). On macOS, both Vela profiles use Python 3 and the Apple command line tools. The historical compatibility suite uses Rust when selected with `VELA_DRIVER=legacy`. HTTP interoperability tests use OpenSSL and curl with HTTP/2 and HTTP/3 support. Install llhttp to exercise the portable native Web server. The [benchmark guide](bench/README.md) lists the additional Blood, Rust, C and PHP requirements.

```sh
./vela test
VELA_DRIVER=reference ./vela test
VELA_DRIVER=legacy python3 packages/vela-web/framework_tests.py
./vela verify --json .build/candidate.json
VELA_DRIVER=legacy python3 bench/suite.py .build/snapshot --repeat-full --repeat-web --repeat-apps
```

See the [0.8.0 verification summary](docs/0.8.md#verification) for the audited Mac and Linux comparisons and remaining gaps.

The [0.8.0-rc.6 Linux results](bench/results/v0.8-linux-rc6/README.md) include all eight native runs with the 45-module compiler.

The [0.8.0-rc.5 Linux results](bench/results/v0.8-linux-rc5/README.md) include all six native runs with the 44-module compiler.

The [0.9 development results](bench/results/v0.9-linux-self-hosted/README.md) measure the standalone compiler on Linux x86-64. The programs passed the output checks. Vela did not meet the strict performance gate against Blood and Rust. The report includes all 27 CPU comparisons and 41 descriptive elapsed medians.

The [0.8.0-rc.4 Linux results](bench/results/v0.8-linux-rc4/README.md) compare the 43-module compiler with optimized Blood and Rust on 13 kernels, six applications and 41 pinned workloads.

The [0.8.0-rc.3 Linux results](bench/results/v0.8-linux-rc3/README.md) include all six native runs with the 41-module compiler. The [0.8.0-rc.2 Linux results](bench/results/v0.8-linux-rc2/README.md) include all six comparison runs and the alternating Tokens and Expenses comparisons with [RC1](bench/results/v0.8-linux-rc1/README.md).

The [0.7 measurements](bench/results/v0.7-frontend/README.md) cover the 27-module compiler, both service-dispatch experiments and two runs of the 41 workloads. The [shared syntax tree](bench/results/v0.7-tree/README.md) lowered the cost of checking and compiling large programs. The [21-module follow-up](bench/results/v0.6-trees/README.md) covers the operator tree and reference-transfer changes. The [performance dashboard](site/benchmarks/) presents the [20-module compiler report](bench/results/v0.6-bootstrap/README.md). It compares stage 1 with the previous build and the Rust seed and includes two application passes and four passes over all 41 Blood workloads. The [compiler and worker report](bench/results/v0.6-compiler/README.md) covers the 13-module bootstrap, paired server builds, application CPU and all 41 Blood workloads. The [earlier 0.6 performance update](bench/results/v0.6-parser/README.md) lists wins, losses and inconclusive comparisons and includes a paired comparison with the [previous 0.6 build](bench/results/v0.6-throughput/README.md). See the direct comparisons with [Blood](bench/results/v0.6-bootstrap/blood.md) and [Rust](bench/results/v0.6-bootstrap/rust.md) for individual CPU and elapsed-time results. A strict win requires a statistically significant reduction of at least 3% in median CPU time. The [41 Blood workloads](bench/upstream/full/README.md) use a separate elapsed-time measurement and check the published answers.

## Implementation and limits

The [legacy compiler](packages/vela/src/main.rs) uses Rust, an [assembly scanner](packages/vela/src/scan.s) and backends for [ARM64](packages/vela/src/arm.rs) and [Linux x86-64](packages/vela/src/x86.rs). The legacy runtime combines [assembly](packages/vela/src/runtime.s) and [C](packages/vela/src/core.c). Collection element types are fixed. Scoped closures cannot escape their call. The event loop is cooperative, so a blocking callback delays other work. Foreign callers must supply valid pointers and lengths.

See [AGENTS.md](AGENTS.md) for the code map and verification rules.

## License

Vela is available under the [MIT License](LICENSE). The [upstream benchmarks](bench/upstream/LICENSE) and [website fonts](site/assets/fonts/) retain their own copyright notices and license terms.
