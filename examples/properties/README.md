# Shrink and replay a failing sequence

A vending machine cancels a sale and still dispenses the item. Run the example to find the bug, reduce it to three actions and check whether any shorter failure exists.

```sh
./vela run examples/properties/main.vel
./vela test --all examples/properties/test_property.vel
```

```text
Seed 0 shrank from 12 actions to 3
pay
refund
dispense
Shortest failure has 3 actions.
```

[The helper](property.vel) is an ordinary Vela module. Copy it beside your test and `import property`. Write a deterministic predicate that returns true for valid inputs, including a decision for an empty sequence. Give each case fresh state. Return false on a violation so the runner can try smaller inputs. A trap or a call to `fail` stops the program.

```vela
actions = vector()
report = property.check(0, 100, 16, 3, safe, mut actions)
```

This tries up to 100 cases starting at seed 0. Each case has 0 to 16 choices, each in `0..3`. Seeds increase by one with unsigned wraparound. The generator is deterministic and uses remainders to select lengths and choices. Require a positive case count, a positive number of choices and a maximum length up to 256.

- On success, `report.passed` is true and the output vector is empty. Passing samples cannot establish that the property holds for every possible input.
- On failure, `report.cases` counts cases through the first failure. Save `report.seed` to recreate the original input with `property.sample(report.seed, 16, 3, mut original)`. Keep the same length and choice limits.
- The output vector contains a smaller or equal failing input. Replay it directly with `safe(actions)`. A regression test can use these actions as a fixed fixture even if the generator changes.

The reducer tries deleting contiguous chunks and clearing bits in the remaining choices. It keeps only candidates that still fail and counts these checks in `report.attempts`. At the end no single choice or set bit can be removed while retaining the failure. A different sequence may still be shorter.

[The example](main.vel) independently explores all reachable transitions up to the first violation with [model checking](../../docs/modelcheck.md). That establishes the shortest failure length for this four-state machine. To fix the bug, remove the transition from refunded to dispensed and change the example's expectations to a passing run and a safe model.
