# Building the Vela compiler with Vela

The default [Vela compiler](../packages/vela/bootstrap/core/compiler.vel) builds itself on Apple Silicon and Linux ARM64 and x86-64. Its [package loader](../packages/vela/bootstrap/core/bundle.vel), parser, type and ownership checks, [inspection tools](../packages/vela/bootstrap/core/symbols.vel), [optimizer](../packages/vela/bootstrap/core/optimize.vel) and code generator run in Vela. Run `./vela bootstrap-core` for an explicit rebuild. `./vela bootstrap` and `./vela rebuild` select the same path by default.

On Linux, Vela's assembler and ELF writer build static executables. The [x86-64 linker](../packages/vela/native/x86link.vel) translates the compiler's ARM64 dialect to native instructions and adapts [Linux calls and signal handling](../packages/vela/native/x86linux.vel) at link time. Apple Silicon uses the system assembler, linker and SDK.

Set `VELA_DRIVER=self-hosted` to forbid a reference build. Alternatively, place `--self-hosted` immediately after the source filename. The launcher never retries a failed standalone compilation with the reference compiler. On Apple Silicon and Linux x86-64, the standalone tools support [SQLite](native.md#sqlite) and [explicit native links](native.md#explicit-linking). On Apple Silicon, the driver selects SQLite from the macOS SDK and accepts `--native app.link` with `--package ui`.

The [reference host](../packages/vela/bootstrap/reference/host.vel) runs in Vela. It links the 45 reference modules with the native compiler and uses [driver.vel](../packages/vela/bootstrap/driver.vel) to plan compilation. Both compiler profiles share the Vela parser, type checker, code generator, optimizer and native tools. The [legacy host](../tools/legacy.sh) is available explicitly for differential tests and features still awaiting a port.

## Rebuild the small compiler

On Apple Silicon, install the Xcode Command Line Tools with `xcode-select --install` if needed. Run these commands from the Vela directory.

```sh
./vela bootstrap-core
./vela run examples/islands/main.vel
```

The [macOS launcher](../tools/darwin/) checks the [pinned compiler and runtime assembly](../packages/vela/bootstrap/seed/darwin-arm64/README.md) and uses Apple’s assembler and linker to start the build. The [Vela build driver](../tools/darwin/main.vel) prepares the runtime assembly and plans each generation of the compiler, optimizer, package loader and driver itself. A [shell adapter](../tools/darwin/bootstrap.sh) runs the system tools and publishes each verified generation under a lock. Three consecutive generations must produce identical assembly. Comparing assembly excludes SDK metadata in Mach-O binaries. Later runs reuse the tools in `.build/darwin-arm64/` until their inputs change.

On Linux ARM64 or x86-64, use the following commands.

```sh
./vela bootstrap-core
./vela run examples/async/pool.vel --self-hosted
./vela build packages/vela-http/examples/server.vel -o .build/server
./vela build packages/vela-http/examples/client.vel --self-hosted -o .build/client
```

With no installed tools, the first Linux build uses a pinned pair of static executables for the host. The build script copies them to a private directory and checks `SHA256SUMS` before making them executable. The hashes detect accidental changes. Trust comes from the checkout and its history. The seed can be older than the sources. Each seed guide records the revision and independent reproduction steps.

| Seed | Installed tools | Force a fresh build from the seed |
| --- | --- | --- |
| [Linux x86-64](../packages/vela/bootstrap/seed/linux-x86_64/README.md) | `.build/x86_64/` | `sh packages/vela/bootstrap/core/build.sh --x86-64 snapshot` |
| [Linux ARM64](../packages/vela/bootstrap/seed/linux-arm64/README.md) | `.build/` | `sh packages/vela/bootstrap/core/build.sh snapshot` |

Subsequent builds start with the installed `vela-core` and `vela-core-link`. Each generation compiles the next compiler, the [package loader](../packages/vela/bootstrap/core/bundle.vel) and the linker for the chosen target. It also builds the [optimizer](../packages/vela/bootstrap/core/optimize.vel) and the [link manifest reader](../packages/vela/bootstrap/core/manifest.vel). The build script compares three successive generations of assembly and executable bytes for all five tools before installing them. Native builds need shell utilities for file management, locking and comparisons. Vela supplies the assembler and linker for each host.

On x86-64, building the ARM64 tools or reproducing the x86-64 seed through the independent `--x86-64 from-arm` path requires `qemu-aarch64`. The low-level `build.sh seed` command deliberately uses the independent ARM64 reference compiler for differential testing.

On the self-hosted path, `check` applies the same type, ownership and lowering rules as the build. Use `asm` to print the checked application assembly, or add `-o FILE.s` to save it. Both commands accept libraries without an entry point and stop before linking. The separate runtime is supplied during a build. The standalone tools include a [first-error JSON check and a declaration and reference map](linux.md#self-hosted-tools), filtered text briefs, `map --symbol NAME` and paginated `map --module NAME`. Use the Vela reference compiler for error recovery and entry-file fixes. The [Vela optimization report](explain.md) compares checked loop alternatives. The legacy backend provides additional remarks.

A brief can show one imported module, a symbol and its callers, or a file in the context of a particular entry point.

```sh
./vela brief examples/islands/main.vel --module places
./vela brief examples/islands/places.vel --symbol describe --entry examples/islands/main.vel
```

The standalone compiler returns eligible two-field integer records in registers, including through recursive calls and callbacks. Field-only consumers can read the pair without an arena allocation. Values that escape still receive stable storage.

When a successful `Result` carries one of these pairs, the caller receives both words and a zero error pointer. A failure supplies zero words and a nonempty error. A caller that only inspects the result can keep its wrapper and payload on the stack. An escaping value still gets stable storage.

On Linux, a collection can reuse an unreachable byte mapping up to 2 MiB for a new request of the same size. The allocator clears the bytes first. Large regular file reads can fill private storage directly. If a file grows, the reader keeps the prefix and continues reading. Text still passes UTF-8 validation.

The Vela optimizer keeps a freshly constructed record in its own storage while every use selects one of its fields. A whole-record copy or rebind keeps the ordinary copy-on-write path. For eligible counted loops over a fixed array the optimizer checks the complete row range before the first access. If that guard fails the original checked loop still runs, including any effects before an invalid access.

The standalone optimizer processes the private instruction listing after checking. It promotes whole frame slots into registers, shortens stack frames and forwards values across short straight-line instruction sequences. A loop over wrapping integer recurrences can reuse the [affine planner](../packages/vela/bootstrap/affine.vel) to combine 64 iterations at a time. The guard checks the remaining trip count. The original loop handles the tail. Calls, observable effects and unsupported expressions prevent batching. Differential tests compare output and traps against the unoptimized listing.

The optimizer recognizes sums over words and bytes. It checks the complete range before selecting a bulk loop, and keeps the original accesses when the range might be invalid. A pure store loop with a masked index can start at the final address cycle when the mask fits the array. Each skipped write is overwritten before any read. The compiler retains the original loop if it sees a call, another store, an indirect load or an index operation that could shift high bits into the masked address.

The [x86-64 period planner](../packages/vela/native/x86period.vel) checks whether a wrapping sum adds a repeating term. It traces each use of the counter through the scalar loop and derives a power-of-two period from the masks. Only the sum and counter can carry changing values from one iteration to the next. If the proof succeeds and there are at least two complete cycles before the tail, Vela runs one cycle and multiplies its contribution by the cycle count. The tail contains at least one iteration and at most one full period. Executing it normally restores the final register values and condition flags. Short ranges and unproven loops use the original instructions.

For division by small positive constants, Vela can multiply by a rounded reciprocal and use the high half of the product. A correction step handles divisors that need one additional bit. Zero divisors still trap. The x86-64 linker keeps compare flags in the processor when the next condition consumes them and both paths overwrite the flags before another use. Direct jumps to the condition retain a separate entry.

Short literal prefixes followed by an unsigned decimal can share stack storage when the resulting text stays in scope. A dictionary copies a new key before retaining it. Appending text checks capacity once and copies the whole byte range. Word and byte vectors can grow in place at the end of the arena. Word sorting uses bounded scratch storage and keeps an in-place heap for inputs over 262,144 words.

On hosted Linux, the compiler can put a local word or byte vector header in a 32-byte stack slot. It initializes the slot before allocating the backing buffer. A move in the same block transfers the binding and keeps the original cleanup point. The buffer remains visible to the collector. String vectors and clones keep the ordinary allocation path.

For direct calls with three to twelve arguments, the compiler can place trailing values in argument registers if every read comes from a promoted local and no earlier destination clobbers it. Nested calls and expressions keep the normal evaluation order.

The x86-64 collector checks the arena bounds before looking up a block. It can trace a run of pointers and sweep adjacent survivors in registers. A mapped address, a gap between survivors or a different collector layout takes the ordinary path.

For fixed row loops, the x86-64 linker tracks the values read and written by each operation. It can pair independent double-precision operations in SSE2 registers. A store that might overlap a later read prevents that pairing. The compiler preserves the order of additions and checks both signs of zero before division. On repeated walks the loop keeps live registers between iterations. For longer walks it checks processor and operating system support for AVX2 before selecting three-operand instructions. Short walks and machines without support use the SSE2 path.

On x86-64 the [row loop emitter](../packages/vela/native/x86row.vel) can keep the pointer, counter and short-lived values in registers through a guarded loop. It retains the original instructions for jumps into the middle of the loop. A vector push with spare capacity writes the new element directly. Growth and invalid bytes still go through the checked runtime. The allocator tracks nonempty size classes in five words and skips empty bins when looking for reusable storage.

The [scalar loop emitter](../packages/vela/native/x86loop.vel) assigns up to four additional values to x86-64 integer registers for a short loop. A checked memory loop can use a fifth register when no division or high-half multiplication needs it. The emitter checks every instruction and branch target before emitting code. Calls, unsupported memory operations, unsupported flag dependencies or excess register pressure keep the ordinary translation. A conditional negation can use a conditional move, and a quotient followed by an exact remainder calculation can share one division. Scalar floating-point chains keep intermediate results in SSE registers and preserve the rounding of each operation.

The [floating-point emitter](../packages/vela/native/x86float.vel) can carry a scalar in an SSE register between iterations of a straight-line loop. It rejects loops that already use the borrowed register and restores its previous value on exit. The [linker](../packages/vela/native/x86link.vel) can also turn a compare and an in-place conditional increment into a direct test of the host flags. An independent branch to the increment still sees the original guest flags.

For a byte update such as `bins[i] = (bins[i] + 1) & 255`, the optimizer keeps the first bounds check. It reuses that address only if neither the buffer nor the index changes and the mask guarantees that the value fits in a byte. On x86-64, the [indexed loop emitter](../packages/vela/native/x86indexed.vel) can also reuse a checked word address across a read and write. An out-of-range index still reaches the original failure path with the same register values, flags and stack.

The [x86-64 byte fill](../packages/vela/native/x86fill.vel) groups four updates of a wrapping recurrence of the form `state = state * m + c`. It requires constant coefficients, a checked span and a byte extracted from the low 32 bits of each state. The fourth update keeps the full 64-bit state. For spans of at least 16 KiB, a CPU and operating system check can select AVX2. The compiler computes eight consecutive bytes from one seed while carrying the eighth state at full width. It leaves 5 to 12 bytes for the four-byte groups and checked tail. The last one to four bytes use the ordinary loop. The [byte sum](../packages/vela/native/x86bytes.vel) processes complete groups of eight after the 64-byte blocks. If a partial group follows a full group of eight, it reads the last eight bytes of the span and shifts away the overlap before summing. For example, a 31-byte span contributes three groups of eight and the last seven bytes. A remainder of fewer than eight bytes after the 64-byte blocks uses individual loads. Empty spans perform no load.

The collector tracks the highest global blob cell ever initialized and scans through that slot. Lower writes and clears leave this bound unchanged. A program that never stores a blob pays no scan cost for the empty table.

On x86-64, a signed decimal scan with four bytes available after the optional sign can validate the first four digits together. Two multiplies combine pairs of digits into a value from 0 to 9,999. When eight bytes are available the scanner can combine the next four digits, stopping at the first delimiter. A shorter tail uses the ordinary scanner. Longer inputs retain the overflow checks. A checked array or byte access can combine address arithmetic and the load in one instruction, retaining the original bounds check.

The [word-vector append loop](../packages/vela/native/x86append.vel) can write consecutive indices in pairs up to the available capacity. Growth still runs the original allocator. A [pop-and-sum loop](../packages/vela/native/x86drain.vel) can combine four words at once and clears each vacated slot so it cannot retain a managed value. Both paths check the runtime and loop instructions and leave the final iteration to the ordinary loop.

The [x86-64 memory emitter](../packages/vela/native/x86memory.vel) moves 64-bit integer words directly between stack slots and their assigned registers. The stack pointer has its own register, so loading a value cannot change the base of a second load. For a pair with writeback, both accesses use the old stack pointer before it changes. Register-indexed addresses and narrower values use the general path.

For arrays of up to three words, the [small array allocator](../packages/vela/native/x86arena.vel) checks the managed runtime layout and the available capacity before reserving space. It sets the same header and clears the payload and padding even when the arena has rewound into previously used storage. Reusable slots, cached splits and collection use the ordinary allocator.

The allocator tracks the highest address used before any collection. It can skip clearing untouched storage above that address. During a sweep it skips 64 KiB regions without live object headers. Each string dictionary remembers the last entry read so a write to the same key can avoid hashing it again. A distinct short key must match in length and every byte.

Hosted programs on Apple Silicon use [NEON validation](../tools/darwin/utf8.s) for UTF-8 ranges of at least 19 bytes, and for shorter ones in `scan.utf8`. The bootstrap tools keep their scalar loops. Linux x86-64 selects the appropriate validator at runtime. Both targets preserve the different NUL rules for text conversion and byte scans.

The compiler uses seven production parser modules, the shared [native type policy](../packages/vela/bootstrap/layout.vel), a Linux adapter signature table and a [decimal converter](../packages/vela/bootstrap/core/decimal.vel) that rounds binary64 literals to nearest with ties to even. The hosted loader resolves siblings and project-local package entries, retains user declarations and emits reachable standard-library functions, including callbacks. The compiler checks the flattened source, validates the names, arities, return types and mutability of kernel calls, and lowers typed results, error propagation, byte views, immutable Blobs, vectors, dictionaries, nested records, enum matches, scoped functions, floating-point arrays and process-owned sockets. The compiler emits ARM64 instructions for `sqrt` and `popcount`. It accepts hexadecimal byte escapes and checks the range of integer literals in signed contexts, including `Result<i64>` payloads. The runtime supports reactor tasks, timers, background jobs and reusable worker pools.

The hosted loader accepts up to 1,024 modules, including the entry file and standard-library dependencies. A single import chain can contain up to 64 modules. A cycle points to the import that closes it. A standard module reserves its prefix followed by an underscore even in files that do not import it. For example, a local module named `batch_cell` conflicts with the `batch_` prefix.

`check`, `check --json`, `build` and `run` map compiler errors back to the original file. Columns start at one and count Unicode characters. The loader replays the bundle with the same native options to reverse edits such as replacing `places.describe` with `places_describe`.

`./vela run` includes source locations for direct array, vector, string and constant-table index checks. A failure such as `other.vel:5:11 index 4, length 3` names the first token of the index expression. Each failure branch selects a message in read-only data. Successful accesses do no location lookup. Checks inside runtime helpers, including borrowed byte views, can still fail without a location.

Saved executables keep the compact runtime messages shared with other targets. Use `VELA_RUNTIME_LOCATIONS=1 ./vela build app.vel -o app` to include the same table as `run`. To get the compact output with `run`, set `VELA_RUNTIME_LOCATIONS=0`. The setting applies when compiling a hosted program. Freestanding and GPU builds omit the table. Compile errors use the original source positions with either setting.

The direct compiler interface below accepts explicit inputs without package search. Lowering errors can refer to byte offsets in the combined input. Choose the commands for your host.

```sh
# Linux x86-64
.build/x86_64/vela-core --syntax packages/vela/bootstrap/*.vel
sh packages/vela/bootstrap/core/build.sh --x86-64 FILE.vel -o NEW_EXE helper.vel
```

```sh
# Linux ARM64
.build/vela-core --syntax packages/vela/bootstrap/*.vel
sh packages/vela/bootstrap/core/build.sh FILE.vel -o NEW_EXE helper.vel
```

```sh
# Tests on either native host
python3 -B packages/vela/bootstrap/core/modules_test.py
python3 -B packages/vela/bootstrap/core/project_test.py
python3 -B packages/vela/bootstrap/core/protocol_test.py
```

Supply the entry file first, followed after the new output path by every imported file, including transitive dependencies. Omit the list for a single-file program. The output must be new and on the checkout filesystem. The compiler resolves modules by filename and rejects duplicate, missing, cyclic and unused inputs. It does not search for packages. Syntax mode accepts files individually without resolving imports or checking types.

A direct build accepts up to 56 files and 1 MiB of UTF-8 input in total. Small standalone programs use a 64 MiB arena. Hosted compilation accepts a combined bundle of up to 2 MiB, 4,096 functions, 160 parameters per call (only scalar arguments after the first 32), 512 record types, 32 scalar fields per record and 160 live locals per function. The linker accepts assembly files of up to 16 MiB. Its bounded writer only creates new files and rejects symlinks in the output path.

The hosted runtime and tools use a 224 MiB non-moving arena. Byte allocations of at least 1 MiB use sparse mappings bounded by 1 GiB per allocation and 4 GiB in aggregate. Word arrays remain scannable. Conservative collection can retain address-like words and fragmentation can reduce available space. Invalid indexing, byte overflow, division by zero and arrays above their [limits](../tools/README.md#failed-runtime-checks) print one line and terminate with status 70. An exhausted arena and a byte allocation above 1 GiB terminate with status 70 without a message. HTTP protocol limits apply independently.

The compiler implements a subset. Its move checks require a local owner in the same block. Scoped functions use stack environments and cannot escape to workers. The legacy compiler still covers additional expression and ownership rules, numeric syntax, optimization and diagnostic tools. The self-hosted compiler has no C adapter fallback. For the scope of automatic selection see the [Linux guide](linux.md).

On Apple Silicon, run `sh tools/darwin/test_no_python.sh` from a full checkout to repeat the [macOS build checks](../tools/darwin/test_no_python.sh). The script blocks Python commands while it checks the first run, compiler reuse, reference stages, diagnostics and WebAssembly output. Start from a fresh checkout to include the first build from the seed.

The optional compiler test suites in a full checkout use Python 3. Run `./vela test --self-hosted` on Apple Silicon or Linux to test the standalone compiler. On Linux this rebuilds from the pinned seed and tests the tools, hosted runtime and HTTP with the reference driver disabled. For only the isolated build, run `python3 -B packages/vela/bootstrap/core/selfhost_test.py`. It copies only the standalone sources and seed into a fresh directory, verifies corruption rejection, rebuilds from the seed, checks ELF dependencies of the tools and all seven HTTP examples, builds the reactor and pool examples, and runs a UTF-8 client/server loopback. The Linux builder uses shell utilities and the Vela tools.

Run `tools/linux/test-bootstrap.sh` for the ARM64 check, including the reference compiler. This requires QEMU on x86-64. The module tests exercise production bootstrap sources, compare integer results, check parsed trees and compare ARM64 emitter output. Protocol tests compile and run 19 closed HTTP package programs including HPACK, QPACK and HTTP/3. Set `VELA_DRIVER=legacy` explicitly to compare the same sources against the [legacy compiler](#legacy-compiler). The separate `hosted_test.py` compares the two Vela linkers on that compiler’s output.

## Run the standalone parser

On Linux, `bootstrap-link` starts with the self-hosted ARM64 tools. It builds the assembler from Vela sources, uses that assembler to produce two further copies and installs the result only if the bytes match. Native ARM64 needs only shell utilities. On Linux x86-64 install `qemu-aarch64` to execute those binaries.

```sh
./vela bootstrap-link
VELA_LINKER="$PWD/.build/vela-link" packages/vela/bootstrap/native/build.sh
packages/vela/bootstrap/native/test.sh
```

The [standalone front end](../packages/vela/bootstrap/native/main.vel) embeds the existing bootstrap scanner, declarations, syntax and name checks. Run `.build/vela-front --project examples/islands/*.vel` on ARM64, prefixing the command with `qemu-aarch64` on x86-64. Pass every file of a closed project explicitly. `--tree FILE.vel -o OUT` exports the flat tree. These checks cover source structure, declarations, imports, cycles and call arity. The regular compiler still supplies full type inference, ownership checks, lowering, optimization and emission. The standalone parser and small compiler are separate programs.

## Choose a compiler

Run these commands from a recursive checkout on a supported host. The bootstrap first rebuilds Vela’s native tools from the pinned snapshots or the installed tools. They compile the reference host and the complete module graph into stage 0. That executable compiles the same graph for stage 1. Stage 1 repeats the build for stage 2.

```sh
VELA_DRIVER=reference ./vela bootstrap
VELA_STAGE=1 ./vela check examples/closures.vel --json
VELA_STAGE=2 ./vela run examples/islands/main.vel
```

The build compares all three assemblies and, on Linux, all three static executables before installing `vela-reference0`, `vela-reference1` and `vela-reference2` in the host build directory. The launcher selects stage 0 when `VELA_DRIVER=reference` is set without a stage. `VELA_STAGE=1` and `VELA_STAGE=2` select the corresponding executable. Changes to reference inputs invalidate the cached stages. A failed rebuild stops the command.

To run the reference test suite from a full checkout, use `VELA_DRIVER=reference ./vela test` with Python 3. The [isolated Linux test](../packages/vela/bootstrap/reference/reference_test.py) copies the Vela and assembly sources and the seed to a fresh directory, with external compilers and the system linker excluded from the build path. It runs each stage, inspects the ELF headers, builds a WebAssembly library and checks that a broken module leaves the previous compiler untouched. With the pinned HTTP package present, the test also builds a client and server with stage 2, inspects their ELF dependencies and runs them over loopback. On Apple Silicon both compiler profiles use Apple’s assembler, linker, SDK and libSystem.

### Compatibility limits

Compiling the reference modules checks their reproducibility. Only passes called by the new compiler run on an application. The complete legacy optimizer, its assembly ABI, arbitrary native ARM64 links and some recovery rules still need the legacy host. The Vela recovery pass offers conservative edits to the entry file. `fix --write` rechecks a proposed change and leaves it unapplied if new errors appear. On Linux x86-64 the assembly bridge can link self-contained objects without libc. SQLite requires its system library and glibc. A manifest that names C source still needs a C compiler.

## Legacy compiler

The rest of this guide describes the original comparison toolchain. It requires Rust, a C compiler and system linking tools. Select it with `VELA_DRIVER=legacy`, including when setting `VELA_STAGE` for a historical comparison.

```sh
VELA_DRIVER=legacy ./vela bootstrap
VELA_DRIVER=legacy VELA_STAGE=2 ./vela run examples/islands/main.vel
```

### Rebuild with the cached legacy host

After a successful bootstrap you can edit the bodies of the Vela compiler modules and rebuild them without running `rustc`. On x86-64 the compiler still invokes GCC for each generated C translation unit.

```sh
VELA_DRIVER=legacy ./vela rebuild
.build/vela-rebuilt check examples/islands/main.vel --json
```

The [rebuild script](../packages/vela/bootstrap/cycle.py) starts from the verified stage 2 and links the new objects with the cached Rust host. That compiler rebuilds the modules again. All three compilers must agree on the assembly for every module and the reference programs. Only then does the script replace `.build/vela-rebuilt`. It leaves the seed and both installed stages alone.

A lock prevents a concurrent bootstrap from replacing the host during a rebuild. The script checks hashes of the starting compiler, host objects and host inputs before and after the cycle. Run `VELA_DRIVER=legacy ./vela bootstrap` again if the cache is missing or stale, or to check a change against the independent seed. The cycle still uses Python, the platform assembler and linker through `cc`, and GNU binutils on Linux. The general-purpose bootstrap still needs Rust. The standalone compiler has a separate seed for each host.

## What runs in Vela

| Module | Responsibility |
| --- | --- |
| [Driver options](../packages/vela/bootstrap/driver.vel) | Parse options for `asm`, `build`, `run`, `check`, `map` and `explain`, preserving argument order. Choose the backend, entry-point requirement, native access, optimization and default output policy. |
| [Reachability](../packages/vela/bootstrap/reachability.vel) | Choose entry points for standalone programs, native exports, portable JSON and WebAssembly. Retain the transitive closure of calls and callback addresses. |
| [Managed runtime](../packages/vela/bootstrap/managed.vel) | Check whether a hosted ARM64 program can use the standalone text, buffer and file helpers. Unrecognized services require the ordinary runtime. |
| [Scanner](../packages/vela/bootstrap/scanner.vel) | Scan a file into two words per token: its offset, its length and whether a line break precedes it. |
| [Literals](../packages/vela/bootstrap/literals.vel) | Check digits, separators, overflow and escapes in a range of the source. Decode integers and bytes to a word and strings to a separate buffer. |
| [Tree](../packages/vela/bootstrap/tree.vel) | Name the node kinds and write nodes into the flat syntax tree within its bounds. |
| [Types](../packages/vela/bootstrap/types.vel) | Read tokens and names. Parse ordinary and qualified types, buffer suffixes, Result payloads and callback signatures, including scoped callbacks. |
| [Declarations](../packages/vela/bootstrap/declarations.vel) | Check imports and declaration order. Describe each function signature, record, enum, constant and external function in words. |
| [Syntax](../packages/vela/bootstrap/syntax.vel) | Parse a whole function body or the value of a constant in one call: expressions, closures, blocks, `match` arms and every other statement form. Write the nodes directly and stop at the first error. |
| [Call names](../packages/vela/bootstrap/names.vel) | Give every call in a file its project-wide name and find the first module that is not imported. Check that a tree is sound, which the tests use on both parsers. |
| [Expression types](../packages/vela/bootstrap/exprtypes.vel) | Type literals, names, lengths, operators, indexed reads, ordinary calls, local and scoped callback calls with value arguments, record and enum constructors, nested scalar fields and result fields, numeric conversions and `?` from the tree. Resolve dictionary reads, vector reads, `files` and SQLite overloads, fold constants and choose the first diagnostic. |
| [Result types](../packages/vela/bootstrap/typecheck.vel) | Decide which payloads can be inferred or declared and check named records in signatures. |
| [Result lowering](../packages/vela/bootstrap/result_lower.vel) | Plan payload copies, inactive reference defaults and the success and failure edges of `?`. |
| [Control flow](../packages/vela/bootstrap/control.vel) | Check enum coverage, choose dispatch order and plan counted loops including jumps and bound evaluation. |
| [Calls](../packages/vela/bootstrap/callcheck.vel) | Read argument nodes and live bindings to plan direct, external and callback calls. Check storage, overlapping loans and ABI width. For native calls, select the access mode of each argument and flag missing or extra mutation markers in argument order. Select network handler signatures including providers and completions for typed jobs. |
| [Callbacks](../packages/vela/bootstrap/callbackcheck.vel) | Check parameter types, reserved names, ABI word limits and return ownership in diagnostic order. |
| [Buffers](../packages/vela/bootstrap/buffercheck.vel) | Check fresh bindings, fresh allocations, explicit moves and ownership of returned storage. |
| [Byte views](../packages/vela/bootstrap/views.vel) | Check the argument list, mutability and shared owner of each view before the host emits its range checks. |
| [Statement flow](../packages/vela/bootstrap/flow.vel) | Resolve record field names, types and destination offsets, including nested fields. Plan bindings, value and indexed assignments, moves, loop elements, collection updates and typed returns. Select which return words need a retain before scope cleanup. Check constructors for buffers, collections, sockets and reactors against the local scope and storage limit. |
| [Reference transfers](../packages/vela/bootstrap/ownership.vel) | Plan assignment, temporary reuse, retains, releases, moves and iteration loans. Select cleanup calls, operands and vector strides on each exit. |
| [Adjacent instructions](../packages/vela/bootstrap/peepholes.vel) | Plan integer multiply-adds, binary64 scale-add guards, conditional increments, copies of selected values and masked arithmetic reductions. |
| [Branch selection](../packages/vela/bootstrap/branches.vel) | Plan conditional selects for short, side-effect-free branches while keeping the arms independent. |
| [Integer folding](../packages/vela/bootstrap/integers.vel) | Evaluate 23 operations on constant words. Classify, reverse and invert comparisons. |
| [JSON quoting](../packages/vela/bootstrap/quote.vel) | Escape strings in compiler diagnostics and symbol maps with bounded output writes. |
| [Source positions](../packages/vela/bootstrap/position.vel) | Compute one-based lines and Unicode scalar columns for diagnostics and symbol maps. |
| [Numeric rules](../packages/vela/bootstrap/numbers.vel) | Check signed literal ranges, casts, unary and binary operator rules and division guards. |
| [Small calls](../packages/vela/bootstrap/inline.vel) | Inspect source expressions for pure arithmetic and guarded returns, preserve short-circuit semantics and report why a call stays. Decide when to inline byte helpers and recursive calls within the instruction budget. |
| [Layout](../packages/vela/bootstrap/layout.vel) | Check flat and nested record fields and native parameters, compute ABI widths and identify which words need reference management. |
| [Temporary text](../packages/vela/bootstrap/text_slots.vel) | Check uses and escapes, assign bounded stack storage and decide when a release can be removed. |
| [Live intervals](../packages/vela/bootstrap/liveness.vel) | Resolve branch targets as labels appear, extend live intervals at loop back edges and order intervals by start position. |
| [Arithmetic forms](../packages/vela/bootstrap/alu.vel) | Select ARM64 shifts, masks, powers of two, signed division bias and immediate forms with a register fallback. |
| [Floating-point instructions](../packages/vela/bootstrap/floating.vel) | Emit scalar and paired floating-point math, comparisons, conversions, square root and population count. |
| [Integer instructions](../packages/vela/bootstrap/arithmetic.vel) | Emit scalar copies, integer arithmetic and multiply-add instructions. |
| [Conditions](../packages/vela/bootstrap/conditions.vel) | Emit comparisons, conditional selects, branches and guards. |
| [Memory operations](../packages/vela/bootstrap/memory.vel) | Choose ARM64 addresses and write scalar loads, stores, spills and buffer clears. |
| [Immediate emission](../packages/vela/bootstrap/immediates.vel) | Write ARM64 integer constants as bounded sequences of mov, movn, movz and movk instructions. |
| [Registers](../packages/vela/bootstrap/registers.vel) | Assign integer and floating-point registers and reuse spill slots across live intervals. |
| [Stack frames](../packages/vela/bootstrap/frames.vel) | Lay out spills and local storage, locate stack arguments and write ARM64 function prologues and epilogues. |
| [Literal data](../packages/vela/bootstrap/data.vel) | Write assembly byte directives for string literals and diagnostics in batches of up to 192 bytes. |
| [Collection loops](../packages/vela/bootstrap/collection_loops.vel) | Recognize vector fills, drains and bounded byte appends, dictionary copies and indexed word sums. Leave the loop intact when a bound changes or a byte could overflow. |
| [Bulk loops](../packages/vela/bootstrap/bulk_loops.vel) | Select whole-buffer reductions, byte subrange sums, byte generators and pairwise word operations. Check which registers can change and match index guards to the original loads and stores. |
| [Memory loops](../packages/vela/bootstrap/memory_loops.vel) | Recognize conditional byte counts and calculate two or four steps of a wrapping multiply-add recurrence with ordered memory effects. |
| [Affine loops](../packages/vela/bootstrap/affine.vel) | Recognize affine operations and calculate the effect of 64 iterations on up to three state registers. |
| [Periodic loops](../packages/vela/bootstrap/periodic.vel) | Trace index dependencies through a pure integer loop and compute the power-of-two period of a masked term. Reject a term that reads the running sum. Check whether a pure write loop can skip stores that a later iteration overwrites. |
| [Loop scheduler](../packages/vela/bootstrap/schedule.vel) | Order register-resident floating-point operations by dependency rank. |

### From a command to a standalone program

The driver passes the argument bytes and host architecture to Vela. The resulting plan distinguishes a freestanding build from an assembly listing without the runtime. Only a freestanding build or an explicit native link permits external declarations. An explicit Linux target selects ARM64 even on an x86-64 host.

After lowering, Rust resolves emitted symbol names and records the graph as offsets into two arrays of names and edges. Vela selects the roots and marks each function once as it enters a queue. Direct calls, calls with multiple return words and callback addresses all contribute edges. The host retains functions in declaration order. WebAssembly starts from every top-level export. A native adapter can also call functions outside the bundled HTTP module.

The ARM64 managed runtime selector then reads function definitions, calls and buffer pushes. It requires both an HTTP definition and a managed operation. A call to an unsupported runtime service selects the ordinary runtime, even when it appears after a supported helper. The host still writes platform assembly and invokes the linker.

### Checking loops before replacing them

The Rust host encodes each operation as five words, including flags to distinguish registers from literals. Vela checks every dependency that permits a replacement. A word reduction may include a population count. A byte subrange sum requires a separate bound check on the nonempty path. Its accumulator cannot be the address or either of the bounds. A pairwise word operation checks all three buffer lengths and keeps the original scalar loop for short buffers. That path preserves any stores before a fault.

For a loop that repeatedly writes through a masked index, Vela checks that the mask fits the allocation and that the body has no intervening reads or extra observable effects. The span of low bits selected by the mask determines a repeating address sequence. Only its last full period needs to run. The original loop remains when the period cannot be represented or any proof fails.

### Following a failed result

A `?` can read a number from one function and return a failed record from another. The Vela planner tests the input error before any cleanup. On failure it retains the error, releases temporary values and requests scope cleanup. It fills the destination record with zeros and empty managed values, then returns the saved error. In `main` the same path reports the error and exits. The Rust host allocates registers and emits those instructions. The bootstrap test compares all 510 valid field masks across widths one through eight, including short output buffers.

### The shared syntax tree

[tree.rs](../packages/vela/src/tree.rs) stores a file's expressions and statements in one array of 64-bit words, five per node. The Rust seed and the Vela parser write the same layout, and there is no second tree to convert to. A node refers to a name by its offset in the source. Only decoded strings and qualified names are copied to a separate text buffer, where all calls of the same function share one copy of its name. Lowering, the loader and `map` read the nodes through small Rust views. Vela modules read the array directly as a borrowed `u64[]`. [Name resolution](../packages/vela/src/names.rs) then puts the value of each constant and enum case into the same nodes, before anything checks their types.

A file needs at most two nodes per token plus the reserved first one, so the host reserves the buffers once and Vela never has to grow them. A tree that does not fit is an internal error, never a diagnostic about the program.

A length takes 31 bits and an offset 32. The loader therefore refuses a source file of 2 GiB or more before either parser runs. It also refuses a file whose qualified call names and string constants exceed 4 GiB together, which takes millions of different functions in a module with a very long name. Both report `source_limit`.

### What Vela decides about an expression

The loader qualifies function calls with the module name. A callback parameter can hide a function in its own module. Vela checks the whole module prefix, including the final dot, before choosing that callback. In a function with a parameter named `call`, a call to `lib.call()` still uses the imported signature when the current module is `app`. The host continues to check borrowed callback arguments.

Before the host emits an expression, Vela walks it in evaluation order. It reads ordinary function signatures from a shared table, checks arguments in order and follows chains of record fields to a scalar. It also checks indexed reads, result fields, numeric conversions, bit casts, `sqrt` and `popcount`. It returns an error, a folded constant, a type or the first node that needs the host. The Vela call planner checks each argument against the live scope, including buffer loans and callback parameters. Rust evaluates the argument expressions in source order, emits calls and checks that emitted types agree with Vela.

The expression walk and the emitter share a Vela plan for dictionary reads. The walk checks both argument markers and requires a named dictionary before looking up its storage. The plan selects a string key for `hasKey` on a `dict` and a numeric key on a `wordMap`. Only a `dict` supports `keyAt` and `valueAt`.

Vela checks writable outputs for `internKey`, `jsonFields`, `jsonEvents`, `jsonRows` and `jsonNumericRows`. When each output is reached, it checks the `mut` marker, looks up the name and verifies the storage type and write access. For example, `jsonRows` needs a mutable `dict` followed by a mutable `u64[]`. The same check runs for standalone calls and calls within expressions. Rust passes the dictionary pointer or the buffer address and length to the runtime.

The Vela checker also resolves `pop(mut items)` and `joinText(strings, separator)`. It checks for a named vector and the required argument markers before looking up the binding. For a pop it verifies write access, checks the argument count and chooses a byte, word or string result. A join borrows a string vector and checks the separator as a string. The host still emits the runtime calls and registers temporary strings for cleanup.

For `push`, `clear` and `sort`, Vela checks the mutation marker, receiver and arity in diagnostic order. It selects byte, word or string handling. Rust reports failed lookups, checks the value being appended and emits the updates, including byte range checks.

The expression walk and the emitter use the same Vela function to choose the one- or two-path form of `files` and the operation for `sqlite.exec`, `sqlite.query`, `sqlite.batch` and `sqlite.scan`. The walk checks the argument count first, then each `mut` marker immediately before its string argument. Rust still pads unused SQLite bindings, emits the selected native call and resolves other overloads. The seed makes the same choices independently in Rust.

The host mirrors the names in scope as words. Each live name has one entry, which a move or a loan updates in place. A hash table in front of the entries leads to a name directly, so reading a name takes the same time however many others are alive.

In the general compiler, the Rust host opens files, loads link manifests and modules, owns the buffers and diagnostic messages and builds the intermediate representation. Vela checks moves and iteration loans. For each scope exit and temporary cleanup, it chooses the runtime call, source slot and optional vector stride for each live owner in reverse order. Only a transferred heap buffer skips its matching free. An error propagated by `?` releases temporaries without changing the state of the success path. Rust maintains live bindings, translates each call record into an instruction and handles most rewrites and much of ARM64 emission. Building a fresh host still requires Rust. Native services use C and assembly.

## How the back end works

The source inliner reads the syntax tree to recognize pure expressions. For example, it rejects a branch that divides by a variable because evaluating both arms could trigger a trap. The later inliner passes one tag per instruction it can safely copy. Vela decides whether to inline the call and how much budget remains. Rust copies instructions and remaps registers and labels. Unsupported operations keep their ordinary calls.

For a short conditional, the host describes the operations on each path. Vela resolves reads against earlier writes in the same arm and plans the selections before updating any destination. Checks, effects or more than 15 writes keep the original branches. A separate interpreter tests the plans against the original conditional.

For adjacent floating-point multiplication and addition, Vela checks the product’s use count, selects the other operand and computes the exponent interval where scaling is exact. Both native backends use this plan. A [differential probe](../packages/vela/bootstrap/branches_probe.rs) checks every binary64 scale exponent, both operand orders, shared products and invalid scales.

The [peephole planner](../packages/vela/bootstrap/peepholes.vel) also checks adjacent integer instructions. Combining a multiply with an add requires a single use of the product. A conditional increment followed by a conditional copy must preserve the comparison inputs and the copied value. When a branch guards a reduction, Vela checks temporary lifetimes and rejects a prefix that could trap before selecting the identity operands. The host applies the approved plan to typed instructions. The bootstrap compares these decisions with the seed on both accepted and rejected cases.

For a loop to qualify for batching, its body must contain at most 20 instructions using only copies, addition, subtraction and multiplication by a constant. The Vela planner composes those operations by squaring a small matrix six times. Arithmetic wraps at 64 bits. The host emits the 64-step loop and retains the original operations for the tail. A rejected plan leaves the scalar loop intact.

The [memory loop planner](../packages/vela/bootstrap/memory_loops.vel) checks whether an induction variable can advance several times from the same starting value. It rejects a body that uses the intermediate product again or writes to the state or index. Rust emits every guard, read and write in the original order and retains the scalar tail. A second plan recognizes a checked byte traversal with a conditional increment. It requires a separate counter and byte-sized constants, and reverses the branch condition because a taken branch skips the increment.

The host packs each instruction’s register operands and effects into a word stream. Vela extends live ranges across loop branches, groups them by start position with stable register order, and checks for calls in each range. It then assigns registers and reusable spill slots while respecting registers reserved for vector pairs. Vela computes the frame size and the host rejects oversized frames. The assembly checks exercise leaf and non-leaf functions with up to 2,048 argument words. The scheduler uses three loop trips to rank dependencies. It emits one permutation of the original operations, retaining register hazards and divisor checks. The host rejects malformed permutations and keeps the original order.

Bootstrap compares the complete register assignments and scheduled output against the seed on synthetic programs, including spill limits, overlapping lifetimes, repeated operands and 512-instruction loops. A separate probe compares the resulting inlined instructions at both sides of the budget and size limits.

For local formatting expressions, the host classifies uses and Vela determines whether every use stays local. A reassignment, unknown prefix size, escaping reference or exhausted stack budget keeps the ordinary heap path. A join that might outgrow its slot retains the release for its heap fallback.

The main compiler still performs the full checking pass for `check`, including closure bodies and ownership cleanup. It skips optimization after those checks. Code generation and `map` retain the original pass sequence. Darwin indexes the sorted list of runtime symbols once per process.

Each project load remembers completed imports from its own root. Unfinished imports still go through canonical path resolution for cycle and alias diagnostics. Nested blocks keep one binding table and discard only names declared inside the block. The ownership checks still reject moving an outer buffer from a nested block.

The bootstrap assembles independent modules in groups of up to four and verifies the same files that were linked. On macOS, the four C runtime variants build in separate processes. The launcher waits for every variant before linking and publishes a driver only on success.

## How to change the parser

Keep the seed grammar and stage 1 aligned. For example, `a - b - c` groups as `(a - b) - c`. Both parsers limit expression recursion and tree height to 64 and statement depth to 48. A newline before an operator ends an ordinary expression. Inside parentheses that same expression can continue across lines.

The Vela modules borrow slices for one synchronous call and keep nothing afterwards. Input text, including embedded NUL test cases, uses explicit lengths. When Vela stops, it returns a problem number, a token and up to one detail. The [bridge](../packages/vela/src/parse/bootstrap.rs) turns them into the seed's message.

1. Add valid and malformed cases to the relevant `*_cases.py` file in [bootstrap](../packages/vela/bootstrap/). Include a boundary case and check the failing position.
2. Run `VELA_DRIVER=legacy ./vela bootstrap`. The two parser hosts compare unreduced syntax trees, every node word and diagnostic codes, text and byte offsets. A tree with an unreachable or shared node fails. Separate checks cover scanner lengths, parser buffers, call names, expression types, integer operations, JSON output capacity and command-line diagnostics. Small projects with imports have a written expectation each, since both hosts share the loader. The last check compiles programs of two sizes and fails if the time grows much faster than the program.
3. The [builder](../packages/vela/bootstrap/rebuild.py) compares stage 1 output for every module with the seed before linking stage 2. Stage 2 must regenerate the same assembly again. All three compilers must agree on Islands, Expenses, Tokens and the 41-workload program. [Module assembly](../packages/vela/bootstrap/modules.py) keeps ELF runtime helpers private to each object on Linux.
4. Run `VELA_STAGE=2 ./vela test`. On macOS or native Linux x86-64, use `VELA_STAGE=2 ./vela verify --json .build/stage2.json` for the strict CPU comparison. Choose a fresh report path each time.

Runtime comparisons measure the generated programs. They say nothing about how quickly the compiler itself parses a project.

To compare any two compilers, run [`tools/compare_compilers.py`](../tools/compare_compilers.py) with both executables. It takes the exit status, output and errors of `check --json`, `map --json`, `asm`, `explain --json` and `fix` from every program in the checkout and about 26,000 generated or malformed ones. Use it with a copy of the previous compiler after changing the parser or lowering. For only the programs in the checkout, run `VELA_STAGE=2 python3 -B packages/vela/tests/bootstrap_programs.py`. Some HTTP and Web files depend on generated context and fail when compiled alone. The comparison checks the rejection, including its source location.

The [shared tree measurements](../bench/results/v0.7-tree/README.md) show what both compilers cost before and after the change. The [compiler comparison](../bench/results/v0.6-bootstrap/README.md) includes assembly hashes, both strict CPU comparisons and the elapsed results for all 41 workloads.

## When the compiler is self-hosting

A module count cannot tell us how close we are. The end-to-end test is to start with a trusted Vela binary, build the compiler from its Vela sources, then use that build to compile the same sources again. The two builds must produce equivalent code and diagnostics and pass the same tests with no Rust or C compiler installed. An independent reference compiler can remain available for differential testing.

The runtime has its own test. Inspect the objects and imports of an ordinary hosted program using strings, buffers, errors, files and sockets. Record which functionality still depends on the C runtime or system libraries. The self-hosted Linux subset rebuilds itself and runs hosted HTTP programs without those dependencies on ARM64 and x86-64. The Linux freestanding target also produces standalone applications.

## Where to move more code

| Area | Next independent change | Reference to keep |
| --- | --- | --- |
| [Expression types](../packages/vela/src/lower/expr_walk.rs) | Move the remaining overloaded native calls and callback expression handling into the expression walk. | Keep the first error in evaluation order and the seed's messages. |
| [Statements](../packages/vela/src/lower/statements.rs) | Move operand lowering and remaining assignment diagnostics into Vela. | Compare every diagnostic with the Rust seed. |
| [Lowering](../packages/vela/src/lower/) | Track borrows and moves across control-flow joins and construct the final cleanup instructions in Vela. | Retain move, borrow and cleanup checks on each exit. |
| [Optimization](../packages/vela/src/opt/) | Move another bounded loop transformation into Vela, keeping a scalar fallback. | Compare against the unoptimized program and the C reference. |
| [JSON](../packages/vela-json/) | Move decoded string escape handling into a checked byte writer. | Compare valid UTF-8, surrogate pairs, invalid input and short output buffers. |

Keep host file and socket handles, database handles, native linking and platform-specific assembly behind small adapters. Preserve the independent test implementations while moving application logic into Vela. The [language roadmap](roadmap.md) tracks what HTTP and Web still need from the compiler.
