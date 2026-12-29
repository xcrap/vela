# Linux ARM64

Vela can build and run on GNU/Linux AArch64. An Apple Silicon host can also cross-compile executables for the same target. This backend is experimental. Linux x86-64 is supported as a cross host. Native x86-64 output and musl are outside its scope.

The instructions below cover hosted builds. See [Freestanding Linux ARM64](freestanding.md) for the standalone target and kernel API.

## On a Linux host

The Linux launcher uses the [self-hosted toolchain](bootstrap.md#rebuild-the-small-compiler) for ordinary `build`, `run`, `check` and `asm` commands, including programs with only local modules or indirect HTTP imports. A fresh checkout contains a pinned compiler and linker seed. You need Linux shell utilities, including `flock`, `sha256sum` and GNU coreutils, plus `qemu-aarch64` on x86-64. The Vela tools produce ARM64 static PIE executables using an assembly kernel interface. Application builds and rebuilding these tools require no C or Rust toolchain, linker libraries or Linux SDK.

Put `--self-hosted` immediately after the source to require this subset for one command. Alternatively set `VELA_DRIVER=self-hosted` to refuse any command that would start the reference driver on Linux. An unsupported operation in the Vela compiler fails without an automatic retry. An ordinary build with `--target aarch64-linux-gnu` uses the same path. Other targets, explicit sysroots, native links, bootstrap stages and linker overrides use the reference driver. For a strict standalone `build` or `run`, `--no-foreign` also selects the Vela path in the default configuration.

Use `VELA_DRIVER=reference ./vela build FILE.vel` for programs that need the general compiler. Plain imports of `sqlite` in the entry file select it automatically. Set this override explicitly for indirect SQLite imports. Structured diagnostics (`check --json`), `brief`, `map` and the general optimizer still use Rust. The [reference launcher](../tools/linux/driver.sh) builds `.build/vela-linux` on first use and needs Rust, GCC (`cc`), glibc development headers and GNU binutils. SQLite and native adapters can require the C toolchain. Python 3.9 or later runs the test and development tools.

For the reference driver on x86-64 Debian install `binutils-aarch64-linux-gnu` for assembly and linking, and `qemu-user` for execution. The compiler emits ARM64 code. `./vela run` starts `qemu-aarch64` automatically. Programs that need the C runtime also require `gcc-aarch64-linux-gnu` and `libc6-dev-arm64-cross`. The stage 1 and 2 rebuilds require a native ARM64 host.

Run `./vela test --self-hosted` for the Vela compiler, runtime, hosted HTTP and Linux endurance tests. This suite prevents use of the reference driver. It needs Python and ELF inspection tools. On this cross host, the separate `./vela test` runs the hosted dependency checks, static and standalone ELF audits, and HTTP integration suites under QEMU. Install Python packages `h2`, `cryptography` and `aioquic` to include independent peers. The test scripts also use OpenSSL and curl. To exercise only the hosted build boundary run `python3 -B packages/vela/tests/hosted_http.py`. It prepares the seed, blocks C and Rust compiler commands, builds all seven examples and checks for a loader, required libraries, unresolved symbols, relocations and writable code.

For Debian 13 install the dependencies for the features you use.

| Feature | Additional requirements |
| --- | --- |
| [Portable Web](https://github.com/xcrap/vela-web/blob/main/PORTABLE.md) with a native listener | `libsqlite3-dev` and `libllhttp-dev` |
| [HTTP](https://github.com/xcrap/vela-http/blob/main/README.md) clients, direct and concurrent servers, WebSockets and compression | No extra libraries. For HTTPS and WSS clients, configure a supported certificate or CA bundle with `http.defaultTrust` or `http.trust`. |
| Concurrent Web starter | The same SQLite and llhttp development packages as the native Web listener |
| TLS integration tests | A configured CA bundle such as `ca-certificates`, `openssl` and a `curl` CLI with HTTP/2 support, plus HTTP/3 support to exercise QUIC |

The HTTP package implements its protocols in Vela, including TLS, HTTP/2 and HTTP/3 over QUIC. The compiler supplies the ARM64 system calls. Building an HTTP program requires no Cargo downloads or transport archive. The integration tests use OpenSSL and curl as independent tools.

```sh
./vela check examples/islands/main.vel --json
./vela run examples/net/main.vel
./vela build examples/net/workers.vel -o .build/worker
.build/worker
./vela run examples/native/main.vel --native examples/native/vela.link
./vela web test packages/vela-web/example --native --workers 4
./vela test
```

On a native ARM64 host, the Linux test command checks guarded allocations and binary data, then runs socket, worker, reactor, job, HTTP and Web tests. The Web suite checks the native parser, worker reuse and isolation, and one- and four-worker examples. Check the output for skips when optional test tools are unavailable. The complete macOS suite and CPU comparisons remain separate. The Linux `asm` command emits ELF assembly for inspection. Use `build` or `run` for the selected runtime, entry wrapper and package link flags.

## Assemble and link in Vela

The reference driver selects the standalone runtime from the operations reachable from `main`. This includes file discovery, home directory lookup, sorting, nested vectors, JSON, clocks and direct TCP and UDP sockets, and isolated process workers. The worker implementation retains the 16-child limit, isolated channels, accepted stream transfer, cancellation and parent-exit cleanup. Its allocator keeps up to eight private mappings per power of two from 64 bytes through 64 KiB, clearing payloads before reuse. Larger mappings go straight back to the kernel.

```sh
./vela bootstrap-link
./vela run examples/islands/main.vel --no-foreign
./vela build packages/vela-http/examples/secure.vel --no-foreign -o .build/secure
python3 -B packages/vela/tests/vela_link.py
```

Put `--no-foreign` immediately after the source for `build` or `run`. On the reference path it refuses a stale compiler, `--sysroot`, `--native` and services requiring the C runtime. It does not certify the provenance of the compiler executable. The regular compiler is still built from Rust. For WebAssembly, Darwin or trusted foreign adapters use the corresponding ordinary build command.

`bootstrap-link` uses the prepared compiler and the default GNU assembler and linker once, then checks two byte-identical rebuilds using the Vela linker. Set `VELA_LINKER` to an absolute path to a trusted existing copy to skip the initial GNU link. The Vela tool accepts the compiler's assembly dialect and produces a Linux ARM64 static PIE directly. It resolves all symbol references, keeps separate read-only, executable and writable segments and emits no dynamic section. It retains all supplied runtime sections. It does not accept object libraries or native manifests. The driver reports unsupported instructions and symbols instead of falling back. On x86-64, building with this tool also needs QEMU. Once installed, the Linux launcher automatically selects this tool for managed builds and runs. Set `VELA_LINKER=system` to request GNU binutils. The detached driver uses system tools unless you supply the absolute path explicitly. Run `./vela bootstrap-link` again after editing the assembler sources.

The [self-hosted compiler](bootstrap.md#rebuild-the-small-compiler) builds this same linker from Vela sources. Run `./vela bootstrap-core` to repeat the bootstrap. Its compiler, loader and linker compare three successive generations of assembly and executable bytes.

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

With the Vela linker, expect no dynamic section or interpreter. With GNU binutils, expect AArch64 type `DYN` with the PIE flag, separate read-execute and read-write segments, no interpreter, no `NEEDED` entries, no relocations and no undefined symbols. The dynamic section carries PIE flags. The linker takes one generated object and no libraries. The isolated test also builds all seven examples without the reference driver or system compiler tools and exchanges a JSON message over loopback.

The reference path rebuilds its Rust seed when any embedded source changes. The seed includes a Rust host, and the [later bootstrap stages](bootstrap.md) still share that host. Copying an existing driver bypasses those freshness checks. Use the launcher for development. The self-hosted runtime handles timers, scheduled sockets, job providers and reusable pools with isolated worker processes. Explicit native links and SQLite can require the general C runtime. Check the resulting binary again after adding dependencies.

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

Install GNU AArch64 binutils for the hosted HTTP examples. Use Zig for cross-builds that require the C runtime. The default Zig glibc target handles core programs, networking, callbacks and trusted adapters.

```sh
./vela build examples/islands/main.vel --target aarch64-linux-gnu -o .build/islands-linux
./vela build examples/net/main.vel --target aarch64-linux-gnu -o .build/echo-linux
./vela build examples/native/main.vel --target aarch64-linux-gnu --native examples/native/vela.link -o .build/adapter-linux
```

An explicit `--sysroot` supplies ARM64 headers and shared libraries for SQLite and the native Web listener. Use a trusted directory populated from the target system. For example, extract the above Debian development packages plus their runtime packages into one directory, preserving symlinks. Supply the target directory itself, one level above `usr/`. Place the option after `--target` and before any [native manifest](native.md).

```sh
sdk=/path/to/arm64-sysroot
./vela build packages/vela-web/example/main.vel --target aarch64-linux-gnu --sysroot "$sdk" -o .build/notes-linux
./vela web build packages/vela-web/example --target aarch64-linux-gnu --sysroot "$sdk" -o .build/server-linux
```

The first binary runs the application's command-line handler. The second runs the persistent [loopback listener](https://github.com/xcrap/vela-web/blob/main/native/README.md). Run it on Linux as `./server-linux 0 /path/to/migrated.sqlite3`. Port zero prints a dynamically assigned port. Use the same migrations as the application and keep shared libraries installed on the Linux host. The server executable contains no database or migration runner.

The hosted HTTP server uses aarch64-linux-gnu-as and aarch64-linux-gnu-ld without a sysroot. The concurrent Web starter also needs the Web libraries from the target sysroot.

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

The cross-build tests used Zig 0.17.1. These were execution checks. The benchmark reports measure macOS.
