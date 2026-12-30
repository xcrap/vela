# Streaming JSON on Linux x86-64

We ran [self-hosted Vela `0c3a7cf`](https://github.com/xcrap/vela/commit/0c3a7cf89b8ca84ef35ba3534d1d584842dfd364), Blood 0.0.24, Rust 1.101.0 and simdjson On Demand on the same host. The [four-way report](wall.json) records process times, pass counts, the 13 counters, hashes and the order of every trial. This table divides the median by the number of complete traversals. Each pass includes a share of startup and file loading.

| Input | Passes | Vela (ms) | Blood (ms) | Rust (ms) | simdjson (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018.json | 20 | 11.760 | 8.777 | 13.297 | 9.692 |
| canada.json | 20 | 23.922 | 4.168 | 11.039 | 5.847 |
| citm_catalog.json | 30 | 5.037 | 1.493 | 3.259 | 1.937 |

## Changes and checks

The [Vela worker](../../../homepage/streams/stream.vel) walks objects and arrays with an explicit stack and hashes decoded UTF-8 bytes. On x86-64 Linux, the JSON reader scans full 16-byte blocks with SSE2. Short tails and exceptional characters go through bounded scalar checks. The reader also provides a portable implementation. The worker counts duplicate keys, limits nesting to 128 and rejects escaped NUL. Where possible it builds the coefficient while checking the number grammar. Long tokens and exponents call the compiler’s range reader.

The other three binaries match the [previous run](../../v0.9-linux-decimal/streams/README.md). Blood uses its Pull reader, Rust uses serde_json with float_roundtrip and simdjson reuses its On Demand parser. Python computes the full answer independently, preserving duplicate keys. Every preflight and timed command has to match. A balanced schedule rotates all four programs over 12 trials, with each program occupying each position three times.

The [separate comparison](paired.json) alternates two Vela versions on each of the same files for 12 pairs. See the [changes by workload](../README.md#matched-vela-builds) for the medians and pair counts. The previous binary comes from the earlier four-way run. All three stream workers from the other languages also retain their original executable hashes.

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
git archive c65a370 | tar -xf - -C "$d/before"
(cd "$d/before" && python3 -B "$b/build.py" "$d/base-build" --vela-only)
cp "$d/base-build/vela-json" "$d/baseline"
python3 -B "$b/run.py" "$d" --compare --wall "$d/paired.json"
```

Replay the saved order, medians and ratios offline with `python3 -B bench/results/v0.9-linux-simd/streams/replay.py`. Add `--data "$d"` only when the exact original executables and inputs are available to verify their hashes and recompute each answer.
