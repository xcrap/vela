# WebAssembly bundle sizes

We rebuilt all nine bundles at [self-hosted Vela `2459f8c`](https://github.com/xcrap/vela/commit/2459f8c94c316d4ee1252eaa1f5e55ce139f8947). The checksums and byte counts matched the [previous run](../../v0.9-linux-lifetimes/size/README.md). Each cell gives raw bytes followed by gzip bytes for one stripped, self-contained module. The [measurements](sizes.json) include module and input hashes. All nine modules passed the same six workload checks with two iteration and seed settings. No runtime speed is inferred from size.

| Build | Vela + Rust | Blood | Rust |
| --- | ---: | ---: | ---: |
| Speed | 236,410 / 93,523 | 251,892 / 81,571 | 251,616 / 95,587 |
| Size | 185,889 / 73,230 | 161,599 / 59,201 | 199,929 / 74,677 |
| Size with wasm-opt -Oz | 175,693 / 72,170 | 131,239 / 51,052 | 174,382 / 71,472 |

## Boundaries

The [Blood and Rust workers](https://github.com/anomalyco/blood/tree/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/bench/wasm) are unchanged. Vela’s experimental Wasm target supports scalar functions. The [Vela part](../../../homepage/size/kernels.vel) walks CSV fields, frames NDJSON, processes match offsets, folds bytes and combines results across iterations. The [Rust provider](../../../homepage/size/adapter.rs) owns memory, exposes the workload ABI, supplies typed JSON rows and calls the same aho-corasick, BLAKE3 and SHA-256 crates as the Rust worker. Blood uses its own implementations including its Teddy prefilter. This compares completed bundles with different dependencies. A Vela-only build remains open.

The [benchmark linker](../../../homepage/size/link.py) recognizes three exact placeholder definitions in Vela’s generated module. It binds two to loads from the provider’s linear memory and the third to a provider call. Binaryen links the two modules and a small [export filter](../../../homepage/size/exports.mjs) hides the three internal bridge names. The final module includes both parts. The Vela portion uses the same compiler settings for each build. Speed and size change the provider’s Cargo profile. Blood and Rust use the upstream profiles. All three size builds receive the same final Binaryen pass in the last row.

## Rebuild

Run from the root with self-hosted Vela 0.9.0-dev, Blood 0.0.24, Rust 1.101.0 with the `wasm32-unknown-unknown` standard library, Clang and LLD, Binaryen 132, Python 3, Node 24.22.3 and GNU gzip 1.13. The [setup](../../../homepage/README.md#build-the-pinned-tools) shows how to obtain the verified Blood archive. Resolve the locked Cargo dependencies before running offline. Set `WASM_SYSROOT` if the target is in a separate Rust sysroot.

```sh
export VELA_DRIVER=self-hosted
mkdir .build/binaryen132
(cd .build/binaryen132 && npm pack binaryen@132.0.0 &&
  echo '6543555fb29bb92548f325c7dc18e9ab7dbb1215edda25993d1e3f71d85b8618  binaryen-132.0.0.tgz' | shasum -a 256 -c - &&
  tar -xzf binaryen-132.0.0.tgz)
export BINARYEN_BIN="$PWD/.build/binaryen132/package/bin"
sh bench/homepage/size/build.sh .build/blood.tar.gz .build/size-study
cat .build/size-study/out/sizes.json
```

The [build](../../../homepage/size/build.sh) requires an unused destination. The [verifier](../../../homepage/size/verify.mjs) runs on the upstream generator, ABI checks and expected checksums. It rejects imports, debug names, missing exports and incorrect answers. It also checks CSV boundaries including a blank line followed by a trailing comma, and rejects an empty object as a typed NDJSON record. It uses `gzip -9 -n` on each complete module. Toolchain changes can affect module hashes and compressed lengths.
