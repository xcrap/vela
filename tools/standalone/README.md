# Vela 0.9 development compiler

Extract the archive to a writable directory and open it in a terminal.

- **macOS on Apple Silicon** — Install the Xcode Command Line Tools with `xcode-select --install` if needed.
- **Linux on ARM64 or x86-64** — Use a POSIX shell, GNU coreutils, `grep` and `flock`.

```sh
./vela run examples/hello.vel
```

The first run builds the compiler in `.build/`, then prints `Hello, Vela!`. You can also build a native executable and run it directly.

```sh
./vela build examples/hello.vel -o hello
./hello
```

## Calling Vela from C

On Apple Silicon or Linux x86-64, use `./vela library math.vel --export clamp -o libmath.a` to generate an archive and header. Linux x86-64 also needs Python 3 and GNU binutils for the native bridge and produces a companion linker script. See the [complete C example](https://github.com/xcrap/vela/blob/main/docs/native.md#exporting-a-static-c-library).

On Apple Silicon, `vela app` packages a Vela executable, bundle metadata and resources in a local `.app`. It uses ad hoc signing. Distribution signing, notarization and the app’s user interface remain separate steps. See [macOS app packaging](https://github.com/xcrap/vela/blob/main/docs/macos-app.md).

## What’s included

This archive includes the Vela compiler, optimizer, standard library, package sources and verified starting snapshots. Read `REVISION` for the parent commit and package pins. Run `./vela test` to rebuild the compiler, compare three generations and run Islands. Use `./vela --help` for available commands.

On Apple Silicon, `import sqlite` links the system SQLite library using the Xcode Command Line Tools. The `--with-native` archive also supports trusted C and Objective-C adapters. For example, `./vela build app.vel --package ui --native app.link -o MyApp` combines UI, SQLite and an app’s own code. See [manifest directives](https://github.com/xcrap/vela/blob/main/docs/native.md#explicit-linking). See the [SQLite example](https://github.com/xcrap/vela/blob/main/docs/native.md#sqlite).

Ordinary Linux executables are static. On Linux x86-64 the default archive also supports trusted native objects and archives, including socket readiness adapters, with Python 3, GNU `as` and GNU `ld`. SQLite uses this bridge with the system `libsqlite3.so.0` and glibc. It requires no C compiler or SQLite headers. Use `--no-foreign` to exclude native and database links. Request the `--with-native` archive to include the example C source and its ABI header. Compiling a manifest containing C source requires `cc`.

The [incremental guide](../../docs/incremental.md) covers caller reuse and affected tests. Run `./vela run examples/double_booking.vel` to [check a model](../../docs/modelcheck.md) or `./vela run examples/async/race.vel` to [race two workers](../../docs/taskgroup.md). The [text builder](../../docs/builder.md) is a Vela module. Generating [JSON readers and writers](../../docs/derive.md) requires Python 3.9 or later. The resulting Vela modules run without Python.

Use `VELA_DRIVER=reference ./vela bootstrap` to build and compare three generations of the Vela reference host. Select the last one with `VELA_STAGE=2 ./vela run examples/islands/main.vel`. Both compiler profiles support scalar WebAssembly libraries. Diagnostic recovery works on the entry file. `./vela fix FILE` previews exact edits. Python handles the diff, recheck and publication.

See the [full project](https://github.com/xcrap/vela) for Linux ARM64 native links, the Web project CLI and additional development tools.
