# Apple Silicon bootstrap seed

Install the Xcode Command Line Tools with `xcode-select --install` if needed.
From the Vela directory, run the following commands.

```sh
./vela bootstrap-core
./vela run examples/hello.vel
```

The [launcher](../../../../../tools/darwin/bootstrap.sh) checks two compressed
assembly listings against `SHA256SUMS` before decompressing them. Trust comes
from the reviewed Git revision. The checksums detect accidental changes.

- `vela-core.s.gz` is the Vela compiler emitted on Linux x86-64 at revision
  `7a628aa8bf040090c621f92c9d7d16f04f3a9491`.
- `runtime.s.gz` is the scalar linker runtime emitted by the
  [Vela assembly translator](../../../../../tools/darwin/assembly.vel) in this
  checkout. It lets the compiler and build driver start before the translator
  itself has been built.

Apple’s assembler and linker combine these listings with the system adapter.
The [Vela driver](../../../../../tools/darwin/main.vel) then prepares the
current runtime and plans the compiler, package loader, optimizer and driver
builds. Three consecutive generations must agree on every assembly byte before
installation in `.build/darwin-arm64/`. Comparing assembly excludes SDK
metadata supplied by the linker.

## Independent reproduction

On Linux x86-64, rebuild from the Linux seed. The second command compares the
compiler and runtime listings with the decompressed snapshots.

```sh
sh packages/vela/bootstrap/core/build.sh --x86-64 snapshot
sh tools/darwin/seed.sh .build/x86_64/vela-core
```

Newer sources may emit different assembly. To refresh both listings, review
the changes, rerun the second command with `--write` and verify the build
on Apple Silicon. Keep both archives, the checksums and the source revision
together.
