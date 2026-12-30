# Incremental checks and test selection

The standalone compiler reuses successful checks by default. Use `./vela test --changed` to skip passing tests whose inputs are unchanged. Both commands resolve the entry file and its imports on every run, so a missing import still fails. Vela compares file contents even when timestamps and sizes stay the same.

## Try a body edit

Save this example as `tests/test_total.vel`. A test is a Vela program that returns normally on success and calls `fail` on a failed assertion.

```vela
fn total() -> u64 { return 4 + 6 }
fn double(n: u64) -> u64 { return n + n }

fn main() {
    if total() != 10 { fail("unexpected total") }
}
```

```sh
VELA_INCREMENTAL=trace ./vela check tests/test_total.vel --json
./vela test --changed tests/test_total.vel
```

Change `n + n` to `2 * n` and repeat both commands. The check reports `bodies checked 1` followed by the number reused. The test reports `unchanged` because `main` never calls `double`. Now change `4 + 6` to `4 + 7`. The check still succeeds, but the test runs and fails. Restore `4 + 6` before continuing.

## What a check reuses

When the bundled source matches the last successful check, Vela skips type checking and lowering. After a body edit, Vela reads the declarations again and checks only the changed function bodies, including those in imported modules. A change outside the bodies, such as a new signature, a changed constant or a reordered declaration, forces a full check. Plain text and JSON checks have separate cache entries.

## Select project tests

```sh
./vela test --changed tests
./vela test --all tests
```

Pass one or more files or directories, or omit paths to search the current directory. Each directory must contain at least one `test_*.vel` or `*_test.vel` file directly inside it. Explicit files can have any `.vel` name. The driver stops at the first failure and retries failed tests on the next run.

- Use `--changed` for deterministic tests whose inputs are their Vela sources. An exact match skips compilation and execution. If the source changes, Vela checks and lowers every function, so even an error in an unused body fails the test.
- Vela then compares declarations and the bodies reachable from `main`, including callbacks and functions the runtime can call implicitly. If those inputs match, it skips optimization, linking and execution. For example, if two tests import the same module, Vela can rerun just the test that uses the edited function. The analysis is conservative and can run extra tests.
- Use `--all` to run every selected test and refresh the results. Choose this for tests that depend on files, clocks, randomness, environment variables or network services, and after changing installed libraries or SDKs. Vela cannot track these inputs.

Both modes use the standalone runtime without native adapter flags. The compiler suite under `./vela test` and verification under `./vela verify` always run independently of this selection.

## Inspect or bypass the cache

- `VELA_INCREMENTAL=trace` prints hits, misses and reuse details to standard error. JSON output stays on standard output.
- `VELA_INCREMENTAL=refresh` ignores previous results and stores fresh successes.
- `VELA_INCREMENTAL=0` disables cache reads and writes for `check` and `test --changed`.

Vela stores fingerprints and counts in the target’s `incremental/` directory under `.build`. Entries depend on the compiler and target. Test entries also track the optimizer, runtime and linker. Vela replaces entries atomically and ignores incomplete or damaged results. The cache contains no source text, diagnostics or test output. You can delete it safely.
