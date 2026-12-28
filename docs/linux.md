# Linux ARM64

Vela can build and run on GNU/Linux AArch64. An Apple Silicon host can also cross-compile executables for the same target. This is the experimental 0.5 backend. Linux x86-64 and musl are outside its scope.

## On a Linux host

Start with a current Rust compiler, GCC (`cc`), glibc development headers and GNU binutils. The [Linux launcher](../tools/linux/driver.sh) builds the assembler scanner and Rust driver in `.build/vela-linux` on first use. The C runtime compiles with each program. Python 3 is needed for Web, testing and agent tools. The networking runtime uses system sockets directly.

For the Debian 13 Web example install the ARM64 development packages `libsqlite3-dev` and `libllhttp-dev`. A program making outbound HTTP requests also needs `libcurl4-openssl-dev` or compatible libcurl headers and libraries. Its trust store must be configured for HTTPS.

```sh
./vela check examples/islands/main.vel --json
./vela run examples/net/main.vel
./vela build examples/net/workers.vel -o .build/worker
.build/worker
./vela run examples/native/main.vel --native examples/native/vela.link
./vela web test packages/vela-web/example --native --workers 4
./vela test
```

The Linux test command runs the socket, worker and Web integration tests, including the native HTTP parser and one- and four-worker examples. The complete macOS suite and CPU comparisons remain separate. The Linux `asm` command emits ELF assembly for inspection. Use `build` or `run` for the C runtime, entry wrapper and package link flags.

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

The [Linux backend](../packages/vela/src/linux.rs) keeps Zig's compiler and libc headers. The supplied sysroot extends the search with `usr/include/aarch64-linux-gnu`, `usr/include`, `usr/lib/aarch64-linux-gnu`, `usr/lib64` and `usr/lib`. A sysroot build uses Zig's glibc 2.38 target for Debian 13 library references. Deploy with compatible glibc and the matching target libraries. Vela neither downloads dependencies nor bundles shared libraries. An incomplete SDK or failed link leaves an existing executable intact.

## Reproduce the execution checks

On macOS, run the ELF checks and prepare a fresh directory of test programs with a disposable notebook database.

```sh
python3 packages/vela/tests/linux.py
python3 tools/linux/prepare.py --sysroot "$sdk" .build/linux-tests
```

Copy the prepared directory to a Linux ARM64 environment with the runtime libraries and loopback enabled. Run `sh linux-tests/check.sh`. The [checks](../tools/linux/check.sh) cover UTF-8 output, callbacks, owned rows, sockets, process workers, an external adapter, SQLite inserts, wide arguments, floating-point formatting, live HTTP requests and a 404 response. The probe uses an ephemeral loopback port and a copy of the bundled database.

Verified in an isolated Debian 13 ARM64 virtual machine with kernel 6.12.117, Rust 1.98.1, GCC 14.2, SQLite 3.46.1, llhttp 9.2.1 and libcurl 8.14.1. The Linux driver built from source inside the guest. The standard Web bridge and native Web server with one and four workers each passed 12 notebook cases. The cross-build tests used Zig 0.17.1. These were execution checks. The benchmark reports measure macOS.
