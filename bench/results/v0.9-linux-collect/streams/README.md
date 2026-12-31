# Streaming JSON on Linux x86-64

We ran [self-hosted Vela `d6c3b3f`](https://github.com/xcrap/vela/commit/d6c3b3fe0a3a689adaee521d9f850b49a61262c4), Blood 0.0.24, Rust 1.101.0 and simdjson On Demand on the same host. The [four-way report](wall.json) records process times, pass counts, the 13 counters, hashes and the order of every trial. This table divides the median by the number of complete traversals. Each pass includes a share of startup and file loading.

| Input | Passes | Vela (ms) | Blood (ms) | Rust (ms) | simdjson (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018.json | 20 | 8.215 | 6.668 | 7.917 | 6.524 |
| canada.json | 20 | 15.279 | 3.362 | 10.716 | 8.694 |
| citm_catalog.json | 30 | 5.034 | 1.519 | 3.796 | 2.506 |

## Changes and checks

The [Vela worker](../../../homepage/streams/stream.vel) walks objects and arrays with an explicit stack and hashes decoded UTF-8 bytes. On Linux x86-64, SSE2 finds the ends of spans. A loop folds eight ordinary bytes at a time in the original order, with individual checks for short tails and escapes. The walker now dispatches object keys and string values through the same code. It allocates a four-byte scratch buffer only for a token with an escape. The string hash continues across every decoded escape. The reader distinguishes a pending key from a pending value and checks separators, even after nested objects. The x86-64 whitespace reader can consume a single space, tab, LF or CR without setting up a vector scan.

The fixed-point reader groups four fractional digits at a time on x86-64. It reads a word only inside the available input and the lookahead limit. The first partial group returns to the byte loop without advancing the cursor. Signs and negative zero survive conversion. Exponents, long magnitudes and syntax errors still go through the full number reader. The walker shares an exact table of powers of ten across all numbers. It retains duplicate keys, limits nesting to 128 and rejects escaped NUL.

The other three binaries match the [previous run](../../v0.9-linux-vectors/streams/README.md). Blood uses its Pull reader, Rust uses serde_json with float_roundtrip and simdjson reuses its On Demand parser. Python computes the full answer independently, preserving duplicate keys. Every preflight and timed command has to match. A balanced schedule rotates all four programs over 12 trials, with each program occupying each position three times.

The [separate comparison](paired.json) alternates two Vela versions on each of the same files for 12 pairs. See the [changes by workload](../README.md#matched-vela-builds) for the medians and pair counts. The previous binary comes from the earlier four-way run. All three stream workers from the other languages also retain their original executable hashes.

## Follow-up on the JSON streams

We repeated all three streams on one logical CPU. Each binary read the original input and returned the same 13 counters on each run. The dashboard shows both sets of elapsed-time results.

Each cell gives the median milliseconds per traversal. The [follow-up samples](clocks.json) include both elapsed time and the child process’s user and system CPU time. Both clocks cover startup, file reads and output. CPU time excludes time waiting to run. The two clocks cover the same invocations in this second run.

| Input | Clock | Before | After | Change | Lower after |
| --- | --- | ---: | ---: | ---: | ---: |
| gsoc-2018.json | CPU | 15.7139 | 17.5173 | +11.5% | 5/12 |
| gsoc-2018.json | Elapsed | 15.7957 | 17.6359 | +11.7% | 5/12 |
| canada.json | CPU | 16.8816 | 12.9941 | -23.0% | 12/12 |
| canada.json | Elapsed | 17.6500 | 13.0567 | -26.0% | 12/12 |
| citm_catalog.json | CPU | 4.8388 | 3.6127 | -25.3% | 12/12 |
| citm_catalog.json | Elapsed | 4.8886 | 3.6553 | -25.2% | 12/12 |

Replay the follow-up with `python3 -B bench/results/v0.9-linux-collect/streams/clocks.py`. The [script](clocks.py) checks the original report’s hash. To repeat the measurements, build both workers as below and add `--run "$d" --paired "$d/paired.json" --report "$d/clocks.json"`. Both executable hashes, input hashes, pass counts, and output counters must match the specified paired run.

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
git archive 1934510 | tar -xf - -C "$d/before"
(cd "$d/before" && python3 -B "$b/build.py" "$d/base-build" --vela-only)
cp "$d/base-build/vela-json" "$d/baseline"
python3 -B "$b/run.py" "$d" --compare --wall "$d/paired.json"
```

Replay the saved order, medians and ratios offline with `python3 -B bench/results/v0.9-linux-collect/streams/replay.py`. Add `--data "$d"` only when the exact original executables and inputs are available to verify their hashes and recompute each answer.
