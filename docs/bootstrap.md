# Building part of Vela with Vela

The [scanner](../packages/vela/bootstrap/scanner.vel) implements two routines used by the compiler's lexer. One scans ASCII words. The other skips whitespace and line comments while recording whether the next token starts on a new line. Each routine borrows source bytes with an explicit length. Empty slices, trailing slashes and comments containing UTF-8 are legal.

Run these commands from the repository root on Apple Silicon or native GNU/Linux ARM64 with the [build dependencies](../README.md#run-a-project) and Python 3.9 or later.

```sh
./vela bootstrap
.build/vela-bootstrap check examples/islands/main.vel --json
.build/vela-bootstrap run examples/islands/main.vel
```

1. The ordinary driver uses the [assembly scanner](../packages/vela/src/scan.s) and compiles the Vela scanner to assembly.
2. The launcher assembles that output and links it with the Rust frontend and backend to produce a second compiler. On Linux the two scanner exports use the C names expected by the lexer.
3. The [checks](../packages/vela/bootstrap/check.py) compare the two scanners directly on 19,948 byte slices. They include all byte values, truncated inputs and bytes beyond the declared length.
4. The second compiler compiles its own scanner. The generated assembly must match byte for byte. Both compilers must also produce identical assembly for Islands, Tokens and the complete 41-workload program.

Only after these checks pass does the launcher replace `.build/vela-bootstrap`. The usual `./vela` driver stays available and continues to run the performance comparisons. Run the bootstrap command again after a compiler change to refresh the second driver. The scanner is the first component written in Vela. The parser, type checker, optimizer and code generator still require Rust.
