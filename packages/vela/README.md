# Compiler and runtime

Run all commands from the workspace root. The [launcher](../../vela) builds the standalone [compiler](bootstrap/core/compiler.vel) and [package loader](bootstrap/core/bundle.vel) in Vela. Linux ARM64 and x86-64 use a native Vela assembler and linker. Apple Silicon uses the [Darwin bootstrap](../../tools/darwin/bootstrap.py), the system assembler and linker, and Python. These paths do not invoke Rust. See [driver selection](../../docs/linux.md#on-a-linux-host) and [bootstrap](../../docs/bootstrap.md).

## Reference compiler

[The Vela host](bootstrap/reference/host.vel) compiles the 45 reference modules with the native compiler and linker. Run `VELA_DRIVER=reference ./vela bootstrap` and `VELA_DRIVER=reference ./vela test` to reproduce the stages and check their behavior. The [Vela WebAssembly backend](bootstrap/wasm/main.vel) and [recovery pass](bootstrap/recovery/recover.vel) build on demand.

## Legacy compiler

The legacy path builds [the Rust driver](src/main.rs) and the target scanner. Apple Silicon uses Apple Clang to assemble and link the program. The [Linux reference launcher](../../tools/linux/driver.sh) uses GCC on ARM64 and x86-64. Select it with `VELA_DRIVER=legacy`.

```sh
./vela check examples/islands/main.vel --json
./vela run examples/islands/main.vel
VELA_DRIVER=legacy python3 packages/vela/tests/containers.py
```

[Parsing](src/parse/) and [module resolution](src/project.rs) produce the checked [representation](src/ir.rs) through [type and ownership checking](src/lower/). After [optimization](src/opt/), the [ARM64 backend](src/arm/) emits assembly directly and the [Linux x86-64 backend](src/x86.rs) passes generated GNU C to GCC. [Native helpers](src/runtime/) share a private [string and result layout](src/vela.h).

The loader embeds HTTP, JSON, UI and scan modules as Vela source. [The runtime build](src/core.c) supplies the remaining native services, including SQLite when selected. Changes in those packages rebuild the compiler. See [the workspace map](../README.md) for their entry points. The compiler does not import applications.

For macOS, the launcher embeds each runtime variant as both assembly and an assembled object. Ordinary `build` and `run` link the object separately, allowing the linker to discard unreachable C helpers. This costs an extra assembly step for each variant when rebuilding the compiler. The `asm` command and explicit `--native` builds keep the runtime in the same assembly unit so adapter authors can still link that output directly. Hosted Linux uses its target-specific runtime. The [freestanding target](../../docs/freestanding.md) links the Vela program directly with the [kernel entry and syscall adapters](src/freestanding.s). Use `asm --no-runtime FILE` for the application assembly alone.

For a standalone [WebAssembly library](../../docs/wasm.md), the [Wasm backend](src/wasm.rs) emits a binary directly from checked scalar functions. Run `python3 -B packages/vela/tests/wasm.py` with Node.js installed to exercise the exported functions and traps.

## Bootstrap compiler

On Linux, `./vela bootstrap-core` rebuilds the native Vela compiler, package loader and linker from a pinned seed. Run `./vela test --self-hosted` to test them with the reference driver disabled. For the ARM64 reference path, `./vela bootstrap-link` prepares the [Vela assembler and linker](native/main.vel). The [standalone front end](bootstrap/native/main.vel) and [self-compiling subset](bootstrap/core/compiler.vel) can run without the regular Rust host once prepared. See the [rebuild and test commands](../../docs/bootstrap.md#rebuild-the-small-compiler) for their current limits.

Run `VELA_DRIVER=reference ./vela bootstrap` to build and verify the [45 compiler modules written in Vela](bootstrap/). Use `VELA_STAGE=2 ./vela check examples/islands/main.vel --json` to select the compiler whose Vela modules were rebuilt by stage 1. Both stages link the same Rust host. After the initial bootstrap, `VELA_DRIVER=reference ./vela rebuild` can reuse the checked host and stage 2 to build `.build/vela-rebuilt` without invoking `rustc`. The [bootstrap guide](../../docs/bootstrap.md) maps each module and explains how to compare syntax trees, diagnostics, integer results and assembly with the seed.

## Async handlers

The [reactor](../../docs/async.md) drives named callbacks for sockets, worker channels, process exits and timers. [Network lowering](src/lower/network.rs) checks signatures and [the poll loop](src/runtime/net_reactor.c) owns each task’s descriptor and state. Use [background jobs](../../docs/jobs.md) for blocking providers. Run `python3 packages/vela/tests/reactor.py` and `python3 packages/vela/tests/jobs.py` for ownership, cancellation and loopback integration tests.

## Validating UTF-8

The [validator](src/runtime/utf8.c) uses shared lookup tables to classify adjacent bytes. ARM64 uses NEON. On [Linux x86-64](src/runtime/x86_utf8.c), native AVX2 and AVX-512BW builds process 32 and 64 bytes at a time respectively. Short inputs take a scalar path on those builds. Older x86-64 CPUs use the original 16-byte logic through SIMDe. All paths check pending continuations when switching to ASCII. Text rejects NUL while raw UTF-8 permits it.

The [independent scalar decoder](tests/utf8_reference.c) checks both modes on all strings through three bytes, four-byte lead and continuation combinations, protected page boundaries, transitions across vector groups and mutations of mixed text up to 16 KiB.

Run this additional check from the workspace root. On ARM64 use `-mcpu=native` in place of `-march=native`. To check the baseline instructions, use `-march=armv8-a` on ARM64 or `-march=x86-64` on Linux x86-64.

```sh
mkdir -p .build
cc -std=c11 -O3 -march=native packages/vela/tests/utf8_reference.c -o .build/utf8-reference
.build/utf8-reference
```

## Scanning text and bytes

See [binary data](../../docs/bytes.md) for owned byte returns, hex, unsigned decimal spans, byte search and line lengths.

```vela
import scan

fn main() {
    line = "Pico -24 m"
    amount = scan.integer(line, 5)
    if amount.end == 5 { fail("expected a signed integer") }
    print(amount.value)
    print(scan.words(line))
}
```

- `scan.integer(text, offset)` reads an optional sign followed by one or more ASCII decimal digits. The returned `scan.Integer` has an `i64` value and the byte offset `end` just after the digits. Check that `end` advanced before using the value. No digits, an invalid offset or overflow returns zero with `end` unchanged. The function consumes no whitespace. Check `end == text.len` as well when the number must fill the remaining text.
- `scan.words(text)` counts runs separated by ASCII space or bytes 9–13. Non-ASCII whitespace stays inside a word. See [textstat](https://github.com/xcrap/vela-textstat/blob/main/main.vel) and [ledger](https://github.com/xcrap/vela-ledger/blob/main/main.vel).
- `scan.utf8(buffer, start, stop)` checks a borrowed `u8[]` range, excluding `stop`. It returns false for invalid UTF-8, reversed ranges and out-of-bounds endpoints. The empty range is valid. Raw UTF-8 allows U+0000. Vela strings still reject embedded NUL.

[Native scans](src/runtime/scan.c) avoid allocating substrings. The [ARM64 emitter](src/arm/bytes.rs) counts matching bytes in eligible read-only loops using four 16-byte vectors at a time. Remaining vectors and individual bytes use shorter loops. Run `python3 packages/vela/tests/scanning.py` for overflow, UTF-8, borrow and vector boundary tests.

## Numeric loops

For a simple `out[i] = a[i] & b[i]` loop from zero, the compiler checks all three lengths before using [SIMD operations](src/runtime/word_ops.c) on eight words at a time. This also covers OR, XOR, wrapping addition and subtraction. A partial block or a write that can affect later reads uses forward scalar operations. The output is fully materialized.

For fixed-width rows such as `j = i * 4`, the [loop optimizer](src/opt/word_loops.rs) requires every field offset to be smaller than the stride. It checks `stop <= words.len / stride` before using a moving pointer and fixed offsets. Within a row, operations retain their original data dependencies. Empty ranges do no work. Short buffers or unsupported expressions keep the normal per-access guards and original trap order.

When the entire body of an outer loop repeatedly updates independent integer rows, the [packed emitter](src/arm/packed_rows.rs) can keep two records in registers through all repetitions. It requires a complete even range, no scalar state crossing rows, and a private, nontrapping body that writes back each field. A combined test can bypass a suffix of conditional updates when every lane already satisfies every skip condition. The ordinary checked traversal handles odd counts, short buffers and unsupported operations.

Within unrolled numeric loops, the [floating-point pass](src/opt/pairs.rs) pairs adjacent stores and their independent binary64 expression trees. It preserves operand order, rounding and the order of reads and writes to each address. The scalar path remains when a guard intervenes, addresses may alias or the vector register budget is exceeded.

Run `python3 packages/vela/tests/word_loops.py` for unaligned and overlapping buffers, overflow, tails, floating-point results and fallback behavior.

## Binary data checks

The [varint and byte copy tests](tests/wire.py) exercise the public API through the compiler. To compare the [runtime](src/runtime/varint.c) with an independent scalar implementation, run these commands from the repository root on Apple Silicon.

```sh
mkdir -p .build
clang -std=c11 -O2 -Wall -Wextra -Werror -mcpu=native -fsanitize=address,undefined -fno-sanitize-recover=all packages/vela/tests/varint_reference.c -o .build/varint-reference
.build/varint-reference
```
