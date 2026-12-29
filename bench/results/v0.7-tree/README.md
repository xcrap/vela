# Vela 0.7.0-dev · Compile cost of the shared syntax tree

Both compilers now keep a file's syntax tree in one array of 64-bit words, which the Rust and the Vela parser write directly. These tables compare them with the previous commit, 8c0845e. They measure the compiler itself. The generated programs did not change: both compilers give the same assembly, maps, diagnostics and edits as before for every program in the checkout and about 26,000 generated or malformed ones.

Tested locally on Apple M4 Pro, macOS 27.2.1 and Rust 1.98.1. Each figure is the minimum of nine runs that alternate between the two compilers, taken with `/usr/bin/time -l`. Other programs were running, which is why the comparison uses retired instructions. Times include starting the process and exclude launcher checks, the assembler and linking. The median was up to 9% above the minimum in the seed table and up to 0.6% in the other, so treat small changes in the seed table as noise.

## Rust seed

The [measurements](seed.json) compare the compiler that `./vela` uses by default.

| Input | Phase | Million instructions | Change | Fastest run, ms | Peak memory, MB |
| --- | --- | ---: | ---: | ---: | ---: |
| Start the compiler | none | 18.9 → 18.9 | +0.1% | 4.4 → 4.4 | 1.3 → 1.3 |
| Islands | check | 20.8 → 20.8 | -0.1% | 5.2 → 5.4 | 1.4 → 1.4 |
| Islands | asm | 21.7 → 20.0 | -7.8% | 5.6 → 5.4 | 1.4 → 1.4 |
| Notebook | check | 29.5 → 27.7 | -6.2% | 6.2 → 6.0 | 2.8 → 2.6 |
| Notebook | asm | 38.7 → 36.1 | -6.7% | 6.9 → 6.8 | 3.7 → 3.6 |
| Full suite | check | 54.2 → 53.0 | -2.2% | 8.7 → 8.4 | 5.1 → 4.6 |
| Full suite | asm | 79.8 → 79.8 | -0.0% | 10.3 → 10.0 | 6.5 → 5.7 |
| HTTP example | check | 395.2 → 328.4 | -16.9% | 35.0 → 29.5 | 48.2 → 36.5 |
| HTTP example | asm | 680.7 → 611.3 | -10.2% | 55.8 → 49.5 | 59.7 → 47.9 |

## Stage 1

The [measurements](stage1.json) compare the compiler linked with the Vela modules, 28 before and 29 now. It still executes more instructions than the seed on the larger programs.

| Input | Phase | Million instructions | Change | Fastest run, ms | Peak memory, MB |
| --- | --- | ---: | ---: | ---: | ---: |
| Start the compiler | none | 17.7 → 17.8 | +0.3% | 4.8 → 4.7 | 1.3 → 1.3 |
| Islands | check | 19.4 → 19.4 | -0.1% | 5.5 → 5.2 | 1.4 → 1.4 |
| Islands | asm | 19.9 → 19.9 | -0.4% | 5.3 → 4.9 | 1.5 → 1.5 |
| Notebook | check | 31.0 → 30.1 | -2.9% | 5.7 → 5.9 | 2.7 → 2.6 |
| Notebook | asm | 38.4 → 37.4 | -2.7% | 7.0 → 6.9 | 3.9 → 3.7 |
| Full suite | check | 61.7 → 58.9 | -4.4% | 8.8 → 8.7 | 5.3 → 4.9 |
| Full suite | asm | 84.8 → 82.0 | -3.3% | 10.7 → 10.2 | 6.6 → 6.0 |
| HTTP example | check | 547.7 → 481.5 | -12.1% | 43.6 → 37.2 | 48.8 → 34.1 |
| HTTP example | asm | 807.1 → 738.4 | -8.5% | 62.5 → 56.0 | 60.3 → 45.7 |

The HTTP example is by far the largest program here, because it includes the server, TLS and QUIC. Checking it gains the most. Very small programs mostly measure process startup, which did not change.
