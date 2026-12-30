# Streaming JSON on Linux x86-64

We ran [self-hosted Vela `4ccd5a5`](https://github.com/xcrap/vela/commit/4ccd5a5b58129d083d9a5cf8ec57a8e4241534d7), Blood 0.0.24, Rust 1.101.0 and simdjson On Demand on the same host. The [four-way report](wall.json) records process times, pass counts, the 13 counters, hashes and the order of every trial. This table divides the median by the number of complete traversals. Each pass includes a share of startup and file loading.

| Input | Passes | Vela (ms) | Blood (ms) | Rust (ms) | simdjson (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018.json | 20 | 12.533 | 8.300 | 9.902 | 10.111 |
| canada.json | 20 | 28.370 | 4.224 | 10.623 | 5.578 |
| citm_catalog.json | 30 | 8.886 | 1.415 | 2.656 | 1.962 |

## Changes and checks

The [Vela worker](../../../homepage/streams/stream.vel) walks objects and arrays with an explicit stack. It hashes decoded UTF-8 bytes as it reads them, checks short tails byte by byte and validates full eight-byte groups before using them. It retains duplicate keys in the counters. Where possible it builds the coefficient while checking the number grammar. Long tokens and exponents call the compiler’s range reader. The worker limits nesting to 128 and rejects escaped NUL.

The other three binaries match the [previous run](../../v0.9-linux-homepage/streams/README.md). Blood uses its Pull reader, Rust uses serde_json with float_roundtrip and simdjson reuses its On Demand parser. Python computes the full answer independently, preserving duplicate keys. Every preflight and timed command has to match. A balanced schedule rotates all four programs over 12 trials, with each program occupying each position three times.

The [separate comparison](paired.json) alternates two Vela versions on each of the same files for 12 pairs. See the [changes by workload](../README.md#matched-vela-builds) for the medians and pair counts. The previous binary comes from the earlier four-way run. The dashboard compares the two medians. The replay also shows the median of the individual pair changes, which weights each pair equally.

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

To repeat the before-and-after run, build the original driver and library in a fresh checkout. Run the following in the same shell as the first build.

```sh
mkdir "$d/before"
git archive 0e6f7a1 | tar -xf - -C "$d/before"
(cd "$d/before" && python3 -B "$b/build.py" "$d/base-build" --vela-only)
cp "$d/base-build/vela-json" "$d/baseline"
python3 -B "$b/run.py" "$d" --compare --wall "$d/paired.json"
```

Replay the saved order, medians and ratios offline with `python3 -B bench/results/v0.9-linux-decimal/streams/replay.py`. Add `--data "$d"` only when the exact original executables and inputs are available to verify their hashes and recompute each answer.
