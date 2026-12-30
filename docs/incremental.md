# Incremental checks and test selection

The standalone compiler remembers successful checks. Use the same command after an edit.

```sh
./vela check examples/islands/main.vel --json
VELA_INCREMENTAL=trace ./vela check examples/islands/main.vel --json
```

The loader reads and resolves the entry and its imports on every call. It still rejects a missing, invalid or disallowed import before consulting the cache. When the resulting Vela source and compiler match a successful check, the driver skips type checking and lowering. A change to a dependency that changes that source rechecks the entire entry. An unrelated file can change without invalidating the result. Plain text and JSON checks have separate entries. Changes to timestamps alone do not decide whether a result is valid.

Each entry uses a small local file in the target’s `.build` directory under `incremental/`. It contains a checksum and a number, which is the function count for JSON checks. It contains no source text or diagnostics. A failed check is never stored. Concurrent readers see complete results. Removing the cache is safe.

Set `VELA_INCREMENTAL=trace` to print hits and misses on standard error. Use `VELA_INCREMENTAL=0` to disable reuse and writes or `VELA_INCREMENTAL=refresh` to replace a result with a fresh check. Builds, assembly, inspection and the reference compiler keep their own behavior.

## Run project tests

A test is a Vela entry point. Return normally on success and use `fail("message")` for a failed assertion. For example, save this as `tests/test_total.vel`.

```vela
fn main() {
    total = 0
    for n in 1..5 { total = total + n }
    if total != 10 { fail("unexpected total") }
}
```

```sh
./vela test --changed tests
./vela test --changed tests/test_total.vel
./vela test --all tests
```

Each argument can be a file or directory. With no paths the command uses the current directory. Directory discovery selects `test_*.vel` and `*_test.vel` directly in that directory. Explicit files can have any `.vel` name. The driver stops at the first error. A directory containing no tests reports an error.

Use `--changed` for deterministic tests whose inputs are their Vela sources. The driver also fingerprints the optimizer, runtime and linker inputs. An unchanged successful test skips compilation and execution. Changed tests run again. A failure is retried on the next invocation.

Use `--all` after changing external data, installed libraries, SDKs or environment variables, and for tests that use clocks, random input, files or network services. The driver cannot track those inputs. Both modes use the ordinary standalone runtime without native adapter flags. The full compiler suite under `./vela test` and verification under `./vela verify` never skip tests on the basis of this selection.
