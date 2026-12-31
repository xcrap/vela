# Streaming JSON on Linux x86-64

We ran [self-hosted Vela `dadc86d`](https://github.com/xcrap/vela/commit/dadc86d2896a9be53ceafa82b24f49b98641b936), Blood 0.0.24, Rust 1.101.0 and simdjson On Demand on the same host. The [four-way report](wall.json) records process times, pass counts, the 13 counters, hashes and the order of every trial. This table divides the median by the number of complete traversals. Each pass includes a share of startup and file loading.

| Input | Passes | Vela (ms) | Blood (ms) | Rust (ms) | simdjson (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| gsoc-2018.json | 20 | 8.334 | 6.608 | 7.740 | 7.615 |
| canada.json | 20 | 11.294 | 3.559 | 8.115 | 4.371 |
| citm_catalog.json | 30 | 3.041 | 1.332 | 2.612 | 1.566 |

## Changes and checks

The [Vela worker](../../../homepage/streams/stream.vel) walks objects and arrays with an explicit stack and hashes the decoded UTF-8 bytes in order. On Linux x86-64 it checks 16 bytes at a time for quotes, backslashes and control characters. It hashes each ordinary block before advancing, then handles the final run in groups of eight and individual bytes. The seed and multiplier remain inputs. A single four-byte buffer per traversal holds the decoded bytes of a Unicode escape. Simple escapes such as a newline go straight into the hash. Consecutive escapes avoid a scan of the empty span between them.

The fixed-point reader groups four fractional digits at a time on x86-64. It reads a word only inside the available input and the lookahead limit. The first partial group returns to the byte loop without advancing the cursor. Signs and negative zero survive conversion. Exponents, long magnitudes and syntax errors still go through the full number reader. The walker shares an exact table of powers of ten across all numbers. It retains duplicate keys, limits nesting to 128 and rejects escaped NUL.

The other three binaries match the [previous run](../../v0.9-linux-locality/streams/README.md). Blood uses its Pull reader, Rust uses serde_json with float_roundtrip and simdjson reuses its On Demand parser. Python computes the full answer independently, preserving duplicate keys. Every preflight and timed command has to match. A balanced schedule rotates all four programs over 12 trials, with each program occupying each position three times.

The [separate comparison](paired.json) alternates two Vela versions on each of the same files for 12 pairs. See the [changes by workload](../README.md#matched-vela-builds) for the medians and pair counts. The previous binary comes from the earlier four-way run. All three stream workers from the other languages also retain their original executable hashes.

## Follow-up on the JSON streams

We repeated all three streams on one logical CPU. Each binary read the original input and returned the same 13 counters on each run. The dashboard shows both sets of elapsed-time results.

Each cell gives the median milliseconds per traversal. The [follow-up samples](clocks.json) include both elapsed time and the child process’s user and system CPU time. Both clocks cover startup, file reads and output. CPU time excludes time waiting to run. The two clocks cover the same invocations in this second run.

| Input | Clock | Before | After | Change | Lower after |
| --- | --- | ---: | ---: | ---: | ---: |
| gsoc-2018.json | CPU | 8.3632 | 7.1738 | -14.2% | 7/12 |
| gsoc-2018.json | Elapsed | 8.4973 | 7.2588 | -14.6% | 8/12 |
| canada.json | CPU | 11.5522 | 10.9820 | -4.9% | 6/12 |
| canada.json | Elapsed | 11.7248 | 11.0850 | -5.5% | 6/12 |
| citm_catalog.json | CPU | 3.5603 | 3.4388 | -3.4% | 6/12 |
| citm_catalog.json | Elapsed | 3.6049 | 3.4792 | -3.5% | 6/12 |

Replay the follow-up with `python3 -B bench/results/v0.9-linux-lifetimes/streams/clocks.py`. The [script](clocks.py) checks the original report’s hash. To repeat the measurements, build both workers as below and add `--run "$d" --paired "$d/paired.json" --report "$d/clocks.json"`. Both executable hashes, input hashes, pass counts, and output counters must match the specified paired run.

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
git archive 1d1dc25 | tar -xf - -C "$d/before"
(cd "$d/before" && python3 -B "$b/build.py" "$d/base-build" --vela-only)
cp "$d/base-build/vela-json" "$d/baseline"
python3 -B "$b/run.py" "$d" --compare --wall "$d/paired.json"
```

Replay the saved order, medians and ratios offline with `python3 -B bench/results/v0.9-linux-lifetimes/streams/replay.py`. Add `--data "$d"` only when the exact original executables and inputs are available to verify their hashes and recompute each answer.
