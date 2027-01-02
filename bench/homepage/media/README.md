# Homepage codecs and decimal parsing

Eight Linux x86-64 comparisons use the [Blood benchmark drivers and generators](https://github.com/anomalyco/blood-benchmarks/tree/510e46f8465c8fdc10e6c19ef990510a5fadd637/benches). These runs use local compiler versions, static library builds and whole-process clocks. Their ratios do not reproduce the homepage machine.

## Run

Start at the repository root with the Vela standalone compiler ready, Blood 0.0.24 on PATH, Python 3.11+, Rust, C and C++20 compilers, Git, curl, GNU tar, dpkg-deb and the zlib development files. The recorded build used Debian 13. Leave a few GiB free under `.build`.

```sh
python3 -B bench/homepage/media/prepare.py --fetch
python3 -B bench/homepage/media/test_media.py
python3 -B bench/homepage/media/run.py check
python3 -B bench/homepage/media/run.py trial --json .build/media.json
python3 -B bench/homepage/media/run.py replay --json .build/media.json
```

[The input list](sources.json) pins archive, library, header and corpus downloads with SHA-256. Preparation uses `.build/homepage-media-inputs` as a cache and a new `.build/homepage-media` directory for isolated builds. Pass the same `--work DIR` to each command for a new build. To work offline, populate `--cache DIR` with the listed files and omit `--fetch`. No global installation is needed. The generated inputs and native binaries stay local.

## Workers

- Vela and Rust use the same [C adapter](codec.c) for one codec operation per stream or image. Their own drivers schedule calls, read files, manage output buffers and hash results. The native libraries are libdeflate 1.23, libjpeg-turbo 2.1.5 and libwebp 1.5.0. These six rows measure library integration. They cannot establish the speed of a codec implemented in Vela or Rust.
- Blood uses the upstream language drivers with its standard compression and floating-point libraries plus the [image package](https://github.com/anomalyco/blood/tree/41b020de0f8213cccfbd1d538d937ca0eb4b9c1a/pkg/image). The library column uses the upstream C drivers with the same static archives as Vela and Rust, or C++ with fast_float.
- [Vela decimal parsing](floats.vel) starts with batches of up to 256 short fixed-point lines. On AVX2 processors, a [fixed-point scanner](../../../packages/vela/native/x86json.vel) checks a four-byte prefix and the next 16 bytes independently for numbers with one to three digits before the point. Other forms and shorter buffers take the regular path. At the first partial batch it switches to a [decimal reader](../../../packages/vela/native/x86parsefloat.vel) that also accepts longer fractions and exponents. It estimates the value from up to 19 significant digits. When a suffix could change rounding, it compares the remaining digits to the exact midpoint, in blocks of up to 16 digits. AVX2 hosts can check packed digits, with a scalar path on older CPUs. Both readers stop before an incomplete line. The original line reader and the [exact converter](../../../packages/vela/bootstrap/core/decimal.vel) handle other spellings and unresolved cases. Invalid bytes, unconsumed suffixes and non-finite results are rejected. Rust uses its standard binary64 parser. Parsing includes line handling and digest accumulation in each language.

## What gets checked

- Canada has 111,126 coordinate values. The generated mixed-precision input has 500,000 values including long decimals and rounding boundaries. The drivers and Python agree on count, XOR and wrapping sum of the binary64 bit patterns. Outside the timed run, `test_media.py` invokes the Vela driver with `--bits` and compares each of the 611,126 bit patterns to Python’s conversion in input order.
- The upstream synthetic photo is a 4:2:0 JPEG at quality 85. The synthetic user interface is lossless WebP (VP8L). For both, all four drivers must produce byte-identical 3840 × 2160 RGBA8 output. The timed commands decode ten times and hash the first frame with FNV-1a. JPEG uses full pixel hashing here, a stricter check than the upstream lossy mode.
- Each zlib level runs once over the twelve Silesia members in name order, 211,938,580 raw bytes. Python’s zlib decompresses each validation stream and checks it against its entire original file. The three libdeflate callers also have to agree on encoded bytes. Blood may choose a different encoding. Timed runs check encoded sizes without writing output.
- Inflate reads both the originals and the same twelve libdeflate level 6 streams in each process. It performs three passes and checks decoded sizes and the first pass’s FNV-1a digest.

Vela loads every input before the first codec call. The file adapter checks the size of each open regular file and reads directly into the caller’s buffer. It retries interrupted or partial reads and checks for a premature end or an extra byte. For compression it retains all original bytes. For inflate it reads each original in full through a reusable 512 KiB window of the 64 MiB output buffer and keeps its length. It stores all compressed bytes separately for the three passes. The shared adapter fills the entire output buffer before processing starts. Vela requests transparent huge pages for large stream buffers on Linux and uses ordinary pages if the hint is unavailable. The Vela compression driver also asks Linux to back libdeflate workspaces of 512 KiB to 2 MiB with a 2 MiB page. This allocator applies to the dedicated compressor process. Rust uses the library’s default allocator. All reads and buffer setup remain inside the measured process.

The self-hosted native bridge copies a byte view to give it a length prefix. To avoid a full stream copy on every pass, Vela lends the entire input buffer to a [range check](span.c) with the start and exclusive end of one member. The adapter verifies both offsets before passing that exact byte range to the same codec function as Rust. The image drivers still pass one complete image per call.

## Sampling and replay

`check` validates the full fixtures and records answers in `checks.json`. `trial` verifies build and input hashes before and after the run. Each sample starts a new process and includes startup, input reads, allocation, codec or parser work, validation output and teardown. No file caches are flushed. A balanced four-way Latin square rotates execution order and all workers in one round share a single logical CPU. Images and Canada run eight rounds each. The other cases run four each.

The report records elapsed and child CPU nanoseconds. Replay checks source and input provenance, workload sizes, answer digests, sample counts, order and elapsed medians. It prints milliseconds per complete command. Replay uses the tracked sources at the measured revision and requires no compiler or network access. Rerun `check` with the build to validate actual output bytes again.
