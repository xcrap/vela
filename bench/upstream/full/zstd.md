# Zstandard provider for the full suite

The Vela port measures decoding the [shared frame](fixtures/zstd_frame.bin) and folding its bytes. It calls a single-threaded C decoder through the [native adapter](native/binary.cpp). The elapsed time includes allocation, full decompression with frame checksum verification, the [Vela word and byte loops](vela/binary.vel) and cleanup. The Vela compiler and ordinary Vela programs do not link this decoder automatically.

## Source and build

The Apple Silicon and Linux x86-64 builds use the Zstandard 1.6.0 C library in `zstd-sys 2.2.1+zstd.1.6.0`, pinned by the [Rust manifest lock](rust/Cargo.lock). The [build helper](zstd_build.py) reads the headers, common C sources and decoder from Cargo's offline cache. A SHA-256 digest covers the sorted relative names and individual file digests. Other versions and unrecognized sources fall back to the system libzstd. The [suite guide](README.md) lists the toolchains.

On native Linux x86-64 the digest also covers the upstream Huffman assembly. GCC builds the unmodified decoder and that assembly with `-O3 -march=native -fPIC`, debug assertions and legacy formats disabled. For the block decoder we align loops to 32 bytes and select Zstandard’s prefetch path with `ZSTD_FORCE_DECOMPRESS_SEQUENCES_LONG`. It decodes sequences ahead of the copy loop and prefetches their match locations. This option applies to every block and may cost extra work for short streams. This uses the same source revision as the Rust worker. The previous Linux snapshot used system libzstd 1.5.7. Comparing those snapshots therefore includes a library change.

On Linux the native adapter requests transparent huge pages for a declared first frame of at least 2 MiB that fits the destination. It rounds inward to full pages and leaves any unused capacity outside the hint. Unknown frame sizes and smaller frames skip the hint. The kernel can decline it. Allocation, header inspection, decoding and the checksum all remain inside the timer. The Linux tests intercept and reject the hint to check its bounds and the fallback.

On Apple Silicon the build uses Apple Clang with the suite's native optimization flags, disables debug assertions, legacy formats and optional assembly, and uses the Zstandard namespace for xxHash symbols. It requests 32-byte loop alignment in the block decoder and links the decoder objects directly. All edits happen in a temporary private source copy. Rust uses its own unchanged Cargo build. Blood uses its standard library. The chosen Vela provider appears in the report's `environment.zstd`.

## ARM64 changes

The Vela benchmark helper makes local changes to the upstream `decompress/zstd_decompress_block.c`.

- Read each eight-byte sequence symbol once. A register constraint keeps Clang from splitting the load into independent field reads. The standard unaligned reader and fixed-size copy preserve the object representation.
- For finite-state entropy (FSE) transitions, calculate the low-bit mask in a register. The state widths are at most nine bits and the shift stays in the range from zero to 63. Zero-width states still advance by zero.
- Skip both length reads when the sequence contains no additional length bits and the offset leaves room for the remaining state transitions. Otherwise the decoder uses `BIT_readBits`, which accepts zero width, and preserves the original bitstream reload threshold. For the initial test, the offset width alone is sufficient when both length widths are zero. The actual reload still uses the total width. Offset handling and malformed-stream checks stay intact.
- Copy the first 32 bytes of literals together on both checked fast paths. Raw literals require 32 trailing input bytes and copied literals have padded storage. Normal in-place decoding limits writes before the literal buffer. On the split path, the match must finish at least 32 bytes before the next unread literal. Subtracting the literal length leaves the source and destination of the initial copy disjoint. Short output and literal boundaries keep the original slow paths.
- Omit the early match prefetch from the ordinary sequence loop. The separate long-distance decoder retains its prefetch logic.
- After the original output and history checks, copy the first 32 bytes of a match together for distances of at least 32. The source is then entirely in the decoded prefix. The upstream fast paths reserve at least 32 bytes of output padding and switch to their boundary routines near the end. Short matches can write into this padding. Longer matches use the original copy loop for the rest. Overlapping matches, dictionary transitions and boundary cases keep the upstream checks.

The Vela checksum loop now processes two consecutive little-endian words per iteration, then a remaining word and individual trailing bytes. It retains the fold order.

The C changes affect the cost of the native provider. The frame, decoded output, checksums and timed region stay the same. The measured difference cannot be attributed solely to Vela code generation.

## Verification

Run `python3 -B bench/upstream/full/test_zstd.py -v` from the repository root. The [differential tests](test_zstd.py) compare bytes and rejection behavior with the platform libzstd. On Linux they also link the Vela checksum loop against the x86-64 runtime and the native adapter. Coverage includes overlapping in-place decoding, dictionary references, all short word and byte tails in the Vela checksum, unaligned buffers, overlapping matches, output canaries, undersized destinations, generated and concatenated frames, the full fixture, truncation, invalid headers and checksums, and 120 deterministic payload mutations mixing short and extended lengths. The fallback test checks library selection when the pinned sources are missing.

## License

The provider uses the BSD license option supplied with Zstandard. The upstream notice below is copied from `zstd-sys-2.2.1+zstd.1.6.0/zstd/LICENSE`. The adaptation described above is local to this benchmark.

```text
BSD License

For Zstandard software

Copyright (c) Meta Platforms, Inc. and affiliates. All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

 * Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

 * Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

 * Neither the name Facebook, nor Meta, nor the names of its contributors may
   be used to endorse or promote products derived from this software without
   specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```
