# GNU/Linux

Vela builds and runs natively on Linux ARM64 and x86-64. Both targets are experimental. [Continuous integration](https://github.com/xcrap/vela/actions/workflows/self-hosted.yml) rebuilds the compiler and runs tests on each architecture. Ordinary programs use direct Linux system calls and produce static executables.

Native library support differs by architecture. On x86-64, SQLite and explicit native links use a bridge that requires Python and GNU binutils. On ARM64 they still require the legacy driver. Apple Silicon can cross-compile for Linux ARM64.

Use the [installer](../README.md#install-vela-and-run-your-first-program) to run `vela` in your own projects. Run the following `./vela` commands from a [full checkout](../README.md#manual-download-or-full-checkout). See [Freestanding Linux ARM64](freestanding.md) for the standalone target and kernel API.

## On a Linux host

The [launcher](../tools/linux/selfhost.sh) selects the [standalone Vela toolchain](bootstrap.md#rebuild-the-small-compiler) on both Linux ARM64 and x86-64. Ordinary programs and HTTP projects build for the current host. SQLite calls and external declarations can be checked without an installed library. On x86-64 a reachable SQLite import selects the standalone SQLite bridge. User-provided native links require an explicit [`--native` manifest](native.md). On ARM64 both kinds of links still require `VELA_DRIVER=legacy`.

| To select | Command or setting |
| --- | --- |
| The host's self-hosted tools | Place `--self-hosted` immediately after the source for `build`, `run`, `check`, `asm`, `brief` or `map`. |
| A standalone application | Put `--no-foreign` immediately after the source for `build` or `run`. With default settings this selects the self-hosted tools. |
| A native x86-64 executable | On Linux x86-64 use `./vela build FILE.vel --target x86_64-linux-gnu -o OUT` or `./vela run FILE.vel --target x86_64-linux-gnu`. |
| A hosted ARM64 executable | Use `./vela build FILE.vel --target aarch64-linux-gnu -o OUT` without a sysroot or native link. On x86-64 the self-hosted ARM64 tools require `qemu-aarch64`. |
| Self-hosted commands only | Set `VELA_DRIVER=self-hosted` to reject commands that require the reference driver. |
| Reference stages | Use `VELA_DRIVER=reference` or `VELA_STAGE=1` or `2`. |
| [Legacy driver](#legacy-toolchain) | Set `VELA_DRIVER=legacy` explicitly. |

The self-hosted compiler has its own type and ownership checks. Unsupported operations fail without an automatic retry. For a local `import NAME` the loader looks beside the entry file for `NAME.vel`. Only a missing sibling allows a search for `packages/NAME/NAME.vel` under that same root. Packages can import other packages or siblings. The standalone loader rejects links in these dependency paths, nonregular files, invalid text, duplicate imports and cycles.

Both Linux hosts can [cross-build a freestanding ARM64 executable](freestanding.md) with the Vela tools. Explicit sysroots, ARM64 native library links and the GNU linker override still use the legacy driver. Run `./vela bootstrap` for the standalone compiler and `VELA_DRIVER=reference ./vela bootstrap` for the reference stages.

### Self-hosted tools

A fresh checkout contains a pinned compiler and linker seed for each host. Use a POSIX shell, GNU coreutils (including `sha256sum`), `grep` and `flock`. Vela supplies the assembler and linker for native builds. On Linux x86-64, install `qemu-aarch64` (Debian package `qemu-user`) only to run ARM64 tools and applications. Set `VELA_REFERENCE_ARM64=1` to select the ARM64 path on an x86-64 host, including for `bootstrap-core` and `test --self-hosted`.

For trusted native links on x86-64, also provide Python 3.9 or newer and GNU binutils. The [SQLite adapter](../packages/vela-sqlite/src/linux-x86_64.s) uses the system SQLite runtime (Debian `libsqlite3-0`) and glibc. No SQLite headers or C compiler are needed. A manifest with explicit `.c` input requires `cc`. Use `--no-foreign` to refuse both kinds of links.

The compiler emits a common ARM64 assembly listing. The [x86-64 linker](../packages/vela/native/x86link.vel) translates those instructions and [Linux calls](../packages/vela/native/x86linux.vel) into x86-64 machine code at build time. The executable runs directly on the CPU. Use `readelf -h` to identify the final target and `objdump -d` to inspect native instructions. The self-hosted `asm` command shows the compiler's input to the linker on both hosts.

On x86-64, the linker keeps common values in integer and SSE2 registers and synchronizes them at syscall and native-adapter boundaries. Short byte searches use SSE2 to compare the first and last byte at 16 positions before checking possible matches. Longer needles retain the linear search in Vela. UTF-8 validation selects AVX2 or AVX-512BW only if both the CPU and the operating system support the necessary vector state. Short ranges and other hosts run the scalar validator.

Use `check --json` for the first error, `brief` for a file and its direct imports, or `map` for declarations and references. Text briefs support `--module NAME` or `--symbol NAME`. Add `--entry FILE` to resolve the file in its project. Use `--module NAME --offset N --limit BYTES --json` to page through one module. On a project map, `--limit N` budgets N bytes for module and symbol entries, including only whole modules. For a single `--symbol NAME` report, specifying a limit caps each relationship list at 400 entries and reports totals for truncated lists. The Vela reference compiler recovers additional entry-file errors and suggests edits. The legacy driver retains the older full inspection interface.

```sh
./vela check examples/islands/main.vel --self-hosted --json
./vela map examples/islands/main.vel --self-hosted --json --limit 8192
./vela map examples/islands/main.vel --self-hosted --json --symbol main
```

Run `./vela test` or `./vela test --self-hosted` for standalone compiler, runtime, hosted HTTP and Linux endurance tests. This suite needs Python and ELF inspection tools and prevents use of the reference driver. With OpenSSL installed it also checks fragmented TLS 1.3 handshakes and session resumption. Add `aioquic` and `pylsqpack` to exercise buffered and streaming HTTP/3 request trailers and [sustained duplex HTTP/3](#verify-an-ordinary-hosted-http-build).

Use `./vela bootstrap-link` to rebuild the Linux ARM64 linker with Vela. The bootstrap compares two successive linker builds before installing `.build/vela-link`. To use it explicitly, set `VELA_LINKER` to the absolute path of this trusted executable when building or running a Linux ARM64 program. This selects ARM64 even on x86-64 and requires `qemu-aarch64` there. See the [standalone parser](bootstrap.md#run-the-standalone-parser) for an example.

### Reference compiler

`VELA_DRIVER=reference ./vela bootstrap` builds the [Vela reference host](bootstrap.md#choose-a-compiler) from the standalone tools and compares three generations. `VELA_DRIVER=reference ./vela test` checks it in a fresh directory using only the Vela tools for compilation and linking. The Python test harness also exercises diagnostic recovery and WebAssembly. Node.js enables engine assertions.

### Legacy toolchain

The following instructions concern the historical toolchain. Set `VELA_DRIVER=legacy` for these operations. The default launcher reports unsupported commands directly.

Start with a current Rust compiler, GCC (`cc`), glibc development headers and GNU binutils. The [Linux launcher](../tools/linux/driver.sh) builds the assembler scanner and Rust driver in `.build/vela-linux` on first use. The legacy compiler links Vela’s C runtime on x86-64. On ARM64 it selects a runtime from the operations in the program. Use Python 3.9 or later for Web, testing, [legacy compiler bootstrap](bootstrap.md#choose-a-compiler) and agent tools. The networking runtime uses system sockets directly.

### Native x86-64

For the x86-64 legacy compiler, install the [SIMDe](https://github.com/simd-everywhere/simde) headers for the vectorized byte and text routines. Debian's package is `libsimde-dev`. Use `libsqlite3-dev` for SQLite programs. This port was tested with GCC 14, SIMDe 0.8.2 and SQLite 3.46.1. On a user-local install set `CPATH` and `LIBRARY_PATH` to the include and library directories before running the launcher.

```sh
./vela --version
./vela run examples/islands/main.vel
./vela run examples/native/main.vel --native examples/native/vela.link
VELA_DRIVER=legacy ./vela bootstrap
VELA_STAGE=2 ./vela run examples/closures.vel
VELA_DRIVER=legacy ./vela test
```

The [x86-64 backend](../packages/vela/src/x86.rs) lowers checked Vela instructions to a private GNU C translation unit. GCC produces System V assembly with `-O3 -march=native` and floating-point contraction disabled. Build on a machine with the CPU features you intend to use. The compiler caches the hosted runtime object in `.build/` using the preprocessed source and compiler settings. An ordinary program runs as an ELF executable without a Vela interpreter.

With this compiler, `./vela asm` exports user functions as `vx_user.NAME` and the program entry as `vx_linux_entry`. A buffer uses two words. Each scalar, including a binary64 bit pattern, uses one integer word. Multiple results use a struct of words, so System V returns one or two words in registers and larger results in caller-provided memory. Use `build` or `run` for the runtime, process arguments and native adapters.

The backend can keep floating-point temporaries in floating-point registers until a use requires their raw bits. It narrows unsigned division and remainder only when both inputs fit in 32 bits. The source-level zero check still runs first. For a conditional reduction, the backend can use one shared mask for a zero addend and a unit multiplier when the two selections test the same unchanged predicate. This preserves wrapping arithmetic and avoids a data-dependent branch in the tested GCC build.

The x86-64 backend uses byte and word adds when a single-use sum immediately wraps at 8 or 16 bits. A parity test can also reuse the carry from a one-bit right shift when the even branch needs that same shift. Shared intermediates and other masks retain the original arithmetic.

Both native backends recognize multiplication by a positive power of two followed by addition. A runtime exponent check normally limits fusion to exact products with normal inputs and outputs. The x86-64 backend can instead check the original integer in an expression such as `(f64(sample) - level) * 0.125 + level`. A nonzero converted integer has no distinct binary64 neighbor closer than 2⁻⁵³. Scaling the difference by a binary power between 2⁻⁹⁶⁹ and ½ therefore preserves every finite product exactly. Zero samples take the separate operations to preserve subnormal rounding. Shared products also keep both operations.

On x86-64, word sums use independent vector accumulators when AVX2 or AVX-512 is available. Hex encoding processes complete 32- or 64-byte blocks before the tail. CPUs with AVX-512 VBMI2, VL and BW can validate and parse up to 19 decimal digits in packed groups. Longer inputs retain the overflow checks and leading-zero rules of the portable parser.

On x86-64 with AVX-512 VPOPCNTDQ, bitset reductions count bits in eight words at a time after a pairwise AND, OR or XOR. Unaligned loads read complete groups only. A scalar tail handles fewer than eight words. Other machines keep the earlier vector implementation.

In an unsigned remainder loop, the divisor can depend on the loop cursor independently of the preceding result. When both operands fit in 32 bits, the backend can divide to obtain a reciprocal while waiting for the numerator. The high word of a second multiplication gives the exact remainder. The original zero guard stays in place. Larger operands use ordinary unsigned remainder.

For counted loops that halve even values and apply `x * a + b` to odd values, the [x86-64 backend](../packages/vela/src/x86/parity.rs) can combine several steps when `a` and `b` are odd constants. A table of up to 512 bytes uses the low bits to select a multiplier, an offset and a step count. The compiler stops each group before a possible exceptional value. Short tails and values that could wrap use the original scalar operations.

Converting an `f64` to `u64` uses one bit comparison to identify nonnegative values below 2⁶³. For values in the upper half of the unsigned range, subtracting 2⁶³ is exact. The conversion restores that bit afterward. Negative values and NaNs still give zero, and positive overflow saturates at the largest unsigned word.

When a word loop combines a loaded value, the current state and a shift from the previous iteration with XOR, the backend can group the first two operands. This lets that work start before the shift finishes. The grouping preserves every load, shift and bounds check.

For repeated updates of independent rows, the [row emitter](../packages/vela/src/x86/rows.rs) can process four rows together with AVX2 or eight with AVX-512. It keeps each group in registers across iterations and applies conditional updates per lane. Partial groups, short buffers and unsupported operations use the checked loop. UTF-8 validation carries the preceding three bytes across vector boundaries and pads the ends in private storage. When SSSE3 is available, `scan.integer` can parse a short decimal token in place when eight bytes are readable and a delimiter is present. The general parser handles long numbers, incomplete reads and overflow.

The JSON reader uses SSE2 to find string delimiters and control bytes. When reading validated numeric rows it can convert up to eight unsigned digits from one word. Fractions, exponents and out-of-range values retain their validation rules.

Byte search tests two positions at each possible start with SSE2, AVX2 or AVX-512BW, then checks candidates in order. Byte equality uses the system `memcmp` after length and identity checks. For a local `text(value)` result of 17 to 20 decimal digits, the runtime formats the final 16 digits together using SSE2. Smaller integers, prefixes and owned strings use the general conversion routine.

Byte sums use sums of absolute differences against zero to widen groups of eight bytes. Hexadecimal decoding validates and packs full blocks with SSSE3, AVX2 or AVX-512BW where available. Overlapping writes into upcoming input keep the original read order. Incomplete blocks use the common decoder. An invalid digit clears the entire matching-length destination.

The x86-64 test set covers the native ABI, wrapping arithmetic, runtime checks, buffers, reference lifetimes, closures, records, typed results, socket operations, workers, jobs and WebAssembly. The [Linux benchmark guide](../bench/README.md#native-linux-x86-64) separates CPU comparisons from elapsed medians. Package-specific HTTP and Web integration remains separate from this test set.

The explicit `aarch64-linux-gnu` and `aarch64-linux-freestanding` targets and `asm --no-runtime` produce ARM64 code. For a reference cross-build on x86-64 Debian install `binutils-aarch64-linux-gnu` for assembly and linking, and `qemu-user` for execution. Programs that need the ARM64 C runtime also require `gcc-aarch64-linux-gnu` and `libc6-dev-arm64-cross`. The freestanding target can also use Clang and LLD if the cross binutils are missing.

Run `VELA_DRIVER=legacy ./vela test` for the native x86-64 reference suite. Use `./vela test --arm64` for the separate ARM64 reference checks, static and standalone ELF audits, and HTTP integration suites under QEMU. Install Python packages `h2`, `cryptography` and `aioquic` to include independent peers. The scripts also use OpenSSL and curl. To exercise only the hosted build boundary run `python3 -B packages/vela/tests/hosted_http.py`. It prepares the seed, blocks C and Rust compiler commands, builds all seven HTTP examples and checks for a loader, required libraries, unresolved symbols, relocations and writable code.

### Native ARM64

For Debian 13 install the dependencies for the features you use.

| Feature | Additional requirements |
| --- | --- |
| [Portable Web](https://github.com/xcrap/vela-web/blob/main/PORTABLE.md) with a native listener | `libsqlite3-dev` and `libllhttp-dev` |
| [HTTP](https://github.com/xcrap/vela-http/blob/main/README.md) clients, direct and concurrent servers, WebSockets and compression | No extra libraries. For HTTPS and WSS clients, configure a supported certificate or CA bundle with `http.defaultTrust` or `http.trust`. |
| Concurrent Web starter | The same SQLite and llhttp development packages as the native Web listener |
| TLS integration tests | A configured CA bundle such as `ca-certificates`, `openssl` and a `curl` CLI with HTTP/2 support, plus HTTP/3 support to exercise QUIC |

The HTTP package implements its protocols in Vela, including TLS, HTTP/2 and HTTP/3 over QUIC. The compiler supplies the ARM64 system calls. The integration tests use OpenSSL and curl as independent tools.

```sh
./vela check examples/islands/main.vel --json
./vela run examples/net/main.vel
./vela build examples/net/workers.vel -o .build/worker
.build/worker
./vela run examples/native/main.vel --native examples/native/vela.link
./vela web test packages/vela-web/example --native --workers 4
VELA_DRIVER=legacy ./vela test
```

On a native ARM64 host, the reference test command checks guarded allocations and binary data, then runs socket, worker, reactor, job, HTTP and Web tests. The Web suite checks the native parser, worker reuse and isolation, and one- and four-worker examples. Check the output for skips when optional test tools are unavailable. The complete macOS suite and CPU comparisons remain separate. The Linux `asm` command emits ELF assembly for inspection. Use `build` or `run` for the selected runtime, entry wrapper and package link flags.

## Assemble and link in Vela

For ARM64, the reference driver selects the standalone runtime from the operations reachable from `main`. This includes file discovery, home directory lookup, sorting, nested vectors, JSON, clocks and direct TCP and UDP sockets, and isolated process workers. The worker implementation retains the 16-child limit, isolated channels, accepted stream transfer, cancellation and parent-exit cleanup. Its allocator keeps up to eight private mappings per power of two from 64 bytes through 64 KiB, clearing payloads before reuse. Larger mappings go straight back to the kernel.

```sh
(
    export VELA_DRIVER=legacy VELA_REFERENCE_ARM64=1
    ./vela bootstrap-link
    ./vela run examples/islands/main.vel --no-foreign
    ./vela build packages/vela-http/examples/secure.vel --no-foreign -o .build/secure
    python3 -B packages/vela/tests/vela_link.py
)
```

Put `--no-foreign` immediately after the source for `build` or `run`. On the reference path it refuses a stale compiler, `--sysroot`, `--native` and services requiring the C runtime. It does not certify the provenance of the compiler executable. For WebAssembly, Darwin or trusted foreign adapters use the corresponding ordinary build command.

`VELA_DRIVER=legacy ./vela bootstrap-link` uses the prepared legacy compiler host and the default GNU assembler and linker once, then checks two byte-identical rebuilds using the Vela linker. Set `VELA_LINKER` to an absolute path to a trusted existing copy to skip the initial GNU link. The Vela tool accepts the compiler's assembly dialect and produces a Linux ARM64 static PIE directly. It resolves all symbol references, keeps separate read-only, executable and writable segments and emits no dynamic section. It retains all supplied runtime sections. It does not accept object libraries or native manifests. The driver reports unsupported instructions and symbols instead of falling back. On x86-64, building with this tool also needs QEMU. Once installed, the legacy launcher automatically selects this tool for managed ARM64 builds and runs. Set `VELA_LINKER=system` to request GNU binutils. The detached driver uses system tools unless you supply the absolute path explicitly. Run `./vela bootstrap-link` again after editing the assembler sources.

The [self-hosted compiler](bootstrap.md#rebuild-the-small-compiler) builds the ARM64 linker or its x86-64 counterpart from Vela sources. Run `./vela bootstrap-core` to repeat the native bootstrap. The build compares three successive generations of assembly and executable bytes for the compiler, optimizer, manifest reader, loader and linker.

## Verify an ordinary hosted HTTP build

With the pinned HTTP package, you can check the same program, inspect the generated application assembly and build the executable. Plain `check` and `asm` also accept library modules without `main`. Use `asm FILE.vel -o FILE.s` to write the assembly to a file.

```sh
./vela bootstrap-core
./vela check packages/vela-http/examples/early.vel
./vela asm packages/vela-http/examples/early.vel -o .build/early.s
./vela build packages/vela-http/examples/early.vel -o .build/early
readelf -hW -lW -dW -rW .build/early
nm -u .build/early
python3 -B packages/vela/bootstrap/core/selfhost_test.py
```

For a native self-hosted build, check that the ELF machine matches the host (x86-64 or AArch64). Expect a position-independent `DYN` file with separate code and writable data, no interpreter, no dynamic section, no relocations and no undefined symbols. The isolated test builds all seven examples without the reference driver or system compiler tools and exchanges a UTF-8 message over loopback. A reference ARM64 build linked by GNU binutils can have a dynamic section with PIE flags but no `NEEDED` entries.

On Linux with procfs, OpenSSL, `aioquic` and `pylsqpack`, run the [HTTP/3 endurance test](https://github.com/xcrap/vela-http/blob/main/tests/h3_endurance.py) separately with

```sh
VELA_DRIVER=self-hosted python3 -B packages/vela-http/tests/h3_endurance.py -v
```

By default the test sends 256 POSTs, up to 64 per connection. It holds four uploads open until all four response headers arrive, then sends bodies and trailers in reverse stream order. It checks each reply, idle descriptor and worker counts, and request and error metrics on a fresh connection. Set `VELA_HTTP3_ENDURANCE` to change the POST count (minimum 8).

The [legacy compiler](bootstrap.md#legacy-compiler) rebuilds its seed when any embedded source changes. The legacy stages share the same host. Copying an existing driver bypasses those freshness checks. Use the launcher for development. The self-hosted runtime handles timers, scheduled sockets, job providers and reusable pools with isolated worker processes. Explicit native links and SQLite can require the general C runtime. Check the resulting binary again after adding dependencies.

## Static HTTP executables

The ordinary `import http` API also builds for `aarch64-linux-freestanding`. The output contains the reachable Vela code and the compiler’s assembly runtime. Run the static checks on Linux ARM64 to build the HTTP examples, inspect each ELF file and exchange a JSON request over loopback.

```sh
python3 -B packages/vela-http/tests/static_api.py
```

On Apple Silicon, put Clang and `ld.lld` on your path. Use `--build-only` to cross-compile and inspect the examples. Copy the directory to a Linux ARM64 checkout and use `--run-only` with that directory to repeat the checks and run the pair.

```sh
./vela build packages/vela-http/examples/secure.vel --target aarch64-linux-freestanding -o .build/secure-static
python3 -B packages/vela-http/tests/static_api.py --build-only .build/http-static
```

## Concurrent Web starter

Create a [portable notebook](https://github.com/xcrap/vela-web/blob/main/PORTABLE.md#concurrent-starter) with 1 to 32 isolated application processes. The HTTP process owns the loopback listener. Each application process handles one request at a time and uses SQLite. Run the server from the app directory so it can find its templates. The last two arguments select four workers and a 5,000 ms handler timeout.

```sh
./vela web new .build/notes --concurrent
./vela web test .build/notes --workers 4
./vela web migrate .build/notes
./vela web build .build/notes -o .build/notes-server
(cd .build/notes && ../notes-server 0 "$PWD/storage/app.sqlite3" 4 5000)
```

The same `web build` command works for existing portable apps on a Linux host. Without the concurrent marker or flag, it builds the single-process llhttp worker. For accounts, uploads and supervised releases, install the [full framework runtime](https://github.com/xcrap/vela-web/blob/main/LINUX.md) and run `./vela web --framework new APP` on the ARM64 host.

## From macOS

For hosted ARM64 programs, use GNU AArch64 binutils or Clang with LLVM’s `ld.lld`. Use Zig for cross-builds that require the C runtime. The default Zig glibc target handles core programs, networking, callbacks and trusted adapters.

```sh
./vela build examples/islands/main.vel --target aarch64-linux-gnu -o .build/islands-linux
./vela build examples/net/main.vel --target aarch64-linux-gnu -o .build/echo-linux
./vela build examples/native/main.vel --target aarch64-linux-gnu --native examples/native/vela.link -o .build/adapter-linux
```

An explicit `--sysroot` supplies ARM64 headers and shared libraries for SQLite and the native Web listener. Use a trusted directory populated from the target system. Supply the target directory itself, one level above `usr/`. Place the option after `--target` and before any [native manifest](native.md).

For a Debian 13 Web target, extract the trusted ARM64 packages `libsqlite3-dev`, `libsqlite3-0`, `libllhttp-dev` and `libllhttp9.2` together, preserving their symbolic links. Web looks for `usr/` under `~/.local/share/vela-sysroots/aarch64-linux-gnu`. An absolute `XDG_DATA_HOME` replaces `~/.local/share`. Set `VELA_LINUX_SYSROOT` to use another directory or pass `--sysroot DIR` to override it for one command. Automatic discovery applies to `./vela web build --target aarch64-linux-gnu` and `./vela web deploy:plan`. Native Mac builds keep using the Mac SDK. For a direct compiler invocation, pass `--sysroot` explicitly.

```sh
sdk="${XDG_DATA_HOME:-$HOME/.local/share}/vela-sysroots/aarch64-linux-gnu"
VELA_DRIVER=legacy ./vela build packages/vela-web/example/main.vel --target aarch64-linux-gnu --sysroot "$sdk" -o .build/notes-linux
./vela web build packages/vela-web/example --target aarch64-linux-gnu -o .build/server-linux
```

The first binary runs the application's command-line handler. The second runs the persistent [loopback listener](https://github.com/xcrap/vela-web/blob/main/native/README.md). Run it on Linux as `./server-linux 0 /path/to/migrated.sqlite3`. Port zero prints a dynamically assigned port. Use the same migrations as the application and keep shared libraries installed on the Linux host. The server executable contains no database or migration runner.

For the hosted HTTP server, Vela uses `aarch64-linux-gnu-as` and `aarch64-linux-gnu-ld` when both are available. Otherwise it uses the same Clang and `ld.lld` tools as the freestanding target. Neither path requires a sysroot. The concurrent Web starter also needs the Web libraries from the target sysroot.

```sh
./vela build packages/vela-http/examples/secure.vel --target aarch64-linux-gnu -o .build/tls-linux
./vela web build packages/vela-web/example --concurrent --target aarch64-linux-gnu --sysroot "$sdk" -o .build/notes-concurrent
```

The [Linux backend](../packages/vela/src/linux.rs) keeps Zig's compiler and libc headers. The supplied sysroot extends the search with `usr/include/aarch64-linux-gnu`, `usr/include`, `usr/lib/aarch64-linux-gnu`, `usr/lib64` and `usr/lib`. A sysroot build uses Zig's glibc 2.38 target for Debian 13 library references. Deploy with compatible glibc and the matching target libraries. Vela leaves system libraries in the SDK and expects them on the target. An incomplete SDK or failed link leaves an existing executable intact.

## Reproduce the execution checks

On macOS, run the ELF checks and prepare a fresh directory of test programs with a disposable notebook database.

```sh
python3 packages/vela/tests/linux.py
python3 tools/linux/prepare.py --sysroot "$sdk" .build/linux-tests
```

Copy the prepared directory to a Linux ARM64 environment with the runtime libraries and loopback enabled. Run `sh linux-tests/check.sh`. The [checks](../tools/linux/check.sh) cover UTF-8 output, callbacks, owned rows, sockets, process workers, an external adapter, SQLite inserts, wide arguments, floating-point formatting, live HTTP requests and a 404 response. The probe uses an ephemeral loopback port and a copy of the bundled database.

Verified in an isolated Debian 13 ARM64 virtual machine with kernel 6.12.117, Rust 1.98.1, GCC 14.2, SQLite 3.46.1, llhttp 9.2.1 and curl 8.14.1. The Linux driver built from source inside the guest. The standard Web bridge and native Web server with one and four workers each passed 12 notebook cases. The concurrent starter passed the same 12 cases with four handlers. The guest built and ran the HTTP package from source, serving HTTP/1.1, HTTP/2, HTTP/3 and secure WebSockets on loopback. Parallel handler tests ran on all three protocols. HTTP/2 and HTTP/3 each passed a separate test that requires two handlers to overlap on one connection.

The HTTP/2 test opens two streams with a Python client. The HTTP/3 test checks curl’s transfer and connection IDs. Both use a pair of handlers that must run together to complete a request. Another test delivers an HTTP/3 request before the client’s SETTINGS frame.

The cross-build tests used Zig 0.17.1. These were execution checks. See the individual benchmark reports for the host and toolchains used.
