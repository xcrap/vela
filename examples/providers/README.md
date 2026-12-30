# Test time and write failures together

[The retry example](main.vel) uses a live clock. [Its test](check.vel) selects a fixed clock for the same retry function. [The notes example](notes.vel) needs two services. Its test chooses both implementations at the entry point.

```sh
./vela test --all examples/providers/test_save.vel
./vela map examples/providers/test_save.vel --json
```

Look at the `calls` on `notes.save` in the map. Follow `clock.now` to `fixed.now` and `storage.write` to `recording.write`. The test verifies a successful timestamp and a simulated out-of-space error without opening a file. The compiler checks the provider signatures and emits direct calls.

`Result<u64>` checks the success type. The `?` in `notes.save` propagates a write error as text. Vela does not track a closed set of possible errors or require a per-function service list. These bindings select implementations for declared services only. Calls directly to system functions such as `writeFile` bypass the provider, so keep those inside a live implementation.
