# Linux ARM64 bootstrap seed

These two static AArch64 ELF files are the initial compiler and linker.
They have no interpreter, dynamic dependencies, relocations or undefined
symbols. The source revision for this pair is `c628e14`. The loader is
rebuilt from `core/bundle.vel`. Keep the seed files non-executable in Git.
The build script verifies private copies against `SHA256SUMS` before use.
The hashes detect accidental changes. The trust boundary is the checkout
and its history, including this directory.

From the workspace root on Linux ARM64, or x86-64 with qemu-aarch64,
run `./vela bootstrap-core`. With no installed pair, this starts from the
snapshot. To force a fresh bootstrap, run
`sh packages/vela/bootstrap/core/build.sh snapshot`. Each command compares
three consecutive generations of all three executables and their assembly.

## Independent reproduction

At the source revision above, run these commands from the workspace root
in a separate checkout with the reference compiler's Linux prerequisites.
The `seed` command starts with the independently implemented reference
compiler. It does not read the binary snapshot.

```sh
./vela bootstrap-link
sh packages/vela/bootstrap/core/build.sh seed
cmp .build/vela-core /path/to/this/directory/vela-core
cmp .build/vela-core-link /path/to/this/directory/vela-core-link
```

For a future seed refresh, use an unchanged source revision, rebuild from
both the preceding trusted Vela pair and the independent compiler, and
compare all three executables first. Inspect the ELF dependencies, run the
bootstrap tests and record the source revision and hashes of the new pair.
The snapshot stays fixed between deliberate refreshes.
