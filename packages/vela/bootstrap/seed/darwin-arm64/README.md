# Apple Silicon bootstrap seed

The compressed ARM64 assembly in `vela-core.s.gz` was emitted by Vela
from revision `7a628aa8bf040090c621f92c9d7d16f04f3a9491` on Linux x86-64.
The [bootstrap](../../../../../tools/darwin/bootstrap.py) checks the compressed
file against `SHA256SUMS` before decompressing it. Trust comes from the
reviewed Git revision. The checksum detects accidental changes.

On Apple Silicon, install Python 3.9 or later and the Xcode command line
tools. Run these commands from the workspace root.

```sh
./vela bootstrap-core
./vela test --self-hosted
gzip -dc packages/vela/bootstrap/seed/darwin-arm64/vela-core.s.gz | less
```

The system assembler and linker combine the compiler listing with the
platform assembly adapter. The resulting program compiles the current Vela compiler and
package loader and optimizer. Three further generations must agree on every assembly
byte before installation in `.build/darwin-arm64/`. The comparison
excludes Mach-O metadata supplied by the SDK. No step requires Rust.

## Independent reproduction

From the same revision on Linux x86-64, rebuild the Vela compiler from
the Linux seed and compare its Darwin output with the archived listing.

```sh
sh packages/vela/bootstrap/core/build.sh --x86-64 snapshot
python3 -B tools/darwin/seed.py .build/x86_64/vela-core
```

A newer compiler may legitimately emit a different listing. To refresh
the seed deliberately, review the new output, rerun the second command
with `--write`, and verify the new revision on Apple Silicon. Keep the
assembly archive, checksum and source revision together.
