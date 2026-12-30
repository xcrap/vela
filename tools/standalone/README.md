# Vela 0.9 development compiler

This source archive includes the Vela compiler, optimizer, standard library,
package sources and verified starting snapshots. Read `REVISION` for the
parent commit and the package pins. The default archive contains no C or Rust sources,
Cargo manifests, benchmark workers or Git metadata.

Extract to a writable directory on Linux x86-64, Linux ARM64 or Apple Silicon.
From the extracted directory, run the following commands.

```sh
./vela test
./vela run examples/islands/main.vel
./vela primer
```

The test rebuilds the compiler from the included tools, checks that three
generations agree, then checks and runs Islands. All build output lives in
`.build`. Use `./vela --help` for available commands.

On Linux, ordinary builds use a POSIX shell, GNU coreutils, grep and flock.
Ordinary Linux executables are static. On Linux x86-64 the default archive also supports trusted native objects and archives, including socket readiness adapters, with Python 3, GNU `as` and GNU `ld`. SQLite uses this bridge with the system `libsqlite3.so.0` and glibc. It requires no C compiler or SQLite headers. Use `--no-foreign` to exclude native and database links. Request the `--with-native` archive to include the example C source and its ABI header. Compiling a manifest containing C source requires `cc`.
On macOS, install Python 3.9 or later and the Xcode command line tools.

The [incremental guide](../../docs/incremental.md) covers check caching and project tests. The [text builder](../../docs/builder.md) is a Vela module. Generating [JSON readers and writers](../../docs/derive.md) requires Python 3.9 or later. The resulting Vela modules run without Python.

Use `VELA_DRIVER=reference ./vela bootstrap` to build and compare three generations of the Vela reference host. Select the last one with `VELA_STAGE=2 ./vela run examples/islands/main.vel`. Both compiler profiles support scalar WebAssembly libraries. Diagnostic recovery works on the entry file. `./vela fix FILE` previews exact edits. Python handles the diff, recheck and publication.

The legacy Rust toolchain, native ARM64 links, Web project CLI and legacy optimization reports are outside this archive. See the [project](https://github.com/xcrap/vela) for the full development and comparison tools.
