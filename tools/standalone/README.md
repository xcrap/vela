# Vela 0.9 development compiler

This source archive includes the Vela compiler, optimizer, standard library,
package sources and verified starting snapshots. Read `REVISION` for the
parent commit and the package pins. It contains no Rust compiler sources,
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
The compiler emits and links static executables. Python 3, GCC and GNU ld
are needed for explicit `--native FILE.link` links on x86-64. SQLite also
needs the SQLite and SIMDe development headers and SQLite library.
On macOS, install Python 3.9 or later and the Xcode command line tools.

The [incremental guide](../../docs/incremental.md) covers check caching and project tests. The [text builder](../../docs/builder.md) is a Vela module. Generating [JSON readers and writers](../../docs/derive.md) requires Python 3.9 or later. The resulting Vela modules run without Python.

This is a development build. WebAssembly, error recovery, automatic fixes,
native links on ARM64, the Web project CLI and reference optimization
reports are outside this archive. See the [project](https://github.com/xcrap/vela)
for the full development and comparison tools.
