# JSON stream traversal on Linux

This run follows the [stream workload](https://github.com/anomalyco/blood-benchmarks/tree/510e46f8465c8fdc10e6c19ef990510a5fadd637/benches/json) at `510e46f`. We ran the comparison at [Vela `e2db037`](https://github.com/xcrap/vela/commit/e2db03799392da64f5bf89a3e4f2388691dbcc97). Each command reads a pinned JSON file once, traverses the entire document the indicated number of times without a DOM and prints one checksum line. The [four-way report](wall.json) gives all individual wall times and binary hashes. The figures below are median milliseconds for one process, including startup, file access and output.

| Document | Passes | Vela | Blood | Rust | simdjson |
| --- | ---: | ---: | ---: | ---: | ---: |
| GSoC 2018 | 20 | 1604.51 | 154.61 | 182.08 | 172.33 |
| Canada | 20 | 1280.14 | 78.40 | 215.08 | 133.03 |
| CITM catalog | 30 | 786.33 | 47.19 | 86.99 | 70.06 |

Blood had the lowest median for all three files. Vela had the highest median in each case. The results describe full traversal and checksum work, including decimal conversion for Canada and string decoding for GSoC.

## Work and checks

- The [driver](../../../homepage/streams/run.py) checks stdout before measurement and again after each command. A separate Python decoder preserves duplicate keys and computes ten structure and decoded byte counts, sums of FNV-1a hashes over decoded UTF-8 keys and strings, and the sum of IEEE-754 binary64 bit patterns. Sums wrap at 64 bits.
- Vela 0.9.0-dev uses the standalone JSON module’s token scanners, a recursive walk and direct hashing of unescaped spans. Escaped text is decoded before hashing. The driver rounds decimal ratios with an integer remainder and uses the compiler’s exact decimal reader for long tokens and exponents. Vela limits nesting to 128 and rejects NUL.
- Blood 0.0.24 uses the upstream `std.json.Pull` implementation with a reusable byte buffer. The build extracts the upstream Pull entry and drops unrelated DOM and typed modes. Rust 1.101.0 uses a streaming `serde_json` 1.0.157 visitor with `float_roundtrip`. The unmodified upstream C++ driver uses simdjson v5.4.1 On Demand with the same parser reused for every pass.
- The [builder](../../../homepage/streams/build.py) verifies the upstream sources and [data](https://github.com/simdjson/simdjson-data/tree/4197c425e857f0ec38e89822fdd0bd9ea21f4daf/jsonexamples) by SHA-256. Rust, Blood and C++ target x86-64-v3 with thin LTO. The Clang 19.1.7 build enables PCLMUL. simdjson reported `active=icelake builtin=haswell`. Vela uses its standard Linux x86-64 build.
- The machine was a shared Linux x86-64 VM on AMD EPYC 9V74. The 12 trials ran serially. Every implementation ran three times in each position and followed each other implementation three times. The 144 four-way commands and 72 paired commands all matched the oracle. These descriptive times are separate from the strict CPU suites. This host, toolchains and current byte-hashing workload differ from Blood’s historical results.

## Vela before and after

The [paired run](paired.json) alternated the order of the same Vela driver before and after [the library change](https://github.com/xcrap/vela/commit/205e5898b45de2b7fd74d79479dec926bea1a170). Each change is the median of 12 matched ratios minus one. A negative value means less elapsed time.

| Document | Before (ms) | After (ms) | Paired change | Faster after |
| --- | ---: | ---: | ---: | ---: |
| GSoC 2018 | 2579.95 | 1482.53 | −42.22% | 12/12 |
| Canada | 1253.77 | 1192.18 | −3.93% | 8/12 |
| CITM catalog | 749.51 | 784.71 | +8.64% | 6/12 |

GSoC benefited in every pair. It has about 2.8 MB of decoded string values per pass. Canada has only 37 decoded string bytes and spends much of its traversal on 111,126 numbers. CITM had a higher paired median and split the trials evenly. The smaller differences on Canada and CITM do not establish a consistent direction.

The wider scan checks complete eight-byte spans for quotes, backslashes and control bytes. Short tails retain byte checks. The change also avoids a second validation walk when indexing an object, with rollback on failure. The streaming driver never builds an index, so these rows only exercise the quoted-string change.

## Reproduce

From the checkout root, use the self-hosted Vela compiler, Blood 0.0.24, Python 3, Rust and Cargo, Clang with LLD, Git and curl. Set `CXX` to a Clang C++ command if needed. The first build fetches pinned inputs, sources and Cargo dependencies into a private work directory and the local Cargo cache. Keep that directory outside the tracked sources.

```sh
b=bench/homepage/streams
export CXX="clang++ -fuse-ld=lld"
d="$PWD/.build/streams"
python3 -B "$b/build.py" "$d" --fetch
python3 -B "$b/test_streams.py" "$d"
python3 -B "$b/run.py" "$d"
python3 -B "$b/run.py" "$d" --wall "$d/wall.json"
```

To repeat the before-and-after run, build the original driver and library in a fresh checkout. The baseline revision is the parent of the library change. Run the following in the same shell as the first build.

```sh
mkdir "$d/before"
git archive 6931fe9 | tar -xf - -C "$d/before"
(cd "$d/before" && python3 -B "$b/build.py" "$d/base-build" --vela-only)
cp "$d/base-build/vela-json" "$d/baseline"
python3 -B "$b/run.py" "$d" --compare --wall "$d/paired.json"
```

Replay the saved order, medians and ratios offline with `python3 -B bench/results/v0.9-linux-homepage/streams/replay.py`. Add `--data "$d"` only when the exact original executables and inputs are available to verify their hashes and recompute each answer.
