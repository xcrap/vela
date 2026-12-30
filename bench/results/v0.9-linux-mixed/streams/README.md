# Streaming JSON on Linux x86-64

We ran [self-hosted Vela `88fc43c`](https://github.com/xcrap/vela/commit/88fc43cc1ee0cc464bfe1e5e4c8a53099a055d4d), Blood 0.0.24, Rust 1.101.0 and simdjson On Demand on the same host. The [four-way report](wall.json) records process times, pass counts, the 13 counters, hashes and the order of every trial. This table divides the median by the number of complete traversals. Each pass includes a share of startup and file loading.

| Input | Passes | Vela (ms) | Blood (ms) | Rust (ms) | simdjson (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018.json | 20 | 11.427 | 7.322 | 10.588 | 9.948 |
| canada.json | 20 | 16.028 | 4.672 | 13.132 | 6.695 |
| citm_catalog.json | 30 | 4.212 | 1.709 | 3.200 | 1.978 |

## Changes and checks

The [Vela worker](../../../homepage/streams/stream.vel) walks objects and arrays with an explicit stack and hashes decoded UTF-8 bytes. On Linux x86-64, SSE2 finds the ends of spans. A loop folds eight ordinary bytes at a time in the original order, with individual checks for short tails and escapes. One scan now collects a fixed-point magnitude, its width and the number of fractional digits. The worker shares an exact table of powers of ten across all numbers. Exponents, larger inputs and syntax errors still go through the full number reader. The worker counts duplicate keys, limits nesting to 128 and rejects escaped NUL.

The other three binaries match the [previous run](../../v0.9-linux-simd/streams/README.md). Blood uses its Pull reader, Rust uses serde_json with float_roundtrip and simdjson reuses its On Demand parser. Python computes the full answer independently, preserving duplicate keys. Every preflight and timed command has to match. A balanced schedule rotates all four programs over 12 trials, with each program occupying each position three times.

The [separate comparison](paired.json) alternates two Vela versions on each of the same files for 12 pairs. See the [changes by workload](../README.md#matched-vela-builds) for the medians and pair counts. The previous binary comes from the earlier four-way run. All three stream workers from the other languages also retain their original executable hashes.

## Follow-up on the JSON streams

The first paired GSoC measurement showed a 17.4% increase in elapsed time. The new reader took less time on just four of twelve pairs. To check how much of that difference held up, we repeated **all three streams** with both Vela binaries on one logical CPU. We kept the original results in the main comparison.

Each cell gives the median milliseconds per traversal. The [follow-up samples](clocks.json) include both elapsed time and the child process’s user and system CPU time. Both clocks cover startup, file reads and output. CPU time excludes time waiting to run. The two clocks cover the same invocations in this second run.

| Input | Clock | Before | After | Change | Lower after |
| --- | --- | ---: | ---: | ---: | ---: |
| gsoc-2018.json | CPU | 10.7696 | 9.3765 | -12.9% | 8/12 |
| gsoc-2018.json | Elapsed | 10.8888 | 9.4328 | -13.4% | 9/12 |
| canada.json | CPU | 20.9619 | 13.6851 | -34.7% | 12/12 |
| canada.json | Elapsed | 21.1776 | 14.4250 | -31.9% | 12/12 |
| citm_catalog.json | CPU | 4.2794 | 3.6032 | -15.8% | 11/12 |
| citm_catalog.json | Elapsed | 4.3139 | 3.6310 | -15.8% | 11/12 |

Replay the follow-up with `python3 -B bench/results/v0.9-linux-mixed/streams/clocks.py`. The [script](clocks.py) checks the original report’s hash. To repeat the measurements, build both workers as below and add `--run "$d" --paired "$d/paired.json" --report "$d/clocks.json"`. Both executable hashes, input hashes, pass counts, and output counters must match the specified paired run.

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
git archive 5a01744 | tar -xf - -C "$d/before"
(cd "$d/before" && python3 -B "$b/build.py" "$d/base-build" --vela-only)
cp "$d/base-build/vela-json" "$d/baseline"
python3 -B "$b/run.py" "$d" --compare --wall "$d/paired.json"
```

Replay the saved order, medians and ratios offline with `python3 -B bench/results/v0.9-linux-mixed/streams/replay.py`. Add `--data "$d"` only when the exact original executables and inputs are available to verify their hashes and recompute each answer.
