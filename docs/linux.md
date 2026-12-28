# Linux ARM64

Vela can build and run on GNU/Linux AArch64. An Apple Silicon host can also cross-compile executables for the same target. This backend is experimental. Linux x86-64 and musl are outside its scope.

For a static executable without libc, see [Freestanding Linux ARM64](freestanding.md). The remaining instructions cover hosted builds.

## On a Linux host

Start with a current Rust compiler, GCC (`cc`), glibc development headers and GNU binutils. The [Linux launcher](../tools/linux/driver.sh) builds the assembler scanner and Rust driver in `.build/vela-linux` on first use. The C runtime compiles with each program. Use Python 3.9 or later for Web, testing, [scanner bootstrap](bootstrap.md) and agent tools. The networking runtime uses system sockets directly.

For Debian 13 install the dependencies for the features you use.

| Feature | Additional requirements |
| --- | --- |
| [Portable Web](../packages/vela-web/PORTABLE.md) with a native listener | `libsqlite3-dev` and `libllhttp-dev` |
| `http.get` and `http.post` | `libcurl4-openssl-dev` and a configured HTTPS trust store |
| Extended HTTP client, direct servers and WebSockets | `libcurl4-openssl-dev` and `libssl-dev` |
| [HTTP compression](../packages/vela-http/CONTENT.md#choose-a-content-encoding) and WebSocket deflate | Optional `zlib1g-dev` at build time and `zlib1g` at run time for gzip and deflate. Optional `libbrotli1` and `libzstd1` at run time for Brotli and Zstandard. |
| Concurrent HTTP servers and the concurrent Web starter | Extended HTTP dependencies, Cargo and its locked sources, plus the Web dependencies for a Web app |
| TLS integration tests | A configured CA bundle such as `ca-certificates`, `openssl` and a `curl` CLI with HTTP/2 support, plus HTTP/3 support to exercise QUIC |

`http.serve` uses sockets alone. The HTTP transport uses the same [locked Cargo package](../packages/vela-http/transport/Cargo.toml) as macOS for `http.listenConcurrent`, `http.listenTls` and `http.run`. The first build can fetch crates unless they are already cached. Checking and mapping never build the transport.

```sh
./vela check examples/islands/main.vel --json
./vela run examples/net/main.vel
./vela build examples/net/workers.vel -o .build/worker
.build/worker
./vela run examples/native/main.vel --native examples/native/vela.link
./vela web test packages/vela-web/example --native --workers 4
./vela test
```

The Linux test command runs socket, worker, reactor, job, HTTP and Web integration tests, including the native HTTP parser and one- and four-worker examples. Check the output for skips when optional transport or test dependencies are unavailable. The complete macOS suite and CPU comparisons remain separate. The Linux `asm` command emits ELF assembly for inspection. Use `build` or `run` for the C runtime, entry wrapper and package link flags.

## Concurrent Web starter

Create a [portable notebook](../packages/vela-web/PORTABLE.md#concurrent-starter) with 1 to 32 isolated application processes. The HTTP process owns the loopback listener. Each application process handles one request at a time and uses SQLite. Run the server from the app directory so it can find its templates. The last two arguments select four workers and a 5,000 ms handler timeout.

```sh
./vela web new .build/notes --concurrent
./vela web test .build/notes --workers 4
./vela web migrate .build/notes
./vela web build .build/notes -o .build/notes-server
(cd .build/notes && ../notes-server 0 "$PWD/storage/app.sqlite3" 4 5000)
```

The same `web build` command works for existing portable apps on a Linux host. Without the concurrent marker or flag, it builds the single-process llhttp worker. For accounts, uploads and supervised releases, install the [full framework runtime](../packages/vela-web/LINUX.md) and run `./vela web --framework new APP` on the ARM64 host.

## From macOS

Use Zig for cross-builds. The default Zig glibc target handles core programs, networking, callbacks and trusted adapters.

```sh
./vela build examples/islands/main.vel --target aarch64-linux-gnu -o .build/islands-linux
./vela build examples/net/main.vel --target aarch64-linux-gnu -o .build/echo-linux
./vela build examples/native/main.vel --target aarch64-linux-gnu --native examples/native/vela.link -o .build/adapter-linux
```

An explicit `--sysroot` supplies ARM64 headers and shared libraries for SQLite, HTTP and the native Web listener. Use a trusted directory populated from the target system. For example, extract the above Debian development packages plus their runtime packages into one directory, preserving symlinks. Supply the target directory itself, one level above `usr/`. Place the option after `--target` and before any [native manifest](native.md).

```sh
sdk=/path/to/arm64-sysroot
./vela build packages/vela-web/example/main.vel --target aarch64-linux-gnu --sysroot "$sdk" -o .build/notes-linux
./vela web build packages/vela-web/example --target aarch64-linux-gnu --sysroot "$sdk" -o .build/server-linux
```

The first binary runs the application's command-line handler. The second runs the persistent [loopback listener](../packages/vela-web/native/README.md). Run it on Linux as `./server-linux 0 /path/to/migrated.sqlite3`. Port zero prints a dynamically assigned port. Use the same migrations as the application and keep shared libraries installed on the Linux host. The server executable contains no database or migration runner.

For concurrent servers, include `libgcc_s.so.1` from the target system in the SDK. With Zig and Cargo installed, add the Linux Rust standard library once. Vela uses Cargo's GNU target and [Zig C wrapper](../tools/linux/zig-cc.sh) for the transport's native dependencies.

```sh
rustup target add aarch64-unknown-linux-gnu
./vela build packages/vela-http/examples/secure.vel --target aarch64-linux-gnu --sysroot "$sdk" -o .build/tls-linux
./vela web build packages/vela-web/example --concurrent --target aarch64-linux-gnu --sysroot "$sdk" -o .build/notes-concurrent
```

To build offline in a Linux guest without Cargo, set `VELA_LINUX_HTTP_ARCHIVE` to an absolute path to the matching `libvela_http_transport.a` built for GNU Linux ARM64. This is a trusted native code input. Use an archive from the same Vela checkout and rebuild it when the transport changes. The compiler only consults the setting for concurrent Linux executables.

The [Linux backend](../packages/vela/src/linux.rs) keeps Zig's compiler and libc headers. The supplied sysroot extends the search with `usr/include/aarch64-linux-gnu`, `usr/include`, `usr/lib/aarch64-linux-gnu`, `usr/lib64` and `usr/lib`. A sysroot build uses Zig's glibc 2.38 target for Debian 13 library references. Deploy with compatible glibc and the matching target libraries. Vela leaves system libraries in the SDK and expects them on the target. An incomplete SDK or failed link leaves an existing executable intact.

## Reproduce the execution checks

On macOS, run the ELF checks and prepare a fresh directory of test programs with a disposable notebook database.

```sh
python3 packages/vela/tests/linux.py
python3 tools/linux/prepare.py --sysroot "$sdk" .build/linux-tests
```

Copy the prepared directory to a Linux ARM64 environment with the runtime libraries and loopback enabled. Run `sh linux-tests/check.sh`. The [checks](../tools/linux/check.sh) cover UTF-8 output, callbacks, owned rows, sockets, process workers, an external adapter, SQLite inserts, wide arguments, floating-point formatting, live HTTP requests and a 404 response. The probe uses an ephemeral loopback port and a copy of the bundled database.

Verified in an isolated Debian 13 ARM64 virtual machine with kernel 6.12.117, Rust 1.98.1, GCC 14.2, SQLite 3.46.1, llhttp 9.2.1 and libcurl 8.14.1. The Linux driver built from source inside the guest. The standard Web bridge and native Web server with one and four workers each passed 12 notebook cases. The concurrent starter passed the same 12 cases with four handlers. The guest linked the cross-built transport archive, then served live HTTP/1.1, HTTP/2, HTTP/3 and secure WebSockets on loopback. Parallel handler tests ran on all three protocols. HTTP/2 and HTTP/3 each passed a separate test that requires two handlers to overlap on one connection.

The single-connection test uses curl’s `--parallel-max-host` where available. Older CLIs such as Debian 13’s curl 8.14.1 use a [libcurl multi client](../packages/vela-http/tests/multiplex.c) that requires libcurl 8.2 or newer. It reads both connection IDs as data arrives and checks that the two transfers opened exactly one connection.

The cross-build tests used Zig 0.17.1. These were execution checks. The benchmark reports measure macOS.
