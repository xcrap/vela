# Building the Vela compiler with Vela

The seed compiler can build a clean checkout with Rust and an assembly scanner. **Stage 1** links seventeen modules written in Vela into a second compiler. They process real source files and compiler data. The seed remains available as an independent reference.

## Use stage 1

Install the [host dependencies](../README.md#run-a-project) and Python 3.9 or later on Apple Silicon or native [GNU/Linux ARM64](linux.md). Linux also needs GNU binutils.

```sh
VELA_STAGE=1 ./vela run examples/islands/main.vel
VELA_STAGE=1 ./vela check examples/closures.vel --json
VELA_STAGE=1 ./vela map examples/islands/main.vel --json
VELA_STAGE=1 ./vela build examples/islands/main.vel -o .build/islands
```

The [launcher](../packages/vela/bootstrap/select.sh) builds and verifies stage 1 on first use and refreshes it when the seed or bootstrap inputs change. Progress goes to standard error. A failed rebuild stops the command before running the requested program. Omit the variable or set `VELA_STAGE=0` for the seed.

Run `./vela bootstrap` to force a rebuild. The launcher replaces `.build/vela-bootstrap` only after all comparisons pass. Calling this executable directly skips freshness checks. Tools that invoke the seed executable by its path keep using that compiler.

## What runs in Vela

| Module | Responsibility |
| --- | --- |
| [Scanner](../packages/vela/bootstrap/scanner.vel) | Scan up to 256 tokens per call and report token spans and line breaks in a bounded input slice. |
| [Literals](../packages/vela/bootstrap/literals.vel) | Check digits, separators, overflow and escapes. Decode integers and bytes and compact string escapes in a borrowed buffer. |
| [Declarations](../packages/vela/bootstrap/declarations.vel) | Check identifiers, imports and declaration order. Drive function signatures, closure headers, parameter lists, field lists and external function endings. |
| [Types](../packages/vela/bootstrap/types.vel) | Parse ordinary and qualified types, buffer suffixes, Result payloads and callback signatures, including scoped callbacks. |
| [Expressions](../packages/vela/bootstrap/expression.vel) | Group operators by precedence, handle parentheses and postfix `?`, choose atoms, resolve member syntax and parse calls, arrays, indexes and closure lists. |
| [Statements](../packages/vela/bootstrap/statements.vel) | Check blocks and line boundaries, assignment targets, move and field writes, indexing, ranges, loop forms and mutation markers. |
| [Integer folding](../packages/vela/bootstrap/integers.vel) | Evaluate 23 operations on constant words. Classify, reverse and invert comparisons. |
| [JSON quoting](../packages/vela/bootstrap/quote.vel) | Escape strings in compiler diagnostics and symbol maps with bounded output writes. |
| [Source positions](../packages/vela/bootstrap/position.vel) | Compute one-based lines and Unicode scalar columns for diagnostics and symbol maps. |
| [Numeric rules](../packages/vela/bootstrap/numbers.vel) | Check signed literal ranges, casts, unary and binary operator rules and division guards. |
| [Small calls](../packages/vela/bootstrap/inline.vel) | Decide which byte helpers and recursive calls can be inlined and account for their instruction cost. |
| [Layout](../packages/vela/bootstrap/layout.vel) | Check record fields and native parameters, compute ABI widths and identify which words need reference management. |
| [Temporary text](../packages/vela/bootstrap/text_slots.vel) | Check uses and escapes, assign bounded stack storage and decide when a release can be removed. |
| [Live intervals](../packages/vela/bootstrap/liveness.vel) | Track register uses through loop back edges, calls and traps, and order intervals by start position. |
| [Immediate emission](../packages/vela/bootstrap/immediates.vel) | Write ARM64 integer constants as bounded sequences of mov, movn, movz and movk instructions. |
| [Registers](../packages/vela/bootstrap/registers.vel) | Assign integer and floating-point registers and reuse spill slots across live intervals. |
| [Loop scheduler](../packages/vela/bootstrap/schedule.vel) | Order register-resident floating-point operations by dependency rank. |

The Rust host loads modules and owns the tokens, syntax tree, diagnostic messages and intermediate representation. It still resolves names, checks moves and borrows, emits cleanup, folds floating-point operations and handles most IR rewrites and ARM64 emission. Both builds require Rust. Native services still use C and assembly.

## How the back end works

The host sends small, typed inputs to Vela. The inliner passes one tag per instruction it can safely copy. Vela decides whether to inline the call and how much budget remains. Rust copies instructions and remaps registers and labels. Unsupported operations keep their ordinary calls.

The host packs each instruction’s register operands and effects into a word stream. Vela extends live ranges across loop branches, groups them by start position with stable register order, and checks for calls in each range. It then assigns registers and reusable spill slots while respecting registers reserved for vector pairs. Rust validates the resulting stack frame. The scheduler uses three loop trips to rank dependencies. It emits one permutation of the original operations, retaining register hazards and divisor checks. The host rejects malformed permutations and keeps the original order.

Bootstrap compares the complete register assignments and scheduled output against the seed on synthetic programs, including spill limits, overlapping lifetimes, repeated operands and 512-instruction loops. A separate probe compares the resulting inlined instructions at both sides of the budget and size limits.

For local formatting expressions, the host classifies uses and Vela determines whether every use stays local. A reassignment, unknown prefix size, escaping reference or exhausted stack budget keeps the ordinary heap path. A join that might outgrow its slot retains the release for its heap fallback.

The main compiler still performs the full checking pass for `check`, including closure bodies and ownership cleanup. It skips optimization after those checks. Code generation and `map` retain the original pass sequence. Darwin indexes the sorted list of runtime symbols once per process.

The bootstrap assembles independent modules in groups of up to four and verifies the same files that were linked. On macOS, the seven C runtime variants build in separate processes. The launcher waits for every variant before linking and publishes a driver only on success.

## How to change the parser

Keep the seed grammar and stage 1 aligned. For example, `a - b - c` groups as `(a - b) - c`. Both parsers limit expression recursion and tree height to 64 and statement depth to 48. A newline before an operator ends an ordinary expression. Inside parentheses that same expression can continue across lines.

The Vela modules borrow slices or an opaque cursor for one synchronous call. The [Rust parser](../packages/vela/src/parse/) keeps ownership of source text and unfinished nodes. Only static grammar spellings cross the callback ABI as NUL-terminated strings. Input text, including embedded NUL test cases, uses explicit lengths. A failing callback stops parsing at the original error.

1. Add valid and malformed cases to the relevant `*_cases.py` file in [bootstrap](../packages/vela/bootstrap/). Include a boundary case and check the failing position.
2. Run `./vela bootstrap`. The two parser hosts compare unreduced syntax trees and diagnostic codes, text and byte offsets. Separate checks cover scanner lengths, integer operations, JSON output capacity and command-line diagnostics.
3. Stage 1 must regenerate every bootstrap module, Islands, Tokens and the 41-workload program with assembly identical to the seed. [Module assembly](../packages/vela/bootstrap/modules.py) keeps ELF runtime helpers private to each object on Linux.
4. Run `VELA_STAGE=1 ./vela test`. On macOS, use `VELA_STAGE=1 ./vela verify --json .build/stage1.json` for the strict CPU comparison. Choose a fresh report path each time.

Runtime comparisons measure the generated programs. They say nothing about how quickly the compiler itself parses a project.

For a wider check, run `python3 packages/vela/tests/bootstrap_programs.py` from the repository root. It compares both drivers on source files in the examples, applications, benchmarks and packages. Some HTTP and Web files depend on generated context and fail when compiled alone. The comparison checks the rejection, including its source location.

The [compiler comparison](../bench/results/v0.6-native/README.md) includes assembly hashes, both strict CPU comparisons and the elapsed results for all 41 workloads.

## Where to move more code

| Area | Next independent change | Reference to keep |
| --- | --- | --- |
| [Statement parsing](../packages/vela/src/parse.rs) | Move the assignment and range decisions into Vela, including the read-only range diagnostic. | Compare trees and diagnostics with the Rust seed. |
| [Syntax trees](../packages/vela/src/ast.rs) | Store one node family in Vela using stable indices and source offsets before migrating ownership checks. | Keep the seed tree and every error path available to the tests. |
| [Lowering](../packages/vela/src/lower/) | Move one family of borrow and cleanup decisions into Vela. | Retain move, borrow and cleanup checks on each exit. |
| [Optimization](../packages/vela/src/opt/) | Extend the integer folder to a pure, bounded transformation with an unchanged fallback. | Compare against the unoptimized program and the C reference. |
| [JSON](../packages/vela-json/) | Move decoded string escape handling into a checked byte writer. | Compare valid UTF-8, surrogate pairs, invalid input and short output buffers. |

Keep host file and socket handles, database handles, native linking and platform-specific assembly behind small adapters. Preserve the independent test implementations while moving application logic into Vela. The [language roadmap](roadmap.md) tracks what HTTP and Web still need from the compiler.
