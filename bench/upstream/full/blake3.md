# BLAKE3 provider for the full suite

The BLAKE3 row hashes the complete 16 MiB input with a single native call sequence on one thread. The Vela worker passes the buffer to the C adapter, which initializes a new hasher, updates it and finalizes 32 bytes. Vela folds every digest byte into the pinned answer. Buffer preparation stays outside the timer for all three languages.

## Source and scheduling

The [build helper](blake3_build.py) reads BLAKE3 1.8.9 from the offline Cargo cache shared with the Rust build. It requires little-endian Apple Silicon, the exact version and a matching digest of the two headers and four C files. A mismatch selects the stock provider. The helper works in a private build directory. It leaves Cargo’s files and the Rust and Blood builds untouched. The report records the selected variant in `environment.blake3_provider`.

On the eligible path, the helper increases both the batch capacity and the dispatch width from four to eight inputs. The [paired loop](native/blake3_pairs.h) keeps two independent groups of four in flight. It alternates calls to the library’s existing NEON round function, so the processor can schedule instructions from one group while the other waits for operands. Each group keeps its own state. The second group advances the chunk counter only when the library requests incrementing counters. The original four-input and single-input paths process the tail.

The provider retains the upstream rounds, tree construction, public header, output order and finalization. This is native library scheduling specific to the comparison worker. Ordinary Vela programs do not automatically link the library. Results measure the combined port and library.

## Verification

Run the functional checks from the Vela repository root with the locked dependencies cached locally.

```sh
python3 -B bench/upstream/full/test_blake3.py -v
python3 -B bench/blake3-control/provider_check.py
```

The [API tests](test_blake3.py) compare the stock and paired providers, including known answers, short tails, unaligned buffers, separate updates, keyed and derive-key calls, extended output and seeks. They also check the source fallback. The [sanitizer harness](../../blake3-control/provider_check.c) checks exact allocations and the entire output against a separately compiled stock executable using AddressSanitizer and UndefinedBehaviorSanitizer.

The [earlier C control](../../blake3-control/README.md) measured the original four-input implementation. The [new results](../../results/v0.6-native/README.md) retain those build distinctions and the measurements before and after the provider change.

The paired loop adapts the BLAKE3 project’s C implementation under its CC0 1.0 option. See `LICENSE_CC0` in the pinned source distribution.
