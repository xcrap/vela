# Linux x86-64 bootstrap seed

The initial compiler and linker are static x86-64 ELF executables built
from Vela revision `5258387c4631b781106235d0afc722af41ea0723`. Both files
are non-executable in Git. The build script copies them into a private
directory and verifies SHA256SUMS before enabling execution. Trust comes
from the repository and its history. The hashes detect accidental changes.

On Linux x86-64, run `./vela bootstrap-core` to rebuild from the installed
tools or start with this seed. To require the seed, use

```sh
sh packages/vela/bootstrap/core/build.sh --x86-64 snapshot
```

The native tools rebuild the compiler, linker and package loader in
`.build/x86_64` and compare their assembly and executables across three
consecutive generations. This path needs no ARM emulator, C compiler,
Rust compiler, system assembler or external linker.

## Independent reproduction

In a separate Linux x86-64 checkout of the source revision above, with
qemu-aarch64 for the ARM tools, set SEED to this directory's absolute
path in the current checkout. Run from the source revision's root.

```sh
sh packages/vela/bootstrap/core/build.sh snapshot
sh packages/vela/bootstrap/core/build.sh --x86-64 from-arm
cmp .build/x86_64/vela-core "$SEED/vela-core"
cmp .build/x86_64/vela-core-link "$SEED/vela-core-link"
```

To start from the independent reference compiler instead of the ARM
snapshot, replace the first command with `./vela bootstrap-link` and
`sh packages/vela/bootstrap/core/build.sh seed`. This alternative requires
the reference build prerequisites. Both routes first build a Vela
cross-linker for ARM64, then switch to execution on x86-64.

Keep this snapshot fixed across ordinary source changes. Before updating
it, compare both routes with a rebuild from the preceding trusted tools,
inspect all ELF dependencies and run the native and bootstrap tests.
