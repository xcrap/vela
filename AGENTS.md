# Vela project intent

Vela is a native systems language for people and coding agents. Source files use `.vel` and the command is `./vela`. Preserve the clarity that motivated the language. Ordinary code should read naturally, the compiler should infer local types, and ownership transfers and mutation should be visible at their call sites. Make the consequences of a mistake understandable from one diagnostic.

Our performance goal is to beat optimized Blood and Rust on every measured workload. Correct execution comes first. A miscompile invalidates any timing advantage. Preserve explicit bounds checks, ownership and the documented wrapping semantics. Improve general code generation and leave an ordinary fallback for any transformation whose preconditions cannot be established.

## Workspace repositories

Use `main` for current development. Before starting work in a clean checkout, run `./tools/update-main.sh` to fast-forward the parent and check out the matching package revisions. Preserve local changes and coordinate updates through Git.

Keep the compiler, standard library, JSON, language tests, shared benchmark harnesses, results and site here. HTTP, Web, UI, SQLite and each standalone app are [independent repositories](docs/workspace.md) checked out at pinned revisions. Inspect `git -C PATH status` before editing a package. Commit and publish package changes in their own repository before updating the parent pin. Work from the workspace root for compiler commands.

## Where to start

1. Read [README.md](README.md) and run `./vela run examples/islands/main.vel`. This small program uses modules, records, UTF-8 text, byte iteration and heap storage.
2. Read [the primer](docs/primer.md) before writing Vela. Run `./vela brief FILE` before editing a `.vel` file and `./vela check FILE --json` after. `./vela map FILE --json` has the complete index. For an agent client, see [the MCP guide](tools/README.md).
3. Reproduce a problem with the smallest program possible. Add a regression test that fails for the original reason, including a bad input or boundary case when relevant.

## Code map

Compiler paths starting with `src/` are relative to [packages/vela](packages/vela/). All other paths start at the repository root. Start with the [package](packages/README.md) you are changing and its consumers.

- `src/scan.s`, `src/parse.rs`, `src/parse/`, `src/ast.rs`, `src/tree.rs` and `src/project.rs` handle source text, syntax and sibling or local package imports. The Rust and Vela parsers write the same flat tree of 64-bit words, described in `src/tree.rs`. When you add a node kind, update `bootstrap/tree.vel`, the checks in `bootstrap/names.vel` and the reader in `bootstrap/names_cases.py`. Keep diagnostics tied to the correct file and character column. [The bootstrap scanner](packages/vela/bootstrap/scanner.vel) implements word scanning and whitespace and comment handling in Vela. Run `VELA_DRIVER=reference ./vela bootstrap` to compare it with the assembly implementation and verify both rebuilds. Use `VELA_STAGE=2` to exercise the modules built by stage 1.
- `src/names.rs` with `src/names/` replaces constants and enum cases with their literals before type checking. `src/lower/matches.rs` checks that a `match` covers its enum and lowers it to the branches of an `if` chain.
- `src/lower.rs` with `src/lower/` checks types, assigns ownership and emits cleanup along each exit. Keep string references alive across assignments, calls and returns. Preserve exclusive buffer borrows and invalidate the source after a move. See [typed results](docs/typed-results.md), [owned buffers](docs/bytes.md) and [vectors](docs/vectors.md) for the return and borrow rules.
- `src/ir.rs`, `src/opt.rs` and `src/arm.rs` model operations, optimize and emit Darwin ARM64. Keep passes in `src/opt/` and target-specific helpers in `src/arm/`. `src/runtime.s`, `src/decimal.s` and `src/numbers.s` contain hand-written assembly. `src/runtime.rs` embeds assembly from `src/core.c`, `src/runtime/` and the SQLite adapter. The compiler embeds HTTP as Vela source. Compare optimized output with a simple reference on zero-length, nonaligned, overflowing and aliasing cases.
- `src/recover.rs`, `src/recover/` and `src/lower/recover.rs` look for further errors after the ordinary check has rejected a program. They never decide that a program is valid. `src/report.rs` prints the errors and `src/fix.rs` applies exact edits. Offer an edit only if the corrected program cannot check and mean something else, and add its case to `KINDS` in `packages/vela/tests/fixes.py`. Print a hint for everything else.
- `src/arm/faults.rs` prints the place of a failed runtime check. Keep this work out of the hot path. After changing it, compare two compilers with `python3 -B bench/hot_code.py OLD NEW`.
- `src/inspect.rs`, `src/inspect/` and `tools/agent.py` expose the checked program to agents before optimization. Keep inspection local, read-only and scoped to the requested root. Preserve stable JSON diagnostic codes and test the actual stdio protocol. A module's `// Public` comments decide what a brief shows importers, so update them with the package guide. List each new `module.name` operation of the compiler in `src/inspect/natives.txt`.
- Each library in `packages/` has its own source, tests and guide. Public imports stay independent of package folder names. Keep public package behavior in small `.vel` modules and use runtime helpers for native services. `packages/vela-web/` contains the local web CLI, bridge, tests and a runnable MVC example.
- `apps/` contains standalone programs and matched comparisons. `apps/vela-tokens/report.vel` reads local session formats. Test it only with isolated synthetic homes. `apps/vela-tokens/main.vel` is the separate export benchmark. Never commit personal logs or local caches.
- Keep each concern in a focused file. Prefer local helpers and ordinary fallback paths. When introducing syntax, update diagnostics, the checked index, the primer and editor support together.
- `packages/vela/tests/` includes native code, allocation, differential and agent tests. Update the examples, README and `editors/vscode/` alongside syntax changes.

- [Socket and worker ownership](docs/network.md) spans `src/lower/network.rs` and `src/runtime/net*.c`. Keep worker data process-local. [Reusable jobs](docs/jobs.md) use `src/runtime/net_pool.c` and the cancellation and cleanup cases in `packages/vela/tests/job_pool.py`. [Checked callbacks](docs/callbacks.md) use the ordinary ABI, including stack words. Preserve the explicit opt-in for [native links](docs/native.md) and test [Linux](docs/linux.md) separately from the macOS measurements.

## Website and package sites

Edit the public website in [site/](site/) on `main`. Its contents are served at [xcrap.github.io/vela/](https://xcrap.github.io/vela/). The language guide lives in `site/docs/` and the changelog in `site/changelog/`.

- Keep package landing pages under `site/<slug>/`. Edit the published [HTTP](site/docs/http/) and [Web](site/docs/web/) guides under `site/docs/<slug>/`. The old `site/<slug>/docs/` HTML files forward existing bookmarks. Use relative links that work under the `/vela/` base path.
- Edit guide content in the canonical HTML. For a new guide, add its sidebar entry in `tools/docs_nav.py`. Run `python3 -B tools/build_docs.py` to refresh navigation, redirects and search, then `python3 -B tools/check_docs.py` to verify the result.
- When a package changes its public API or instructions, update its published pages in the same change. Source guides outside `site/` are separate from the published HTML. Keep private files and build tools outside the public directory.
- Run `python3 tools/preview_site.py` from the repository root and check the affected routes at [localhost](http://127.0.0.1:4173/).
- Pushing changes under `site/` to `main` triggers [Publish Vela website](.github/workflows/pages.yml). It deploys the entire directory, including new package sites, through GitHub Pages. Do not push to `gh-pages` or create a separate deployment per package.
- After publishing, check the [workflow run](https://github.com/xcrap/vela/actions/workflows/pages.yml) and the affected live URLs. To republish without editing files, run the workflow manually on `main`.

## How to verify a change

Run `./vela test` for the standalone compiler and `VELA_DRIVER=reference ./vela test` for the reference compiler while iterating. Before reporting a compiler change, run `./vela verify --json .build/candidate.json` from this checkout. This runs the full test suite followed by the strict comparison against both languages. Avoid simultaneous timing runs.

Run `python3 bench/suite.py .build/snapshot` with a fresh output directory for serial comparisons across five languages. Use `python3 bench/upstream/run.py --check` to check the pinned Blood BVR workloads. Time them separately with `--strict --json .build/bvr.json`. For the other comparisons see [bench](bench/README.md), [applications](apps/README.md), [loopback HTTP](https://github.com/xcrap/vela-httpbench/blob/main/README.md), [binary TCP](https://github.com/xcrap/vela-netbench/blob/main/README.md) and [offline token reporting](https://github.com/xcrap/vela-tokens/blob/main/README.md). Never run timing suites in parallel. For the complete pinned 41-row comparison use `python3 bench/upstream/full/run.py --json .build/bvr41.json`, or pass `--full` to the serial suite. Add `--repeat-full --repeat-apps --repeat-web` to include two full runs, two app runs and two sets of matched one-worker and four-worker server measurements. Keep the 41-row descriptive elapsed-time results separate from the strict CPU verdicts. The [native adapter guide](docs/native.md) specifies how foreign functions handle borrowed buffers and owned results.

For a complete repeated snapshot, `python3 bench/audit.py .build/snapshot` recomputes CPU verdicts and elapsed-time medians. To separate machine variation from changes between two Vela versions, use [paired application runs](bench/README.md#compare-two-vela-builds).

Keep equivalent workloads in Vela, Blood and Rust and check their results against the independent C code in `bench/driver.c`. Add matched workloads for new runtime features. Keep inputs, build settings and measurement order comparable. Never key a rewrite on a benchmark name or answer, skip a slow case, weaken a rival or relax a threshold to obtain a pass.

Report every result, including ties and losses. A strict pass requires a repeatable win by at least 3% in median thread CPU time in every comparison. Keep historical JSON measurements intact. Record new snapshots separately with their toolchains and describe any optimizations that materially change how much work is executed. Distinguish runtime, compilation cost and agent tooling latency.
